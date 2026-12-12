"""Tests for embedding isolation, offline TF-IDF determinism, FTS5 & fallback retrieval, and RRF."""

from __future__ import annotations

import numpy as np
import pytest

import config
import db
from services.document_ingestion import ingest_course_material
from services.embedding_service import (
    EmbeddingSpace,
    OfflineHashedTfidfEmbeddingProvider,
    get_active_embedding_provider,
)
from services.retrieval_service import retrieve_chunks
from services.vector_store import IncompatibleEmbeddingSpaceError, SQLiteVectorStore


def test_embedding_config_strictly_separate_from_chat_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-" + "chat-only-key-123456")
    monkeypatch.setenv("EMBEDDING_API_KEY", "")
    monkeypatch.setenv("EMBEDDING_MODEL", "")

    assert config.has_live_llm() is True
    assert config.has_live_embeddings() is False
    prov = get_active_embedding_provider()
    assert isinstance(prov, OfflineHashedTfidfEmbeddingProvider)
    assert prov.space().vector_kind == "hashed_tfidf"


def test_offline_embeddings_are_deterministic_and_l2_normalized() -> None:
    prov = OfflineHashedTfidfEmbeddingProvider(dimensions=256)
    texts = ["Deadlock circular wait condition in operating systems", "B-tree logarithmic disk lookup"]
    m1 = prov.embed_texts(texts)
    m2 = prov.embed_texts(texts)
    assert m1.dtype == np.float32
    assert m1.shape == (2, 256)
    assert np.allclose(m1, m2)
    norms = np.linalg.norm(m1, axis=1)
    assert np.allclose(norms, np.ones(2), atol=1e-5)


def test_vector_store_refuses_incompatible_models_or_dimensions() -> None:
    ingest_course_material(
        filename="os_deadlocks.md",
        raw_bytes=b"# Deadlocks\nCircular wait and hold-and-wait enable system deadlock.\n",
        subject="Operating Systems",
    )
    store = SQLiteVectorStore()
    sp_a = EmbeddingSpace(provider="offline", model="hashed-tfidf-v1", dimensions=256, vector_kind="hashed_tfidf")
    sp_b = EmbeddingSpace(provider="openai", model="text-embedding-3-small", dimensions=1536, vector_kind="dense_neural")

    with pytest.raises(IncompatibleEmbeddingSpaceError):
        SQLiteVectorStore.assert_compatible_spaces(sp_a, sp_b)

    fake_query = np.ones(1536, dtype=np.float32)
    res = store.search(fake_query, sp_b, top_k=5)
    assert res["compatible_count"] == 0
    assert res["incompatible_count"] == 1
    assert res["scores"] == {}

    # Query vector width must match target space width
    with pytest.raises(IncompatibleEmbeddingSpaceError):
        store.search(np.ones(128, dtype=np.float32), sp_a)

    # Re-indexing under new provider replaces vectors in the active space cleanly
    prov_128 = OfflineHashedTfidfEmbeddingProvider(dimensions=128)
    re = store.reindex_all_chunks(prov_128)
    assert re["reindexed_chunks"] == 1
    res_128 = store.search(prov_128.embed_texts(["deadlock circular wait"])[0], prov_128.space())
    assert res_128["compatible_count"] == 1
    assert res_128["incompatible_count"] == 0


def test_hybrid_rrf_retrieval_and_fts5_missing_fallback() -> None:
    ingest_course_material(
        filename="os_sync.md",
        raw_bytes=(
            b"# Deadlocks & Coffman Conditions\n"
            b"Four conditions: mutual exclusion, hold and wait, no preemption, circular wait.\n\n"
            b"# Virtual Memory Paging\n"
            b"Page faults invoke the OS handler to load frames from backing store.\n"
        ),
        subject="Operating Systems",
    )
    ingest_course_material(
        filename="python_scope.md",
        raw_bytes=b"# Python LEGB Scope\nLocal, Enclosing, Global, Built-in namespace lookup order.\n",
        subject="Python Basics",
    )

    out = retrieve_chunks("Coffman circular wait deadlock", subject="Operating Systems", top_k=3)
    assert out.fts_used is True
    assert "OFFLINE LEXICAL" in out.retrieval_mode
    assert len(out.hits) >= 1
    assert out.hits[0].subject == "Operating Systems"
    assert "Deadlocks" in out.hits[0].source_locator
    assert out.hits[0].fusion_score > 0
    assert out.hits[0].keyword_score > 0

    # Simulate missing FTS5 virtual table and prove graceful SQL lexical fallback works!
    with db.get_conn() as conn:
        conn.executescript(
            """
            DROP TRIGGER IF EXISTS source_chunks_au;
            DROP TRIGGER IF EXISTS source_chunks_ad;
            DROP TRIGGER IF EXISTS source_chunks_ai;
            DROP TABLE IF EXISTS source_chunks_fts;
            """
        )

    fallback_out = retrieve_chunks("Coffman circular wait deadlock", subject="Operating Systems", top_k=3)
    assert fallback_out.fts_used is False
    assert "Fallback" in fallback_out.retrieval_mode
    assert len(fallback_out.hits) >= 1
    assert fallback_out.hits[0].keyword_score > 0
