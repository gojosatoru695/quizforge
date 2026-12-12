"""Curated academic MCQ bank (100 questions) and adaptive Mock Mode generator.

Provides 10 Easy and 10 Medium university-grade MCQs for each of the five core
subjects (`Python Basics`, `SQL Fundamentals`, `Data Structures`,
`Operating Systems`, `LLM Fundamentals`), plus a dynamic fallback synthesizer
so any custom subject/topic produces valid Pydantic v2 quizzes in Mock Mode.
"""

from __future__ import annotations

import re
from typing import Any

from schemas import DifficultyLevel, MCQItem, QuizPayload, QuizRequest

SUPPORTED_MOCK_SUBJECTS: tuple[str, ...] = (
    "Python Basics",
    "SQL Fundamentals",
    "Data Structures",
    "Operating Systems",
    "LLM Fundamentals",
)

_SUBJECT_ALIASES: dict[str, str] = {
    "python basics": "Python Basics",
    "python": "Python Basics",
    "sql fundamentals": "SQL Fundamentals",
    "sql": "SQL Fundamentals",
    "data structures": "Data Structures",
    "dsa": "Data Structures",
    "operating systems": "Operating Systems",
    "os": "Operating Systems",
    "llm fundamentals": "LLM Fundamentals",
    "llm": "LLM Fundamentals",
    "llms": "LLM Fundamentals",
    "large language models": "LLM Fundamentals",
}


def _q(
    question_text: str,
    option_a: str,
    option_b: str,
    option_c: str,
    option_d: str,
    correct_option: str,
    explanation: str,
) -> dict[str, str]:
    """Compact dictionary constructor for curated question definitions."""
    return {
        "question_text": question_text,
        "option_a": option_a,
        "option_b": option_b,
        "option_c": option_c,
        "option_d": option_d,
        "correct_option": correct_option,
        "explanation": explanation,
    }


