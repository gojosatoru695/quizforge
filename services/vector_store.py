"""SQLite float32 BLOB vector store with strict model/dimension space isolation."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import sqlite3
from typing import Any

import numpy as np

import db
from services.embedding_service import EmbeddingProvider, EmbeddingSpace


class IncompatibleEmbeddingSpaceError(ValueError):
    """Raised when comparing or loading embeddings from mismatched models or dimensions."""


class SQLiteVectorStore:
    """Persist and query chunk embeddings inside SQLite `chunk_embeddings` using NumPy."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = db_path

    @staticmethod
    def encode_vector(vec: np.ndarray) -> bytes:
        """Serialize a 1D float32 numpy vector into raw SQLite BLOB bytes."""
        return np.asarray(vec, dtype=np.float32).tobytes()

    @staticmethod
    def decode_vector(blob: bytes, expected_dims: int) -> np.ndarray:
        """Deserialize raw bytes strictly verifying exact vector length match."""
        expected_bytes = int(expected_dims) * 4
        if len(blob) != expected_bytes:
            raise IncompatibleEmbeddingSpaceError(
                f"Stored vector byte length {len(blob)} does not match expected {expected_bytes} bytes ({expected_dims} dims)."
            )
        return np.frombuffer(blob, dtype=np.float32).copy()

    @staticmethod
    def assert_compatible_spaces(space_a: EmbeddingSpace, space_b: EmbeddingSpace) -> None:
        """Refuse to mix vectors across differing providers, models, dimensions, or kinds."""
        if space_a.key() != space_b.key():
            raise IncompatibleEmbeddingSpaceError(
                f"Cannot compare incompatible embedding spaces: {space_a.label()} vs {space_b.label()}."
            )

    def save_embeddings_in_conn(
        self,
        conn: sqlite3.Connection,
        chunk_ids: Sequence[int],
        vectors: np.ndarray,
        space: EmbeddingSpace,
    ) -> None:
        """Write normalized chunk vectors inside an existing SQLite transaction."""
        if len(chunk_ids) != int(vectors.shape[0]):
            raise ValueError("chunk_ids count must match embedding matrix rows.")
        if vectors.shape[1] != space.dimensions:
            raise IncompatibleEmbeddingSpaceError(
                f"Vector matrix width {vectors.shape[1]} != declared dimension {space.dimensions}."
            )
        rows = [
            (
                int(cid),
                space.provider,
                space.model,
                int(space.dimensions),
                self.encode_vector(vectors[idx]),
                space.vector_kind,
            )
            for idx, cid in enumerate(chunk_ids)
        ]
        conn.executemany(
            """
            INSERT INTO chunk_embeddings (
                chunk_id, provider, model, dimensions, vector_blob, vector_kind
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chunk_id) DO UPDATE SET
                provider = excluded.provider,
                model = excluded.model,
                dimensions = excluded.dimensions,
                vector_blob = excluded.vector_blob,
                vector_kind = excluded.vector_kind,
                created_at = CURRENT_TIMESTAMP
            """,
            rows,
        )

    def get_space_inventory(self) -> list[dict[str, Any]]:
        """List distinct stored vector spaces and counts across `chunk_embeddings`."""
        db.init_course_brain_db(self.db_path)
        with db.get_conn(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT provider, model, dimensions, vector_kind, COUNT(*) AS chunk_count
                FROM chunk_embeddings
                GROUP BY provider, model, dimensions, vector_kind
                ORDER BY chunk_count DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def load_compatible_matrix(
        self,
        space: EmbeddingSpace,
        *,
        subject: str | None = None,
        document_ids: Sequence[int] | None = None,
    ) -> tuple[list[int], np.ndarray, int]:
        """Load vectors matching EXACT `space` plus count of incompatible vectors excluded."""
        db.init_course_brain_db(self.db_path)
        clauses = ["sd.ingestion_status IN ('indexed', 'partial')"]
        params: list[Any] = []
        if subject and subject != "All subjects":
            clauses.append("sd.subject = ?")
            params.append(subject.strip())
        if document_ids:
            placeholders = ",".join("?" for _ in document_ids)
            clauses.append(f"sd.document_id IN ({placeholders})")
            params.extend(int(d) for d in document_ids)

        where_base = " AND ".join(clauses)
        with db.get_conn(self.db_path) as conn:
            incompat_row = conn.execute(
                f"""
                SELECT COUNT(*) FROM chunk_embeddings ce
                INNER JOIN source_chunks sc ON sc.chunk_id = ce.chunk_id
                INNER JOIN source_documents sd ON sd.document_id = sc.document_id
                WHERE {where_base}
                  AND NOT (ce.provider = ? AND ce.model = ? AND ce.dimensions = ? AND ce.vector_kind = ?)
                """,
                tuple(params) + (space.provider, space.model, space.dimensions, space.vector_kind),
            ).fetchone()
            incompatible_count = int(incompat_row[0]) if incompat_row else 0

            rows = conn.execute(
                f"""
                SELECT ce.chunk_id, ce.vector_blob
                FROM chunk_embeddings AS ce
                INNER JOIN source_chunks AS sc ON sc.chunk_id = ce.chunk_id
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE {where_base}
                  AND ce.provider = ? AND ce.model = ? AND ce.dimensions = ? AND ce.vector_kind = ?
                ORDER BY ce.chunk_id ASC
                """,
                tuple(params) + (space.provider, space.model, space.dimensions, space.vector_kind),
            ).fetchall()

        if not rows:
            return [], np.zeros((0, space.dimensions), dtype=np.float32), incompatible_count

        cids: list[int] = []
        vecs: list[np.ndarray] = []
        for r in rows:
            cids.append(int(r["chunk_id"]))
            vecs.append(self.decode_vector(bytes(r["vector_blob"]), space.dimensions))
        return cids, np.vstack(vecs).astype(np.float32), incompatible_count

    def search(
        self,
        query_vec: np.ndarray,
        space: EmbeddingSpace,
        *,
        top_k: int = 8,
        subject: str | None = None,
        document_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """Compute exact cosine similarity against compatible stored vectors only."""
        q = np.asarray(query_vec, dtype=np.float32).reshape(-1)
        if q.shape[0] != space.dimensions:
            raise IncompatibleEmbeddingSpaceError(
                f"Query vector dimensions ({q.shape[0]}) != target space dimensions ({space.dimensions})."
            )
        q_norm = float(np.linalg.norm(q))
        if q_norm > 0.0:
            q = q / q_norm

        cids, mat, incompat = self.load_compatible_matrix(
            space, subject=subject, document_ids=document_ids
        )
        if not cids:
            return {"scores": {}, "incompatible_count": incompat, "compatible_count": 0}

        sims = mat @ q
        order = np.argsort(-sims)[: max(1, int(top_k))]
        scored = {int(cids[idx]): max(0.0, float(sims[idx])) for idx in order}
        return {
            "scores": scored,
            "incompatible_count": incompat,
            "compatible_count": len(cids),
        }

    def reindex_all_chunks(self, provider: EmbeddingProvider) -> dict[str, Any]:
        """Re-compute vectors for all non-archived chunks under the active embedding space."""
        db.init_course_brain_db(self.db_path)
        space = provider.space()
        with db.get_conn(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT sc.chunk_id, sc.content
                FROM source_chunks AS sc
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE sd.ingestion_status IN ('indexed', 'partial')
                ORDER BY sc.chunk_id ASC
                """
            ).fetchall()
            if not rows:
                return {"reindexed_chunks": 0, "space": space.label()}
            cids = [int(r["chunk_id"]) for r in rows]
            texts = [str(r["content"]) for r in rows]
            vectors = provider.embed_texts(texts)
            if vectors.shape[1] != space.dimensions:
                space = EmbeddingSpace(
                    provider=space.provider,
                    model=space.model,
                    dimensions=int(vectors.shape[1]),
                    vector_kind=space.vector_kind,
                )
            self.save_embeddings_in_conn(conn, cids, vectors, space)
        return {"reindexed_chunks": len(cids), "space": space.label()}
