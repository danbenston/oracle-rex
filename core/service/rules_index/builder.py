"""Build the standalone SQLite FTS5 retrieval index.

The index is small (LRR ~600 chunks + tech ~160 chunks), so FTS5 with BM25
ranking — which ships in Python's stdlib ``sqlite3`` — is the whole retrieval
engine: zero new dependencies, zero per-request cost, deterministic. The index is
written to its OWN sqlite file (``core/data/index/ti_fts.sqlite3``), separate from
the app DB: it is read-only reference data, not app state, which sidesteps the
SQLite-vs-Postgres split and lets a deploy rebuild it cheaply (like
``collectstatic``).

**One index, many corpora.** The Living Rules Reference and the technology corpus
live in separate, independently versioned source JSONs but share ONE index. This
is deliberate: BM25 scores are relative to a single index's term statistics, so
two indexes cannot be merged into one ranked list without inventing a fusion
rule. A unified index gives correct cross-corpus ranking and leaves ``retrieve()``
unchanged — a tech chunk and a rule chunk compete on equal footing.

``topic`` and ``text`` are indexed; ``rule_id`` / ``parent_topic`` / ``kind`` are
stored but UNINDEXED (returned with each hit). Topic-name matches are a strong
signal for short questions, so retrieval weights ``topic`` above ``text`` at query
time via ``bm25()``. Each chunk carries a ``kind`` (``topic_intro`` / ``rule``
from the LRR, ``technology`` from the tech corpus) so callers can tell them apart.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
import sqlite3
from pathlib import Path
from typing import Callable

# Porter stemmer + unicode61 folding so "retreat" matches "retreating" and case/
# punctuation don't matter. Column order matters: indexed columns first, so the
# bm25() weights (topic, text) line up positionally.
_CREATE_SQL = """
CREATE VIRTUAL TABLE rules USING fts5(
    topic,
    text,
    rule_id UNINDEXED,
    parent_topic UNINDEXED,
    kind UNINDEXED,
    tokenize = 'porter unicode61'
);
"""


@dataclass(frozen=True)
class Source:
    """One corpus feeding the index: where it is, how to read it, and its label.

    ``loader`` turns the parsed JSON into ``(chunks, version)`` where each chunk is
    a dict with topic/text/rule_id/parent_topic/kind. Keeping the loader per-source
    is what lets two differently shaped corpora (LRR chunks vs. tech records) share
    one builder.
    """

    path: Path
    loader: Callable[[dict], tuple[list[dict], str]]
    label: str


def _lrr_chunks(data: dict) -> tuple[list[dict], str]:
    """LRR corpus: already chunk-shaped. Pass through, carrying its version."""
    chunks = data.get("chunks", [])
    version = (data.get("provenance") or {}).get("version", "")
    return list(chunks), str(version)


def _tech_retrieval_text(t: dict) -> str:
    """Render a tech as searchable body text.

    The card text alone isn't enough for retrieval: a question like "what does
    Gravity Drive require?" needs the prerequisites and colour to be present as
    words, not just structured fields. So we prepend the colour/faction/prereqs
    and append the card text (which for unit upgrades already includes the stats).
    """
    parts = [t["name"]]
    color = t.get("color")
    if color == "unit_upgrade":
        parts.append("unit upgrade technology")
    elif color:
        parts.append(f"{color} technology")
    if t.get("faction"):
        parts.append(f"{t['faction']} faction technology")
    prereqs = t.get("prerequisites") or []
    if prereqs:
        counts = Counter(prereqs)
        parts.append(
            "Prerequisites: " + ", ".join(f"{n} {c}" for c, n in counts.items())
        )
    if t.get("text"):
        parts.append(t["text"])
    return ". ".join(p for p in parts if p)


def _tech_chunks(data: dict) -> tuple[list[dict], str]:
    """Tech corpus: transform tech records into index chunks.

    The tech NAME is the chunk's rule_id (the citation key) and its topic (which
    bm25 weights heavily, so a named-tech question lands on the right chunk). A
    name can never collide with an LRR ``N.M`` rule id.
    """
    techs = data.get("technologies", [])
    version = (data.get("provenance") or {}).get("retrieved", "")
    chunks = [
        {
            "topic": t["name"],
            "text": _tech_retrieval_text(t),
            "rule_id": t["name"],
            "parent_topic": t.get("color") or "",
            "kind": "technology",
        }
        for t in techs
    ]
    return chunks, str(version)


def build_index(sources: list[Source], index_path: str | Path) -> dict:
    """Build the FTS5 index at *index_path* from one or more corpus sources.

    Overwrites any existing index file (a rebuild is cheap and deterministic).
    Returns a stats dict (total chunks, per-kind counts, per-source versions).
    """
    index_path = Path(index_path)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    if index_path.exists():
        index_path.unlink()

    all_chunks: list[dict] = []
    versions: dict[str, str] = {}
    for src in sources:
        data = json.loads(Path(src.path).read_text(encoding="utf-8"))
        chunks, version = src.loader(data)
        all_chunks.extend(chunks)
        versions[src.label] = version

    conn = sqlite3.connect(str(index_path))
    try:
        conn.execute(_CREATE_SQL)
        # A tiny meta table records provenance so a stale index is detectable.
        conn.execute("CREATE TABLE index_meta (key TEXT PRIMARY KEY, value TEXT);")
        conn.executemany(
            "INSERT INTO rules (topic, text, rule_id, parent_topic, kind) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (
                    c.get("topic", ""),
                    c.get("text", ""),
                    c.get("rule_id", ""),
                    c.get("parent_topic") or "",
                    c.get("kind", ""),
                )
                for c in all_chunks
            ],
        )
        meta = [("chunk_count", str(len(all_chunks)))]
        meta += [(f"source_version_{label}", str(v)) for label, v in versions.items()]
        conn.executemany(
            "INSERT INTO index_meta (key, value) VALUES (?, ?)", meta
        )
        conn.commit()
    finally:
        conn.close()

    by_kind = Counter(c.get("kind", "") for c in all_chunks)
    return {
        "index_path": str(index_path),
        "chunks": len(all_chunks),
        "by_kind": dict(by_kind),
        "versions": versions,
    }