CURATED_BANK: dict[str, dict[DifficultyLevel, list[dict[str, str]]]] = {
    "Python Basics": {
        "Easy": [
            _q(
                "Which built-in Python data structure stores an ordered, mutable sequence of items and allows duplicate values?",
                "tuple",
                "list",
                "set",
                "frozenset",
                "B",
                "A Python list is ordered, mutable (items can be added, removed, or modified), and permits duplicate elements.",
            ),
            _q(
                "What is the output of evaluating `type(42 / 2)` in Python 3?",
                "<class 'int'>",
                "<class 'float'>",
                "<class 'decimal.Decimal'>",
                "<class 'str'>",
                "B",
                "The `/` operator in Python 3 always performs true floating-point division and returns a float, even when operands divide evenly.",
            ),
            _q(
                "Which keyword is used to define a reusable function block in Python?",
                "func",
                "function",
                "def",
                "lambda",
                "C",
                "Named Python functions are declared using the `def` keyword followed by the function identifier and parameter list.",
            ),
            _q(
                "What value does `bool([])` evaluate to in Python?",
                "True",
                "False",
                "None",
                "Raises ValueError",
                "B",
                "Empty built-in containers such as `[]`, `{}`, `()`, and `""` are falsy in Python boolean context.",
            ),
            _q(
                "Which dictionary method safely retrieves a value for a key without raising a `KeyError` if the key is absent?",
                "dict.fetch(key)",
                "dict.pop_safe(key)",
                "dict.get(key)",
                "dict.lookup(key)",
                "C",
                "`dict.get(key, default=None)` returns the associated value if present or `default` when the key does not exist.",
            ),
            _q(
                "What does `range(1, 6, 2)` generate when converted to a list?",
                "[1, 3, 5]",
                "[1, 2, 3, 4, 5]",
                "[1, 3, 5, 7]",
                "[2, 4, 6]",
                "A",
                "`range(start, stop, step)` starts at 1, increments by 2, and stops strictly before 6, yielding 1, 3, and 5.",
            ),
            _q(
                "Which syntax correctly creates a single-element tuple in Python?",
                "t = (42)",
                "t = (42,)",
                "t = [42,]",
                "t = tuple(42)",
                "B",
                "Without a trailing comma, `(42)` is treated as a parenthesized integer; `(42,)` explicitly constructs a 1-tuple.",
            ),
            _q(
                "What does `len({'a': 1, 'b': 2, 'c': 3})` return?",
                "6",
                "3",
                "2",
                "1",
                "B",
                "`len()` on a dictionary returns the number of key-value pairs stored in the mapping, which is 3.",
            ),
            _q(
                "Which statement immediately exits the innermost enclosing `for` or `while` loop?",
                "continue",
                "pass",
                "break",
                "return None",
                "C",
                "`break` terminates the innermost loop immediately, whereas `continue` only skips to the next iteration.",
            ),
            _q(
                "Which operator checks whether two variables reference the exact same object in memory?",
                "==",
                "is",
                "in",
                "===",
                "B",
                "The `is` operator compares object identity (`id(a) == id(b)`), whereas `==` compares value equality.",
            ),
        ],
        "Medium": [
            _q(
                "Why is using a mutable default argument like `def add_item(x, items=[]):` considered an anti-pattern in Python?",
                "Lists cannot be passed to functions with default arguments",
                "The default list is evaluated once at function definition and shared across calls",
                "Python copies the list on every call, causing O(n) overhead",
                "It triggers a SyntaxError in Python 3.10+",
                "B",
                "Default argument expressions are evaluated once when `def` executes, so mutating `items` persists across subsequent calls that omit it.",
            ),
            _q(
                "What happens when you iterate over `a = [1, 2]` and execute `b = a; b += [3]`?",
                "`a` remains `[1, 2]` and `b` becomes `[1, 2, 3]`",
                "Both `a` and `b` evaluate to `[1, 2, 3]`",
                "Python raises a TypeError because lists do not support `+=`",
                "`a` becomes `[1, 2, [3]]`",
                "B",
                "Augmented assignment `+=` on a list invokes `__iadd__`, mutating the underlying list object in place so all aliases observe the change.",
            ),
            _q(
                "Which statement accurately contrasts a Python generator expression `(x*x for x in range(10**6))` with a list comprehension?",
                "A generator computes values lazily on demand using O(1) memory for the iterator",
                "A generator supports negative indexing such as `gen[-1]`",
                "A generator runs in parallel across multiple OS threads automatically",
                "A generator can be iterated an unlimited number of times without recreating it",
                "A",
                "Generator expressions yield one item at a time instead of materializing all 10^6 elements in RAM, and are single-pass iterators.",
            ),
            _q(
                "Under Python's LEGB rule, in what order are variable names resolved inside a nested function?",
                "Global, Local, Enclosing, Built-in",
                "Local, Enclosing, Global, Built-in",
                "Built-in, Global, Enclosing, Local",
                "Enclosing, Local, Built-in, Global",
                "B",
                "Python searches the innermost Local scope first, then Enclosing closure scopes, then module Global scope, and finally Built-ins.",
            ),
            _q(
                "Why can a Python `tuple` containing a `list`—such as `t = (1, [2, 3])`—NOT be used as a dictionary key?",
                "Tuples are always unhashable in Python 3",
                "Tuples of length 2 are reserved for key-value unpacking",
                "A tuple is hashable only if every element inside it is recursively hashable",
                "Lists inside tuples are automatically converted to sets",
                "C",
                "Because `list` is mutable and unhashable, hashing `t` raises `TypeError: unhashable type: 'list'`.",
            ),
            _q(
                "What is the primary purpose of `with open('data.txt', 'r') as f:` compared to manual `f = open(...)`?",
                "It increases disk read buffer size to 1 GB",
                "It guarantees `f.__exit__()` closes the file even if an exception occurs inside the block",
                "It converts binary files into UTF-8 automatically",
                "It prevents any other process on the OS from viewing the file",
                "B",
                "Context managers implement `__enter__` and `__exit__` so resources are deterministically released on normal exit or exception.",
            ),
            _q(
                "In Python closures, what problem does the `nonlocal` keyword solve?",
                "Allowing a function to modify a global module variable",
                "Rebinding a variable declared in an enclosing (non-global) function scope",
                "Exporting local variables outside a module",
                "Bypassing the Global Interpreter Lock during CPU work",
                "B",
                "Assigning to a name inside an inner function normally creates a new local variable unless `nonlocal` binds it to the enclosing function's frame.",
            ),
            _q(
                "What does `copy.copy(nested)` do when `nested = [[1, 2], [3, 4]]`?",
                "Creates an independent deep copy of every nested sublist",
                "Creates a new outer list whose elements still reference the original inner sublists",
                "Converts all inner lists into immutable tuples",
                "Raises RecursionError on nested containers",
                "B",
                "`copy.copy` performs a shallow copy: the outer container is new, but inner mutable objects remain shared unless `copy.deepcopy` is used.",
            ),
            _q(
                "Which magic method enables an object instance `obj` to be called like a function via `obj(x)`?",
                "__init__",
                "__repr__",
                "__call__",
                "__enter__",
                "C",
                "Defining `__call__(self, ...)` makes class instances callable objects.",
            ),
            _q(
                "Which expression cleanly creates a dictionary mapping each word `w` in `words` to its length only if `len(w) > 3`?",
                "{w: len(w) for w in words if len(w) > 3}",
                "[w: len(w) for w in words where len(w) > 3]",
                "dict(w, len(w) for w in words if len(w) > 3)",
                "{w -> len(w) if len(w) > 3 for w in words}",
                "A",
                "Python dictionary comprehensions use `{key_expr: val_expr for item in iterable if condition}` syntax.",
            ),
        ],
    },
    "SQL Fundamentals": {
        "Easy": [
            _q(
                "Which SQL clause filters individual rows before any `GROUP BY` aggregation takes place?",
                "HAVING",
                "WHERE",
                "ORDER BY",
                "LIMIT",
                "B",
                "`WHERE` filters raw table rows prior to grouping, whereas `HAVING` filters aggregated groups afterward.",
            ),
            _q(
                "Which constraint guarantees that every value in a column uniquely identifies a row and cannot be `NULL`?",
                "FOREIGN KEY",
                "CHECK",
                "PRIMARY KEY",
                "DEFAULT",
                "C",
                "A `PRIMARY KEY` enforces both uniqueness and `NOT NULL` across the key column(s) of a relation.",
            ),
            _q(
                "Which SQL keyword eliminates duplicate rows from a `SELECT` query's result set?",
                "UNIQUE",
                "DISTINCT",
                "ONLY",
                "FILTER",
                "B",
                "`SELECT DISTINCT col FROM table` removes duplicate values from the returned result rows.",
            ),
            _q(
                "What does `COUNT(*)` return compared to `COUNT(column_name)` in SQL?",
                "`COUNT(*)` counts all rows including NULLs; `COUNT(column_name)` ignores NULL values in that column",
                "`COUNT(*)` ignores rows with any NULL column",
                "`COUNT(column_name)` sums numeric values in the column",
                "Both always return the exact same integer",
                "A",
                "`COUNT(*)` counts every row in the group/table, whereas `COUNT(col)` skips rows where `col IS NULL`.",
            ),
            _q(
                "Which SQL join returns all rows from the left table and matching rows from the right table, filling unmatched right columns with `NULL`?",
                "INNER JOIN",
                "LEFT JOIN",
                "CROSS JOIN",
                "SELF JOIN",
                "B",
                "`LEFT JOIN` (LEFT OUTER JOIN) preserves every row from the left table even when no matching row exists in the right table.",
            ),
            _q(
                "Which SQL statement modifies existing attribute values in specific rows of a table?",
                "ALTER TABLE",
                "INSERT INTO",
                "UPDATE",
                "CREATE",
                "C",
                "`UPDATE table SET col = val WHERE ...` modifies data in existing rows, whereas `ALTER TABLE` alters table structure.",
            ),
            _q(
                "How do you correctly test whether a column `deleted_at` has no value in SQL?",
                "WHERE deleted_at = NULL",
                "WHERE deleted_at == NULL",
                "WHERE deleted_at IS NULL",
                "WHERE deleted_at IN (NULL)",
                "C",
                "In SQL three-valued logic, `= NULL` evaluates to `UNKNOWN`; `IS NULL` is required to match missing values.",
            ),
            _q(
                "Which clause sorts query results in descending order by `score`?",
                "SORT BY score DESC",
                "ORDER BY score DESC",
                "GROUP BY score DESC",
                "RANK BY score DOWN",
                "B",
                "`ORDER BY column DESC` arranges output rows from highest to lowest.",
            ),
            _q(
                "What does a `FOREIGN KEY` constraint enforce between two relational tables?",
                "Automatic full-text indexing on both tables",
                "Referential integrity ensuring child values match an existing parent key",
                "Row-level encryption at rest",
                "Deduplication of identical text strings",
                "B",
                "A foreign key guarantees a child row cannot reference a nonexistent parent row unless allowed as NULL.",
            ),
            _q(
                "Which DDL statement removes an entire table definition and all of its stored rows from the database?",
                "DELETE FROM table_name;",
                "TRUNCATE TABLE table_name;",
                "DROP TABLE table_name;",
                "REMOVE TABLE table_name;",
                "C",
                "`DROP TABLE` deletes both the data and the table schema itself, whereas `DELETE` / `TRUNCATE` only remove rows.",
            ),
        ],
        "Medium": [
            _q(
                "In a query with `SELECT dept, COUNT(*) FROM employees WHERE salary > 50000 GROUP BY dept HAVING COUNT(*) >= 5;`, what is the logical execution order?",
                "SELECT -> FROM -> WHERE -> GROUP BY -> HAVING",
                "FROM -> WHERE -> GROUP BY -> HAVING -> SELECT",
                "FROM -> GROUP BY -> HAVING -> WHERE -> SELECT",
                "WHERE -> FROM -> HAVING -> GROUP BY -> SELECT",
                "B",
                "SQL logically evaluates `FROM`, filters rows with `WHERE`, forms groups via `GROUP BY`, filters groups via `HAVING`, and projects expressions in `SELECT`.",
            ),
            _q(
                "What happens when you put a filter on the right-hand table (`right_tbl.status = 'active'`) inside the `WHERE` clause of a `LEFT JOIN`?",
                "Unmatched left rows are still preserved with NULLs",
                "Rows where `right_tbl` is NULL fail the predicate, effectively turning the query into an `INNER JOIN`",
                "SQL raises a runtime ambiguity error",
                "The filter applies only to rows inserted after the join",
                "B",
                "Because `NULL = 'active'` evaluates to UNKNOWN, `WHERE` drops unmatched left rows unless the condition is placed in the `ON` clause.",
            ),
            _q(
                "How does `UNION` differ from `UNION ALL` when combining two compatible `SELECT` result sets?",
                "`UNION ALL` sorts rows alphabetically; `UNION` preserves insertion order",
                "`UNION` removes duplicate rows across the combined set; `UNION ALL` keeps all rows without deduplication",
                "`UNION` allows differing column counts; `UNION ALL` requires identical counts",
                "`UNION ALL` writes results into a temporary table automatically",
                "B",
                "`UNION` incurs deduplication overhead (typically via sort or hash), while `UNION ALL` simply appends both result sets.",
            ),
            _q(
                "What does `ON DELETE CASCADE` on a foreign key column `orders.customer_id` cause when a customer row is deleted?",
                "Deletes the customer only if zero orders exist",
                "Sets `orders.customer_id` to NULL",
                "Automatically deletes all child `orders` rows referencing that deleted customer",
                "Prevents any deletion from the `customers` table permanently",
                "C",
                "`ON DELETE CASCADE` propagates the parent deletion down to all dependent child rows automatically.",
            ),
            _q(
                "Which problem occurs if you select a non-aggregated column `emp_name` alongside `COUNT(*)` without including `emp_name` in `GROUP BY` (in strict SQL)?",
                "Cartesian product explosion",
                "Ambiguous per-group value error because `emp_name` is not functionally grouped",
                "Automatic conversion of `emp_name` to an integer count",
                "Silent truncation of the string to 1 character",
                "B",
                "Standard SQL rejects ungrouped, unaggregated select-list columns because multiple row values could correspond to one summary group.",
            ),
            _q(
                "Why can adding an excessive number of B-Tree indexes to a write-heavy table degrade overall throughput?",
                "Indexes prevent `SELECT` queries from using the `WHERE` clause",
                "Every `INSERT`, `UPDATE`, and `DELETE` must also maintain and rebalance each affected index structure",
                "Indexes force the database to store duplicate copies of every table row in JSON",
                "SQLite disables foreign keys when more than two indexes exist",
                "B",
                "While indexes accelerate read lookups, each write operation incurs additional I/O and index maintenance overhead.",
            ),
            _q(
                "What does the `A` (Atomicity) property in ACID database transactions guarantee?",
                "Concurrent transactions execute sequentially on a single CPU core",
                "Either all operations within a transaction commit together or none take effect on rollback/failure",
                "Every column is encrypted using atomic hardware instructions",
                "All tables automatically normalize into Third Normal Form",
                "B",
                "Atomicity ensures all-or-nothing execution so partial updates never persist if a statement fails mid-transaction.",
            ),
            _q(
                "When using a window function such as `RANK() OVER (PARTITION BY dept ORDER BY salary DESC)`, how does it differ from `GROUP BY dept`?",
                "Window functions collapse each department into a single summary row",
                "Window functions compute rankings across the partition while preserving every original input row",
                "Window functions cannot use `ORDER BY`",
                "Window functions ignore `WHERE` filters",
                "B",
                "Unlike `GROUP BY`, `OVER (...)` retains individual row granularity while computing values across related partition rows.",
            ),
            _q(
                "Which `WHERE` predicate is generally index-friendly (SARGable) on an indexed `created_at` column?",
                "WHERE strftime('%Y', created_at) = '2026'",
                "WHERE created_at >= '2026-01-01' AND created_at < '2027-01-01'",
                "WHERE SUBSTR(created_at, 1, 4) = '2026'",
                "WHERE DATE(created_at) + 0 = 2026",
                "B",
                "Wrapping an indexed column in a function prevents standard B-Tree range scans, whereas half-open range predicates preserve index usage.",
            ),
            _q(
                "What is the primary benefit of using parameterized placeholders (`?`) instead of string formatting (`f'... {user_input}'`) in SQL queries?",
                "It eliminates SQL injection by separating SQL syntax from untrusted literal values",
                "It skips query parsing completely on first execution",
                "It allows table names to be supplied dynamically by end users safely",
                "It removes the need for `COMMIT` in transactions",
                "A",
                "Bound parameters are transmitted strictly as data values, preventing user input from altering the query's AST structure.",
            ),
        ],
    },
    "Data Structures": {
        "Easy": [
            _q(
                "Which linear data structure follows the Last-In, First-Out (LIFO) access discipline?",
                "Queue",
                "Stack",
                "Min-Heap",
                "Hash Table",
                "B",
                "A stack pushes and pops elements exclusively at the top, making the most recently inserted element the first removed.",
            ),
            _q(
                "What is the worst-case time complexity of accessing an element at index `i` in a contiguous dynamic array?",
                "O(1)",
                "O(log n)",
                "O(n)",
                "O(n log n)",
                "A",
                "Contiguous arrays compute `base_address + i * element_size` directly in constant O(1) time.",
            ),
            _q(
                "Which data structure is naturally suited for implementing a Breadth-First Search (BFS) traversal?",
                "Stack",
                "Queue",
                "Disjoint Set",
                "Trie",
                "B",
                "BFS explores vertices level by level in FIFO discovery order, which a queue provides cleanly.",
            ),
            _q(
                "In a Binary Search Tree (BST), what property holds for every node `X`?",
                "All keys in the left subtree are strictly smaller (or <=) than `X`, and all keys in the right subtree are larger",
                "The tree is always balanced to height log2(n)",
                "Every internal node has exactly two children",
                "Parent keys are always smaller than both children",
                "A",
                "The BST invariant orders keys so left descendants precede the node and right descendants follow it.",
            ),
            _q(
                "Which tree traversal visits a Binary Search Tree's nodes in non-decreasing sorted key order?",
                "Pre-order traversal",
                "In-order traversal",
                "Post-order traversal",
                "Level-order traversal",
                "B",
                "In-order traversal (Left -> Node -> Right) visits BST keys in ascending sorted order.",
            ),
            _q(
                "What is the primary advantage of a singly linked list over a fixed-size contiguous array?",
                "O(1) random access by numeric index",
                "O(1) insertion or deletion at the head without shifting elements",
                "Lower memory usage per stored integer",
                "Better CPU cache locality during sequential scans",
                "B",
                "Prepending or removing at the head of a linked list updates only a pointer in O(1) time without shifting subsequent items.",
            ),
            _q(
                "What data structure provides O(1) average-case lookup, insertion, and deletion by key?",
                "Sorted Linked List",
                "Hash Table",
                "Binary Max-Heap",
                "Adjacency Matrix",
                "B",
                "A well-sized hash table maps keys via a hash function to bucket indices for expected O(1) operations.",
            ),
            _q(
                "In a binary min-heap, where is the minimum element always located?",
                "At the rightmost leaf node",
                "At the root node",
                "At the middle level of the tree",
                "At the leftmost leaf node",
                "B",
                "The min-heap property ensures every parent is less than or equal to its children, placing the global minimum at the root.",
            ),
            _q(
                "Which representation of a sparse graph with V=10,000 vertices and E=15,000 edges uses significantly less memory?",
                "Adjacency Matrix (V x V)",
                "Adjacency List",
                "Complete Incidence Cube",
                "Dense Bitset Matrix",
                "B",
                "An adjacency list uses O(V + E) space, whereas an adjacency matrix always allocates O(V^2) entries regardless of edge sparsity.",
            ),
            _q(
                "What does pushing `10`, `20`, `30` onto an empty queue and dequeuing twice leave as the front element?",
                "10",
                "20",
                "30",
                "The queue is empty",
                "C",
                "A FIFO queue removes `10` first and `20` second, leaving `30` at the front.",
            ),
        ],
        "Medium": [
            _q(
                "Why is appending to a dynamically resizing array (like Python `list` or C++ `std::vector`) O(1) amortized despite occasional O(n) reallocations?",
                "The OS reserves infinite virtual pages immediately after the array",
                "Doubling capacity spaces out O(n) copies exponentially so total copy work over n appends is O(n)",
                "Elements are linked via hidden pointers during reallocation",
                "Appends only update the tail index without copying elements during resize",
                "B",
                "Geometric capacity growth (e.g., 2x) yields a geometric sum 1 + 2 + 4 + ... + n <= 2n copies across n appends, averaging O(1) per append.",
            ),
            _q(
                "What is the worst-case search time complexity in an unbalanced Binary Search Tree built from sorted ascending input `[1, 2, ..., n]`?",
                "O(1)",
                "O(log n)",
                "O(n)",
                "O(n log n)",
                "C",
                "Inserting sorted elements into an unbalanced BST creates a degenerate right-skewed chain of height n-1, degrading lookups to O(n).",
            ),
            _q(
                "How do self-balancing trees like AVL or Red-Black trees prevent BST search degradation?",
                "By hashing keys before storing them in leaf nodes",
                "By enforcing height invariants via tree rotations so height remains O(log n)",
                "By converting subtrees into doubly linked lists periodically",
                "By prohibiting deletions once nodes exceed a threshold",
                "B",
                "Rotations restore balance after insertions or deletions, bounding tree height to O(log n) and guaranteeing worst-case O(log n) search.",
            ),
            _q(
                "In open-addressing hash tables, what happens when the load factor approaches 1.0?",
                "Collision probing chains grow sharply and lookups degrade toward O(n)",
                "Memory usage shrinks automatically without rehashing",
                "Hash functions become cryptographically invertible",
                "All buckets convert into balanced AVL trees automatically",
                "A",
                "As free slots vanish in open addressing, primary/secondary clustering causes long probe sequences, requiring rehashing at a threshold load factor.",
            ),
            _q(
                "Why can building a binary heap from an arbitrary array of n elements via bottom-up heapify run in O(n) rather than O(n log n)?",
                "Half the nodes are leaves needing 0 sift-down work and most subtrees have tiny height",
                "Heapify uses a hash table internally to place elements",
                "Every node moves at most once regardless of tree height",
                "The array is assumed to be nearly sorted beforehand",
                "A",
                "Summing `sum_{h=0}^{log n} (n / 2^{h+1}) * h` converges to O(n), faster than n independent top-down insertions.",
            ),
            _q(
                "Which data structure combination yields O(1) `get` and `put` operations for an LRU (Least Recently Used) Cache?",
                "Min-Heap + Singly Linked List",
                "Hash Map (key -> node) + Doubly Linked List",
                "Trie + Stack",
                "Adjacency Matrix + Queue",
                "B",
                "The hash map locates cached nodes in O(1), while the doubly linked list moves accessed nodes to the head and evicts the tail in O(1).",
            ),
            _q(
                "What advantage does a Trie (prefix tree) offer over a hash table for dictionary strings?",
                "Smaller memory footprint per short key",
                "O(L) prefix-based autocomplete and lexicographical range queries independent of total key count",
                "O(1) arithmetic on arbitrary floating-point keys",
                "Zero pointer indirections in memory",
                "B",
                "Tries share common prefixes and look up or enumerate all keys matching a prefix of length L in time proportional to L and output size.",
            ),
            _q(
                "Why do `Union-Find` (Disjoint Set Union) implementations combine union-by-rank with path compression?",
                "To support O(1) deletion of arbitrary vertices",
                "To keep tree depths near constant so `find` and `union` run in amortized O(alpha(n)) inverse-Ackermann time",
                "To detect negative-weight cycles in weighted graphs",
                "To sort graph edges in linear time",
                "B",
                "Path compression flattens parent pointers during `find`, and union-by-rank keeps trees shallow, yielding virtually constant amortized cost.",
            ),
            _q(
                "Why does Dijkstra's shortest-path algorithm fail when a graph contains negative edge weights?",
                "Priority queues cannot store negative integers",
                "It assumes once a vertex is popped with minimum distance, no future path through unvisited nodes can shorten it",
                "Adjacency lists disallow negative weights",
                "BFS must always run before Dijkstra initializes distances",
                "B",
                "A negative edge encountered later can reduce the distance to an already-finalized vertex, violating Dijkstra's greedy optimality invariant.",
            ),
            _q(
                "What does cycle detection on a directed graph via DFS track differently than on an undirected graph?",
                "It ignores visited vertices completely",
                "It distinguishes nodes on the active recursion stack (visiting) from fully explored nodes (visited)",
                "It requires sorting vertices alphabetically first",
                "It checks only whether total edges exceed total vertices",
                "B",
                "A cycle in a directed graph exists only when DFS encounters a back-edge to a vertex still on the current recursion path, not merely any previously visited node.",
            ),
        ],
    },
    "Operating Systems": {
        "Easy": [
            _q(
                "What is the fundamental difference between a process and a thread within an operating system?",
                "Processes share the same heap and address space by default; threads have isolated virtual memory",
                "Processes have isolated virtual address spaces; threads within the same process share code, heap, and open files",
                "Threads can only run on single-core CPUs",
                "Processes cannot perform disk I/O operations",
                "B",
                "Each process maintains its own virtual address space and PCB, while peer threads share process memory and differ mainly in registers and stack.",
            ),
            _q(
                "Which CPU component stores the address of the next instruction to be fetched and executed?",
                "Stack Pointer",
                "Program Counter (Instruction Pointer)",
                "Memory Management Unit",
                "Arithmetic Logic Unit",
                "B",
                "The Program Counter (PC / RIP) tracks the memory address of the next machine instruction in the execution stream.",
            ),
            _q(
                "What is the primary role of the OS kernel scheduler?",
                "Compiling source code into machine binaries",
                "Deciding which ready process or thread runs on each CPU core and for how long",
                "Formatting solid-state drives into FAT32 partitions",
                "Translating domain names into IPv4 addresses",
                "B",
                "The scheduler allocates CPU time slices across runnable threads according to scheduling policies.",
            ),
            _q(
                "What triggers a hardware trap or system call from user mode into kernel mode?",
                "Calling a pure arithmetic helper function in C",
                "Requesting a privileged OS service such as opening a file or allocating memory pages",
                "Evaluating an `if` statement on local stack variables",
                "Assigning a value to a CPU general-purpose register",
                "B",
                "User-mode programs cannot directly touch hardware or kernel memory and must invoke syscalls to transition safely into privileged kernel mode.",
            ),
            _q(
                "What is virtual memory's core abstraction provided to each process?",
                "A private, contiguous logical address space decoupled from physical RAM fragmentation",
                "Direct physical access to L1 CPU cache lines",
                "Unlimited SSD storage treated as CPU registers",
                "Automatic parallelization across network nodes",
                "A",
                "Virtual memory maps per-process virtual pages via page tables and the MMU to arbitrary physical frames or swap space.",
            ),
            _q(
                "Which process state describes a process waiting for disk I/O or network packets to arrive?",
                "Running",
                "Blocked / Waiting",
                "Terminated",
                "Zombie",
                "B",
                "A blocked/waiting process cannot use CPU cycles until its awaited external event or I/O completion arrives.",
            ),
            _q(
                "What is a context switch in an operating system?",
                "Changing the desktop theme between light and dark mode",
                "Saving the CPU register state of the currently running thread/process and restoring another's state",
                "Flushing all files from RAM to magnetic tape",
                "Rebooting the kernel after a driver update",
                "B",
                "Context switching saves registers, program counter, and stack state (plus address-space switch when changing processes) so multiplexing works.",
            ),
            _q(
                "Which synchronization primitive allows at most one thread at a time to enter a critical section?",
                "Mutex (Binary Lock)",
                "Round-Robin Queue",
                "Page Table Entry",
                "Pipe Buffer",
                "A",
                "A mutex enforces mutual exclusion so concurrent threads cannot execute the protected critical section simultaneously.",
            ),
            _q(
                "Which Linux/POSIX system call creates a duplicate child process from the calling parent process?",
                "spawn_thread()",
                "fork()",
                "malloc()",
                "mmap()",
                "B",
                "`fork()` clones the calling process, returning `0` to the child and the child's PID to the parent.",
            ),
            _q(
                "Which CPU scheduling algorithm executes ready jobs strictly in arrival order without preemption?",
                "Shortest Remaining Time First",
                "First-Come, First-Served (FCFS)",
                "Round-Robin",
                "Multilevel Feedback Queue",
                "B",
                "FCFS runs each ready job until completion or I/O block in the order it entered the ready queue.",
            ),
        ],
        "Medium": [
            _q(
                "Which four Coffman conditions must hold simultaneously for a deadlock to occur?",
                "Mutual Exclusion, Hold and Wait, No Preemption, Circular Wait",
                "Priority Inversion, Thrashing, Starvation, Race Condition",
                "Paging, Segmentation, Swapping, Buffering",
                "Busy Waiting, Spinlock, Preemption, Fairness",
                "A",
                "Breaking any one of the four Coffman conditions—mutual exclusion, hold-and-wait, no preemption, or circular wait—prevents deadlock.",
            ),
            _q(
                "What happens when a memory access triggers a TLB (Translation Lookaside Buffer) miss on a valid mapped virtual page?",
                "The OS immediately kills the process with SIGSEGV",
                "The MMU or OS walks the page table in memory to fetch the physical frame mapping and caches it in the TLB",
                "The CPU clears all general-purpose registers",
                "The data is deleted from secondary swap storage",
                "B",
                "A TLB miss only means the translation wasn't cached in the fast associative TLB; a page-table walk resolves the physical frame unless the page isn't resident (page fault).",
            ),
            _q(
                "What causes severe system 'thrashing' in a virtual memory system?",
                "Too many CPU cores remaining idle at low utilization",
                "The sum of active working sets exceeds physical RAM, causing constant page faults and swap I/O",
                "Using 4 KB pages instead of 2 KB pages",
                "Running single-threaded CLI tools sequentially",
                "B",
                "When active processes lack enough physical frames for their working sets, the OS spends nearly all its time paging to and from disk rather than executing instructions.",
            ),
            _q(
                "Why is Copy-on-Write (COW) used during `fork()` on modern operating systems?",
                "To avoid copying all parent physical memory pages eagerly when `fork()` is often followed by `exec()`",
                "To encrypt child process memory automatically",
                "To prevent child processes from reading shared libraries",
                "To force parent and child processes to share stack frames permanently",
                "A",
                "COW marks shared pages read-only initially and duplicates an individual page only when either process attempts a write.",
            ),
            _q(
                "Why is a multi-level page table (or radix tree) preferred over a single flat linear page table in 64-bit architectures?",
                "Flat tables execute arithmetic instructions inside RAM",
                "A flat page table for a sparse 64-bit virtual address space would require gigabytes/terabytes of contiguous RAM per process",
                "Multi-level page tables eliminate the need for an MMU",
                "Single-level tables cannot map read-only memory segments",
                "B",
                "Multi-level page tables allocate inner table levels lazily only for virtual regions actually mapped by the process.",
            ),
            _q(
                "What is 'priority inversion' in real-time thread scheduling?",
                "When a high-priority thread waits indefinitely on a lock held by a low-priority thread preempted by medium-priority threads",
                "When the OS sorts process IDs in reverse numerical order",
                "When a thread yields its CPU quantum voluntarily",
                "When kernel threads execute slower than user threads",
                "A",
                "Medium-priority work prevents the low-priority lock holder from finishing and releasing the resource needed by the high-priority thread; priority inheritance resolves this.",
            ),
            _q(
                "When is a spinlock generally preferable to a sleeping mutex?",
                "When protecting long disk I/O operations on a single-core CPU",
                "When lock hold times are shorter than two context-switch overheads on a multicore CPU",
                "Whenever user-space threads allocate heap arrays",
                "When preventing memory fragmentation in SSD controllers",
                "B",
                "Spinning avoids expensive thread sleep/wakeup context switches only when another core will release the lock within nanoseconds or a few microseconds.",
            ),
            _q(
                "What distinguishes a 'zombie' process from an 'orphan' process in Unix-like operating systems?",
                "A zombie has terminated but awaits `wait()` by its parent to reap its exit status; an orphan is still running after its parent exited",
                "An orphan consumes 100% CPU; a zombie writes continuously to swap",
                "A zombie runs inside the kernel; an orphan runs without virtual memory",
                "Both terms refer identically to deadlocked threads",
                "A",
                "Zombies retain only a process table entry until the parent calls `wait()`, whereas orphans are re-parented to `init`/PID 1 while continuing execution.",
            ),
            _q(
                "How does a very small time quantum affect Round-Robin CPU scheduling?",
                "It eliminates starvation completely with zero overhead",
                "It improves interactive response time but increases context-switch overhead as a fraction of CPU time",
                "It degrades Round-Robin into non-preemptive FCFS",
                "It prevents I/O-bound processes from ever blocking",
                "B",
                "Shrinking the time slice lowers response latency while raising the relative cost of frequent context switches and cache/TLB warmups.",
            ),
            _q(
                "What does a POSIX semaphore `sem_wait()` operation guarantee when the semaphore count is currently 0?",
                "It resets the semaphore count to 1 immediately",
                "It atomically blocks the calling thread until another thread invokes `sem_post()`",
                "It raises a segmentation fault",
                "It terminates all waiting threads in FIFO order",
                "B",
                "Semaphore wait decrements atomically when count > 0 and suspends the caller cleanly until a signal/post increments the count.",
            ),
        ],
    },
    "LLM Fundamentals": {
        "Easy": [
            _q(
                "What is a 'token' in the context of Large Language Models?",
                "A cryptographic API bearer key",
                "A subword, word, or character unit produced by the model's tokenizer vocabulary",
                "A single GPU streaming multiprocessor",
                "A JSON key returned by a REST endpoint",
                "B",
                "LLMs segment text into discrete vocabulary units called tokens (often subwords via BPE or SentencePiece) rather than reading raw characters directly.",
            ),
            _q(
                "What fundamental prediction objective are causal autoregressive LLMs pre-trained on?",
                "Classifying images into 1,000 categories",
                "Predicting the probability distribution of the next token given preceding tokens",
                "Sorting database rows in descending order",
                "Compressing audio streams losslessly",
                "B",
                "Autoregressive decoder-only LLMs learn next-token prediction over massive corpora before instruction tuning and alignment.",
            ),
            _q(
                "What effect does lowering the sampling `temperature` toward `0.0` have on LLM text generation?",
                "Increases randomness and creative word diversity",
                "Makes output more deterministic by strongly favoring highest-probability tokens",
                "Doubles the maximum context window length",
                "Forces the model to query an external SQL database",
                "B",
                "Low temperatures sharpen the softmax logit distribution, concentrating probability mass on the most likely token choices.",
            ),
            _q(
                "What does an LLM's 'context window' specify?",
                "The maximum number of concurrent API users",
                "The maximum combined input + output token budget the model can attend to in one pass",
                "The wall-clock timeout in seconds for an HTTP request",
                "The physical VRAM capacity of the user's laptop",
                "B",
                "The context window bounds total prompt tokens plus generated completion tokens processed within a single forward-generation session.",
            ),
            _q(
                "In prompt engineering, what distinguishes 'few-shot prompting' from 'zero-shot prompting'?",
                "Few-shot prompting includes illustrative input-output examples inside the prompt",
                "Few-shot prompting retrains model weights permanently via gradient descent",
                "Zero-shot prompting cannot follow JSON instructions",
                "Few-shot prompting skips tokenization completely",
                "A",
                "Few-shot prompting conditions in-context behavior by providing worked demonstrations without modifying model parameters.",
            ),
            _q(
                "What is an LLM 'hallucination'?",
                "An HTTP 429 rate-limit response from the server",
                "Generating fluent, confident-sounding statements or citations that are factually fabricated or unsupported",
                "Splitting a long word into multiple BPE tokens",
                "Caching repeated system prompts on the server",
                "B",
                "Because LLMs sample plausible token continuations rather than verifying truth against a knowledge base, they can invent plausible falsehoods.",
            ),
            _q(
                "Why is the `system` role message separated from `user` messages in chat completion APIs?",
                "To execute Python code directly on the client browser",
                "To establish high-level persona, behavioral rules, and output formatting constraints for the conversation",
                "To bypass token counting limits on billing",
                "To encrypt user messages end-to-end",
                "B",
                "System instructions set persistent behavioral guardrails and output contracts (such as strict JSON) for the assistant.",
            ),
            _q(
                "What does RAG (Retrieval-Augmented Generation) stand for and accomplish?",
                "Random Access Generation — shuffling training datasets randomly",
                "Retrieving relevant external documents at query time and grounding the LLM prompt with them",
                "Replacing Transformer attention layers with convolutional filters",
                "Reducing float32 weights into 1-bit integers",
                "B",
                "RAG injects up-to-date or private retrieved context into the prompt, reducing hallucinations and enabling grounded citations.",
            ),
            _q(
                "Which architectural family introduced in 'Attention Is All You Need' underpins modern LLMs?",
                "Recurrent Neural Networks (LSTM)",
                "Transformers using self-attention",
                "Support Vector Machines",
                "Markov Decision Trees",
                "B",
                "Transformers replace sequential recurrence with parallelizable multi-head self-attention mechanisms.",
            ),
            _q(
                "Why is validating LLM JSON output with a schema library like Pydantic v2 important in production applications?",
                "It guarantees the LLM never incurs API latency",
                "It strictly checks types, bounds, and enums before untrusted text reaches UI or database layers",
                "It automatically increases the model's parameter count",
                "It converts JSON responses into binary SQLite pages directly",
                "B",
                "Even with JSON mode, probabilistic outputs can violate field bounds or enum constraints, so deterministic schema validation is essential.",
            ),
        ],
        "Medium": [
            _q(
                "Why does standard full self-attention scale quadratically O(N^2) with sequence length N?",
                "Because tokenizers run two passes over every sentence",
                "Because each of the N query tokens computes dot-product attention scores against all N key tokens",
                "Because JSON parsing requires nested loops",
                "Because model weights are duplicated N times per layer",
                "B",
                "Forming the N x N attention matrix `Q K^T` requires O(N^2) compute and memory unless specialized sparse/linear approximations or FlashAttention tiling are used.",
            ),
            _q(
                "What does `top_p` (nucleus sampling) control during token decoding?",
                "Selects the smallest set of top-ranked tokens whose cumulative probability meets or exceeds p before sampling",
                "Fixes the output length to exactly p paragraphs",
                "Caps the number of API retries on timeout",
                "Prunes model attention heads whose weights fall below p",
                "A",
                "Nucleus sampling dynamically adapts candidate vocabulary breadth: narrow when the model is confident and broader when uncertainty is high.",
            ),
            _q(
                "What performance bottleneck does the KV (Key-Value) Cache solve during autoregressive LLM decoding?",
                "It eliminates the need to store model weights in GPU memory",
                "It caches previously computed Key and Value projections for past tokens so step t only computes attention for the newest token",
                "It compresses embeddings into 8-character strings",
                "It converts floating-point matrix multiplications into regex matches",
                "B",
                "Without KV caching, generating each new token would recompute Key/Value tensors for the entire prefix repeatedly.",
            ),
            _q(
                "Why do Transformers add Positional Encodings (or RoPE) to token embeddings?",
                "Self-attention is inherently permutation-equivariant and has no built-in notion of token sequence order",
                "To filter offensive vocabulary words during pre-training",
                "To convert English prompts into Unicode code points",
                "To balance GPU memory across PCIe slots",
                "A",
                "Without positional information injected into queries/keys or embeddings, attention treats a sequence like an unordered bag of tokens.",
            ),
            _q(
                "What is the primary limitation of using JSON mode (`response_format={'type': 'json_object'}`) alone without schema enforcement?",
                "JSON mode cannot return arrays or nested objects",
                "JSON mode guarantees syntactically valid JSON, NOT adherence to your specific field names, enums, or list lengths",
                "JSON mode disables system prompts completely",
                "JSON mode increases model temperature to 2.0 automatically",
                "B",
                "Syntactic JSON validity doesn't prevent missing keys, wrong enum strings (`'E'`), or wrong item counts—hence Pydantic validation + repair retries remain crucial.",
            ),
            _q(
                "In a RAG pipeline, why does chunking documents too large or too small hurt retrieval and generation quality?",
                "Too-small chunks lose surrounding context; too-large chunks dilute semantic embedding similarity and waste context budget",
                "Embeddings only work on chunks of exact length 512 bytes",
                "SQLite cannot store chunks larger than 100 characters",
                "Smaller chunks cause tokenization errors in UTF-8",
                "A",
                "Effective chunking balances semantic precision (focused vector similarity) with sufficient surrounding evidence for accurate synthesis.",
            ),
            _q(
                "What role does RLHF or DPO (Direct Preference Optimization) play after supervised fine-tuning (SFT)?",
                "Expanding the vocabulary from 50k to 500k tokens",
                "Aligning model responses with human helpfulness, truthfulness, and safety preferences",
                "Quantizing model checkpoints from FP16 to INT4",
                "Generating synthetic SQLite primary keys",
                "B",
                "Preference optimization tunes model behavior toward preferred response styles and away from unhelpful or unsafe completions.",
            ),
            _q(
                "Why are vector embeddings used for semantic retrieval in RAG instead of relying solely on exact keyword matching?",
                "Embeddings preserve conceptual similarity across synonyms and paraphrased phrasing in dense vector space",
                "Vector cosine similarity always executes faster than hash lookups",
                "Embeddings guarantee zero false positives in production",
                "Keyword search cannot index ASCII characters",
                "A",
                "Dense semantic vectors place conceptually related passages nearby even when exact surface keywords differ (e.g., 'latency' vs 'response delay').",
            ),
            _q(
                "What is a common failure mode when sending user-provided text directly inside the same prompt section as developer instructions?",
                "Prompt injection, where untrusted input attempts to override system instructions or output schemas",
                "Integer overflow inside the tokenizer vocabulary",
                "Automatic conversion of HTTP POST to GET",
                "Deadlock inside the client-side SQLite driver",
                "A",
                "Untrusted inputs can embed imperative instructions unless delimited, isolated in user messages, and verified via strict post-output validation.",
            ),
            _q(
                "When building a corrective LLM retry loop for schema repair, why should you feed back the specific Pydantic validation error?",
                "Sending raw HTTP stack traces lowers token cost",
                "Pinpointing exact failing fields (e.g., `questions[2].correct_option`) lets the model repair the defect in one targeted pass",
                "Pydantic errors automatically retrain model weights on the server",
                "Repeating the identical prompt without context always produces identical cached tokens",
                "B",
                "Explicit field-level error diagnostics give the model actionable constraints instead of forcing blind regeneration.",
            ),
        ],
    },
}


def resolve_curated_subject(subject: str) -> str | None:
    """Resolve user-supplied subject text to one of the 5 curated mock subjects."""
    normalized = " ".join(subject.strip().lower().split())
    return _SUBJECT_ALIASES.get(normalized)


def _rank_questions_by_topic(
    questions: list[dict[str, str]],
    topic: str,
) -> list[dict[str, str]]:
    """Prioritize curated questions whose text/explanation matches topic keywords."""
    keywords = {
        tok
        for tok in re.findall(r"[a-z0-9]+", topic.lower())
        if len(tok) >= 3
    }
    if not keywords:
        return list(questions)

    def _score(item: dict[str, str]) -> int:
        haystack = f"{item['question_text']} {item['explanation']}".lower()
        return sum(1 for kw in keywords if kw in haystack)

    # Python's Timsort is stable, so ties preserve the curated baseline ordering.
    return sorted(questions, key=_score, reverse=True)


def _build_dynamic_fallback_questions(request: QuizRequest) -> list[dict[str, str]]:
    """Synthesize realistic, Pydantic-valid MCQs for arbitrary custom subjects/topics."""
    subj = request.subject
    topic = request.topic
    diff = request.difficulty
    is_medium = diff == "Medium"

    templates: list[tuple[str, tuple[str, str, str, str], str, str]] = [
        (
            f"In {subj}, what is the primary conceptual goal of applying {topic}?",
            (
                f"To establish a well-defined, predictable mechanism for reasoning about {topic} problems",
                f"To eliminate all abstraction boundaries across {subj} modules permanently",
                f"To replace empirical verification with unvalidated assumptions",
                f"To avoid documenting core invariants in {subj} systems",
            ),
            "A",
            f"At the {diff.lower()} undergraduate level, {topic} provides structured rules and predictable behavior within {subj}.",
        ),
        (
            f"Which pitfall most frequently undermines learners working with {topic} in {subj}?",
            (
                f"Verifying boundary conditions before applying {topic}",
                f"Overlooking hidden assumptions and edge cases specific to {topic}",
                f"Separating domain specification from implementation details",
                f"Testing representative examples incrementally",
            ),
            "B",
            f"Misunderstanding boundary conditions and implicit assumptions around {topic} is a classic source of errors in {subj}.",
        ),
        (
            f"When evaluating two competing approaches to {topic} in {subj}, which criterion is most rigorous?",
            (
                f"Selecting whichever approach uses shorter variable names",
                f"Measuring correctness under constraints alongside resource and clarity trade-offs",
                f"Ignoring worst-case behavior in favor of anecdotal examples",
                f"Copying an unrelated pattern without checking {topic} preconditions",
            ),
            "B",
            f"University-level analysis in {subj} weighs invariant correctness together with complexity, maintainability, and {topic} constraints.",
        ),
        (
            f"Which precondition should be verified first before relying on {topic} in a {subj} workflow?",
            (
                f"Confirming input assumptions and invariants required by {topic} actually hold",
                f"Disabling error checks to improve baseline execution speed",
                f"Assuming every {subj} environment uses identical defaults",
                f"Skipping baseline test cases until production deployment",
            ),
            "A",
            f"Valid conclusions from {topic} depend on verifying its foundational assumptions before interpreting outputs.",
        ),
        (
            f"What makes an explanation of a {topic} concept in {subj} pedagogically sound?",
            (
                f"Restating the question stem verbatim without reasoning",
                f"Connecting the underlying principle of {topic} to why incorrect alternatives fail",
                f"Listing unrelated jargon from another discipline",
                f"Omitting concrete cause-and-effect relationships",
            ),
            "B",
            f"Strong academic reasoning in {subj} links the core mechanism of {topic} to clear causal justification and distractor elimination.",
        ),
        (
            (
                f"In an applied {subj} scenario involving {topic}, how should an engineer diagnose unexpected behavior?"
                if is_medium
                else f"Which practice helps reinforce foundational mastery of {topic} in {subj}?"
            ),
            (
                (
                    f"Change multiple variables simultaneously without isolating {topic}",
                    f"Delete existing assertions until warnings disappear",
                    f"Isolate minimal reproducible inputs and trace how {topic} transforms state step by step",
                    f"Rely exclusively on intuition without checking intermediate values",
                )
                if is_medium
                else (
                    f"Memorizing answers without tracing {topic} examples",
                    f"Avoiding feedback on missed questions",
                    f"Tracing small concrete examples of {topic} and explaining each transition",
                    f"Skipping conceptual definitions entirely",
                )
            ),
            "C",
            (
                f"Systematic isolation and step-by-step state inspection reliably expose subtle {topic} bugs in {subj}."
                if is_medium
                else f"Tracing worked examples solidifies mental models of {topic} across {subj}."
            ),
        ),
        (
            f"Why is modular separation valuable when integrating {topic} into larger {subj} projects?",
            (
                f"It prevents unit testing of individual components",
                f"It couples internal state tightly to external presentation logic",
                f"It hides system boundaries from code reviewers",
                f"It enables independent validation, reuse, and clearer reasoning around {topic}",
            ),
            "D",
            f"Decoupling {topic} logic behind clean interfaces improves testability and reduces accidental side effects in {subj}.",
        ),
        (
            f"Which statement reflects an accurate mental model of {topic} within {subj}?",
            (
                f"{topic} operates deterministically within defined rules and fails predictably when invariants break",
                f"{topic} guarantees optimal outcomes even when core constraints are violated",
                f"{topic} requires discarding structured validation in {subj}",
                f"{topic} applies only when inputs are empty",
            ),
            "A",
            f"Understanding both the capabilities and failure boundaries of {topic} is essential in {subj}.",
        ),
        (
            f"During peer review of a {subj} solution centered on {topic}, what signals high rigor?",
            (
                f"Implicit magic constants with zero justification",
                f"Explicit handling of edge cases, clear invariants, and verifiable outcomes for {topic}",
                f"Duplicating logic across unrelated files",
                f"Suppressing validation errors silently",
            ),
            "B",
            f"Explicit invariants and boundary coverage demonstrate mastery of {topic} rather than superficial familiarity.",
        ),
        (
            f"What is the best next step after discovering a misconception about {topic} during a {subj} assessment?",
            (
                f"Ignore missed questions and avoid revisiting the rationale",
                f"Switch topics permanently before resolving the gap",
                f"Review the explanation, contrast your choice against the correct rule, and retest {topic}",
                f"Delete the assessment history so errors are hidden",
            ),
            "C",
            f"Targeted review of incorrect answers closes conceptual gaps in {topic} far more effectively than passive rereading.",
        ),
    ]

    generated: list[dict[str, str]] = []
    for idx in range(request.num_questions):
        q_text, opts, ans, exp = templates[idx]
        generated.append(_q(q_text, opts[0], opts[1], opts[2], opts[3], ans, exp))
    return generated


def generate_mock_quiz(request: QuizRequest) -> QuizPayload:
    """Build a strictly Pydantic-validated QuizPayload using curated or adaptive mock MCQs."""
    curated_key = resolve_curated_subject(request.subject)
    if curated_key is not None:
        pool = CURATED_BANK[curated_key][request.difficulty]
        ranked = _rank_questions_by_topic(pool, request.topic)
        selected_questions = ranked[: request.num_questions]
    else:
        selected_questions = _build_dynamic_fallback_questions(request)

    return QuizPayload.model_validate(
        {
            "subject": request.subject,
            "topic": request.topic,
            "difficulty": request.difficulty,
            "questions": selected_questions,
        }
    )
