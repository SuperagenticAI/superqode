"""Standalone local-first SpecMem core storage engine.

Zero SuperQode imports and zero third-party dependencies (Python stdlib only).
Uses SQLite for transactional durable facts, revisions, evidence anchors,
typed relations, and suppression tombstones — with no LanceDB dependency.

Safety invariants:
- Explicit `PRAGMA secure_delete = ON` on every connection.
- Rollback journaling by default on SQLite < 3.54.0 (avoids WAL-reset bugs on
  older builds and avoids CVE-2026-119374 on persistent FTS5 secure-delete).
- When FTS5 is available on SQLite < 3.54.0, BM25 lexical ranking runs over an
  ephemeral in-memory FTS5 projection rebuilt from active rows and purged
  immediately on Forget — leaving zero forgotten text in persistent FTS shadow
  tables and requiring no blocking `VACUUM` on every deletion.
- Strict pre-filtering by authorized `(scope, owner_id)` partitions before
  ranking, counting, inspection, correction, or deletion.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

PROTOCOL_VERSION = 1

RECORD_KINDS = (
    "requirement",
    "decision",
    "check_result",
    "failure_repair",
    "procedure",
    "checkpoint",
    "observation",
)
LIFECYCLE_STATES = ("proposed", "accepted", "superseded", "retracted", "deleted")
APPLICABILITY_STATES = ("current", "uncertain", "stale", "outside_scope")
VERIFICATION_STATES = ("unverified", "observed", "user_confirmed")
SCOPES = ("task", "agent", "repo", "space")
RELATION_TYPES = (
    "implements",
    "verified_by",
    "contradicts",
    "supersedes",
    "derived_from",
)

_SQLITE_SAFE_FTS5_WAL_VERSION = (3, 54, 0)
_IDENT_SPLIT_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|[0-9]+")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_./:-]+")
_RAW_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{1,120}\b")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "we",
        "were",
        "with",
    }
)


class RevisionConflictError(ValueError):
    """Raised when an edit or forget targets a stale record revision."""


class ScopePermissionError(PermissionError):
    """Raised when a caller attempts to write or mutate outside permitted scopes."""


def is_exact_polarity_inversion(
    text_a: str,
    text_b: str,
    *,
    files_a: Sequence[str] = (),
    files_b: Sequence[str] = (),
    symbols_a: Sequence[str] = (),
    symbols_b: Sequence[str] = (),
) -> bool:
    """Only retire explicit Always/Never inversions with identical context.

    Other phrasing requires a reviewed predecessor. Keep the full predicate and
    all conditions literal, including identifier case and operators.
    """
    norm_files_a = {str(p).strip() for p in files_a if str(p).strip()}
    norm_files_b = {str(p).strip() for p in files_b if str(p).strip()}
    if norm_files_a != norm_files_b:
        return False
    norm_syms_a = {str(s).strip() for s in symbols_a if str(s).strip()}
    norm_syms_b = {str(s).strip() for s in symbols_b if str(s).strip()}
    if norm_syms_a != norm_syms_b:
        return False

    cue_a, _, rest_a = text_a.strip().partition(" ")
    cue_b, _, rest_b = text_b.strip().partition(" ")
    if {cue_a.casefold(), cue_b.casefold()} != {"always", "never"}:
        return False

    positive, negative = (rest_a, rest_b) if cue_a.casefold() == "always" else (rest_b, rest_a)
    positive, negative = positive.strip(), negative.strip()
    if not positive or not negative:
        return False
    if positive == negative:
        return True

    # Only the prohibition may append a simple replacement recommendation.
    body, sep, hint = negative.partition(";")
    return bool(
        sep
        and body.strip() == positive
        and re.fullmatch(r"(?:prefer|use)\s+[A-Za-z0-9_.+-]+", hint.strip(), re.IGNORECASE)
    )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def estimate_tokens(text: str) -> int:
    """Fast conservative token estimate (~4 chars per token)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return 0
    return max(1, (len(cleaned) + 3) // 4)


def _hash_key(namespace: str, value: str) -> str:
    return hashlib.sha256(f"{namespace}:{value}".encode("utf-8")).hexdigest()


def _normalize_text_for_hash(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def extract_search_tokens(
    text: str,
    *,
    symbols: Sequence[str] = (),
    paths: Sequence[str] = (),
    tags: Sequence[str] = (),
) -> list[tuple[str, str]]:
    """Extract exact identifiers, path anchors, and split lexical aliases.

    Preserves exact case-sensitive identifiers (e.g. ``parseHTTPResponse``,
    ``retry_after``, ``v2``) while also indexing camelCase/snake_case/path-part
    lowercase aliases so both exact symbol lookups and mixed natural-language
    queries work cleanly offline.
    """
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []

    def add(token: str, kind: str) -> None:
        cleaned = token.strip()
        if not cleaned or len(cleaned) > 160:
            return
        pair = (cleaned, kind)
        if pair not in seen:
            seen.add(pair)
            out.append(pair)

    for sym in symbols:
        s = str(sym or "").strip()
        if not s:
            continue
        add(s, "symbol")
        add(s.lower(), "alias")
        for part in re.split(r"[^A-Za-z0-9]+", s):
            if not part:
                continue
            for sub in _IDENT_SPLIT_RE.findall(part):
                low = sub.lower()
                if len(low) >= 2:
                    add(low, "alias")

    for raw_path in paths:
        p = str(raw_path or "").strip().replace("\\", "/")
        if not p:
            continue
        add(p, "path")
        add(p.lower(), "path_lower")
        base = p.rsplit("/", 1)[-1]
        if base:
            add(base, "path")
            add(base.lower(), "alias")
        for part in re.split(r"[/._-]+", p):
            low = part.lower()
            if len(low) >= 2:
                add(low, "alias")

    for tag in tags:
        t = str(tag or "").strip().lower()
        if t:
            add(t, "tag")

    body = str(text or "")
    for ident in _RAW_IDENT_RE.findall(body):
        if "_" in ident or any(ch.isupper() for ch in ident[1:]):
            add(ident, "ident")
        for sub in _IDENT_SPLIT_RE.findall(ident.replace("_", " ")):
            low = sub.lower()
            if len(low) >= 2 and low not in _STOPWORDS:
                add(low, "term")

    for raw in _TOKEN_RE.findall(body):
        low = raw.lower().strip(".:/-")
        if len(low) >= 2 and low not in _STOPWORDS:
            add(low, "term")
        for part in re.split(r"[/._:-]+", raw):
            part_low = part.lower()
            if len(part_low) >= 2 and part_low not in _STOPWORDS:
                add(part_low, "term")

    return out


def _fts_query_terms(query: str) -> str:
    """Build a safe quoted FTS5 OR query from user text."""
    raw_terms: list[str] = []
    seen: set[str] = set()
    for token in _TOKEN_RE.findall(query or ""):
        for piece in re.split(r"[^A-Za-z0-9_]+", token):
            low = piece.lower()
            if len(low) < 2 or low in _STOPWORDS:
                continue
            if low not in seen:
                seen.add(low)
                raw_terms.append(low)
            for sub in _IDENT_SPLIT_RE.findall(piece.replace("_", " ")):
                sub_low = sub.lower()
                if len(sub_low) >= 2 and sub_low not in _STOPWORDS and sub_low not in seen:
                    seen.add(sub_low)
                    raw_terms.append(sub_low)
    if not raw_terms:
        return ""
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in raw_terms[:16])


@dataclass(frozen=True)
class EvidenceRef:
    """Grounded provenance anchor linking a memory record to real artifacts."""

    job_id: str = ""
    turn_id: str = ""
    commit_sha: str = ""
    branch: str = ""
    file_paths: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    file_blobs: dict[str, str] = field(default_factory=dict)
    check_command: str = ""
    exit_code: int | None = None
    source_provider: str = ""
    import_locator: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "turn_id": self.turn_id,
            "commit_sha": self.commit_sha,
            "branch": self.branch,
            "file_paths": list(self.file_paths),
            "symbols": list(self.symbols),
            "file_blobs": dict(self.file_blobs),
            "check_command": self.check_command,
            "exit_code": self.exit_code,
            "source_provider": self.source_provider,
            "import_locator": self.import_locator,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvidenceRef":
        blobs_raw = data.get("file_blobs")
        blobs = (
            {str(k): str(v) for k, v in blobs_raw.items() if k and v is not None}
            if isinstance(blobs_raw, dict)
            else {}
        )
        raw_exit = data.get("exit_code")
        exit_code = (
            raw_exit if isinstance(raw_exit, int) and not isinstance(raw_exit, bool) else None
        )
        return cls(
            job_id=str(data.get("job_id") or ""),
            turn_id=str(data.get("turn_id") or ""),
            commit_sha=str(data.get("commit_sha") or ""),
            branch=str(data.get("branch") or ""),
            file_paths=tuple(str(p) for p in (data.get("file_paths") or ()) if str(p).strip()),
            symbols=tuple(str(s) for s in (data.get("symbols") or ()) if str(s).strip()),
            file_blobs=blobs,
            check_command=str(data.get("check_command") or ""),
            exit_code=exit_code,
            source_provider=str(data.get("source_provider") or ""),
            import_locator=str(data.get("import_locator") or ""),
        )


@dataclass(frozen=True)
class RepoSnapshot:
    """Current repository checkout state for deterministic staleness checks."""

    repo_id: str = ""
    commit_sha: str = ""
    branch: str = ""
    file_blobs: dict[str, str | None] = field(default_factory=dict)
    dirty_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class RelationLink:
    """Directed typed edge between two memory records."""

    target_id: str
    relation: str

    def to_dict(self) -> dict[str, str]:
        return {"target_id": self.target_id, "relation": self.relation}


@dataclass(frozen=True)
class SpecMemoryRecord:
    """Durable, versioned SpecMem memory item."""

    id: str
    revision: int
    kind: str
    text: str
    scope: str
    owner_id: str
    repo_id: str
    status: str = "accepted"
    verification: str = "unverified"
    source_key: str = ""
    tags: tuple[str, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    links: tuple[RelationLink, ...] = ()
    pinned: bool = False
    superseded_by: str = ""
    created_at: str = ""
    updated_at: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "revision": self.revision,
            "kind": self.kind,
            "text": self.text,
            "scope": self.scope,
            "owner_id": self.owner_id,
            "repo_id": self.repo_id,
            "status": self.status,
            "verification": self.verification,
            "source_key": self.source_key,
            "tags": list(self.tags),
            "evidence": [ev.to_dict() for ev in self.evidence],
            "links": [link.to_dict() for link in self.links],
            "pinned": self.pinned,
            "superseded_by": self.superseded_by,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class RecallHit:
    """One ranked recall result with applicability and inclusion explanation."""

    record: SpecMemoryRecord
    score: float
    applicability: str
    applicability_reason: str = ""
    match_reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "record": self.record.to_dict(),
            "score": round(self.score, 6),
            "applicability": self.applicability,
            "applicability_reason": self.applicability_reason,
            "match_reasons": list(self.match_reasons),
        }


@dataclass(frozen=True)
class RecallResult:
    """Bounded recall bundle separating active evidence from stale warnings."""

    items: tuple[RecallHit, ...] = ()
    stale: tuple[RecallHit, ...] = ()
    generation: int = 0
    estimated_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [hit.to_dict() for hit in self.items],
            "stale": [hit.to_dict() for hit in self.stale],
            "generation": self.generation,
            "estimated_tokens": self.estimated_tokens,
        }


@dataclass(frozen=True)
class ForgetReceipt:
    """Explicit result of a forget operation."""

    forgotten: bool
    record_id: str = ""
    removed_ids: tuple[str, ...] = ()
    remaining_copies: tuple[str, ...] = ()
    generation: int = 0
    reason: str = ""
    status: str = "removed_locally"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {
            "removed_ids": list(self.removed_ids),
            "remaining_copies": list(self.remaining_copies),
        }


def evaluate_applicability(
    record: SpecMemoryRecord,
    snapshot: RepoSnapshot | None,
) -> tuple[str, str]:
    """Deterministically evaluate whether a record applies to the current checkout.

    Returns ``(applicability, reason)``. Never executes model calls.
    Any record anchored to file blobs or checkout checks is marked ``uncertain``
    when the checkout snapshot is missing or cannot verify every required file.
    """
    if record.status in ("deleted", "retracted"):
        return "outside_scope", f"Record status is {record.status}"

    has_file_blobs = any(bool(ev.file_blobs) for ev in record.evidence)
    has_check_anchors = record.kind == "check_result" and any(
        bool(ev.commit_sha or ev.file_paths) for ev in record.evidence
    )
    if snapshot is None:
        if has_file_blobs or has_check_anchors:
            return (
                "uncertain",
                "Checkout snapshot unavailable to verify anchored evidence",
            )
        return "current", ""
    if snapshot.repo_id and record.repo_id and snapshot.repo_id != record.repo_id:
        return "outside_scope", "Record belongs to a different repository"

    dirty = set(snapshot.dirty_paths or ())
    checked_blob = False
    unverified_paths: list[str] = []
    for ev in record.evidence:
        if ev.file_blobs:
            for rel_path, expected_oid in ev.file_blobs.items():
                if rel_path in snapshot.file_blobs:
                    checked_blob = True
                    current_oid = snapshot.file_blobs[rel_path]
                    if current_oid is None:
                        return (
                            "stale",
                            f"Anchored file {rel_path} no longer exists on this checkout",
                        )
                    if current_oid != expected_oid:
                        return (
                            "stale",
                            f"Anchored file {rel_path} changed since this memory was recorded",
                        )
                elif rel_path in dirty:
                    return "stale", f"Anchored file {rel_path} has uncommitted edits"
                else:
                    unverified_paths.append(rel_path)
        if record.kind == "check_result":
            if ev.commit_sha and not snapshot.commit_sha and not ev.file_blobs:
                return "uncertain", "Checked commit cannot be verified"
            if ev.file_paths and any(path in dirty for path in ev.file_paths):
                return "stale", "Checked files have uncommitted edits"
            if ev.commit_sha and snapshot.commit_sha and ev.commit_sha != snapshot.commit_sha:
                if not ev.file_blobs or unverified_paths:
                    return (
                        "stale",
                        f"Check ran on commit {ev.commit_sha[:8]}, current checkout is {snapshot.commit_sha[:8]}",
                    )

    if unverified_paths:
        return (
            "uncertain",
            f"Anchored file(s) not verified against checkout: {', '.join(unverified_paths[:3])}",
        )

    if checked_blob:
        return "current", "Anchored files match this checkout"

    for ev in record.evidence:
        if ev.branch and snapshot.branch and ev.branch != snapshot.branch:
            if record.kind in ("check_result", "failure_repair"):
                return (
                    "stale",
                    f"Recorded on branch {ev.branch}; current branch is {snapshot.branch}",
                )
            return (
                "uncertain",
                f"Recorded on branch {ev.branch}; current branch is {snapshot.branch}",
            )

    return "current", ""


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    scope TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    repo_id TEXT NOT NULL,
    status TEXT NOT NULL,
    verification TEXT NOT NULL,
    source_key TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    pinned INTEGER NOT NULL DEFAULT 0,
    superseded_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_records_partition
    ON records(scope, owner_id, status, updated_at);
CREATE INDEX IF NOT EXISTS idx_records_source_key
    ON records(scope, owner_id, source_key)
    WHERE source_key != '';

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY (record_id) REFERENCES records(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_evidence_record ON evidence(record_id);

CREATE TABLE IF NOT EXISTS relations (
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    PRIMARY KEY (source_id, target_id, relation),
    FOREIGN KEY (source_id) REFERENCES records(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_relations_target ON relations(target_id, relation);

CREATE TABLE IF NOT EXISTS record_tokens (
    record_id TEXT NOT NULL,
    token TEXT NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY (record_id, token, kind),
    FOREIGN KEY (record_id) REFERENCES records(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tokens_lookup ON record_tokens(token, kind, record_id);

CREATE TABLE IF NOT EXISTS suppressions (
    hash_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _probe_fts5() -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE _fts_probe USING fts5(content)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()


class SpecMemStore:
    """Durable, pure-Python, single-writer SQLite memory store for one repository."""

    def __init__(self, db_path: str | Path, *, repo_id: str = "") -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.repo_id = repo_id
        self._lock = threading.RLock()
        self._sqlite_version = sqlite3.sqlite_version_info
        self._fts5_available = _probe_fts5()
        self._conn = self._open_disk_connection()
        self._fts_conn: sqlite3.Connection | None = None
        self._closed = False
        try:
            self._init_schema()
            self._data_version = self._conn.execute("PRAGMA data_version").fetchone()[0]
            self._init_ephemeral_fts()
        except Exception:
            self.close()
            raise

    def _open_disk_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        # Stay on rollback journal below SQLite 3.54.0 to avoid both the
        # WAL-reset concurrency bug and persistent FTS5 secure-delete issues.
        journal = "WAL" if self._sqlite_version >= _SQLITE_SAFE_FTS5_WAL_VERSION else "DELETE"
        conn.execute(f"PRAGMA journal_mode = {journal}")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    "INSERT OR IGNORE INTO meta(key, value) VALUES('protocol_version', ?)",
                    (str(PROTOCOL_VERSION),),
                )
                self._conn.execute(
                    "INSERT OR IGNORE INTO meta(key, value) VALUES('generation', '1')"
                )
                if self.repo_id:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO meta(key, value) VALUES('repo_id', ?)",
                        (self.repo_id,),
                    )
                saved = self._conn.execute("SELECT value FROM meta WHERE key='repo_id'").fetchone()
                if saved:
                    if self.repo_id and self.repo_id != saved[0]:
                        raise ScopePermissionError(
                            "Memory database belongs to a different repository"
                        )
                    self.repo_id = saved[0]
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def _init_ephemeral_fts(self) -> None:
        if not self._fts5_available:
            self._fts_conn = None
            return
        with self._lock:
            if self._fts_conn is not None:
                self._fts_conn.close()
            mem = sqlite3.connect(":memory:", check_same_thread=False)
            mem.execute(
                "CREATE VIRTUAL TABLE fts_records USING fts5("
                "record_id UNINDEXED, scope UNINDEXED, owner_id UNINDEXED, status UNINDEXED, text, tags, symbols, paths, tokenize='unicode61')"
            )
            rows = self._conn.execute(
                "SELECT id, scope, owner_id, status, text, tags_json FROM records WHERE status NOT IN ('deleted', 'retracted')"
            ).fetchall()
            evidence_by_id: dict[str, list[sqlite3.Row]] = {}
            for evidence_row in self._conn.execute("SELECT record_id, payload_json FROM evidence"):
                evidence_by_id.setdefault(evidence_row["record_id"], []).append(evidence_row)
            for row in rows:
                ev_rows = evidence_by_id.get(row["id"], [])
                symbols: list[str] = []
                paths: list[str] = []
                for ev_row in ev_rows:
                    ev = EvidenceRef.from_dict(json.loads(ev_row["payload_json"]))
                    symbols.extend(ev.symbols)
                    paths.extend(ev.file_paths)
                tags = json.loads(row["tags_json"] or "[]")
                mem.execute(
                    "INSERT INTO fts_records(record_id, scope, owner_id, status, text, tags, symbols, paths) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        row["id"],
                        row["scope"],
                        row["owner_id"],
                        row["status"],
                        row["text"],
                        " ".join(str(t) for t in tags),
                        " ".join(symbols),
                        " ".join(paths),
                    ),
                )
            mem.commit()
            self._fts_conn = mem

    def _fts_upsert(
        self,
        record_id: str,
        text: str,
        tags: Sequence[str],
        evidence: Sequence[EvidenceRef],
    ) -> None:
        if self._fts_conn is None:
            return
        symbols = [s for ev in evidence for s in ev.symbols]
        paths = [p for ev in evidence for p in ev.file_paths]
        attributes = self._conn.execute(
            "SELECT scope, owner_id, status FROM records WHERE id = ?", (record_id,)
        ).fetchone()
        self._fts_conn.execute("DELETE FROM fts_records WHERE record_id = ?", (record_id,))
        if attributes is None:
            self._fts_conn.commit()
            return
        self._fts_conn.execute(
            "INSERT INTO fts_records(record_id, scope, owner_id, status, text, tags, symbols, paths) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, *attributes, text, " ".join(tags), " ".join(symbols), " ".join(paths)),
        )
        self._fts_conn.commit()

    def _fts_delete(self, record_ids: Iterable[str]) -> None:
        if self._fts_conn is None:
            return
        ids = [rid for rid in record_ids if rid]
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        self._fts_conn.execute(f"DELETE FROM fts_records WHERE record_id IN ({placeholders})", ids)
        self._fts_conn.commit()

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("SpecMemStore is closed")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._fts_conn is not None:
                self._fts_conn.close()
                self._fts_conn = None
            self._conn.close()

    def __enter__(self) -> "SpecMemStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def generation(self) -> int:
        with self._lock:
            self._ensure_open()
            row = self._conn.execute("SELECT value FROM meta WHERE key = 'generation'").fetchone()
            return int(row["value"]) if row else 1

    def _bump_generation_tx(self) -> int:
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'generation'").fetchone()
        next_gen = (int(row["value"]) if row else 1) + 1
        self._conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('generation', ?)",
            (str(next_gen),),
        )
        return next_gen

    def capabilities(self) -> dict[str, Any]:
        with self._lock:
            self._ensure_open()
            return {
                "protocol_version": PROTOCOL_VERSION,
                "provider": "specmem",
                "local": True,
                "sqlite_version": sqlite3.sqlite_version,
                "fts5_available": self._fts5_available,
                "fts5_mode": "ephemeral_in_memory" if self._fts5_available else "token_table",
                "secure_delete": True,
                "lancedb_free": True,
                "scopes": list(SCOPES),
                "operations": [
                    "capabilities",
                    "recall",
                    "inspect",
                    "remember",
                    "observe",
                    "correct",
                    "forget",
                    "clear",
                    "export",
                    "import",
                ],
                "deletion_semantics": "transactional_delete_with_secure_delete_and_ephemeral_fts_purge",
            }

    def _hydrate_record(self, row: sqlite3.Row) -> SpecMemoryRecord:
        ev_rows = self._conn.execute(
            "SELECT payload_json FROM evidence WHERE record_id = ? ORDER BY id ASC",
            (row["id"],),
        ).fetchall()
        evidence = tuple(EvidenceRef.from_dict(json.loads(r["payload_json"])) for r in ev_rows)
        rel_rows = self._conn.execute(
            "SELECT target_id, relation FROM relations WHERE source_id = ? ORDER BY relation, target_id",
            (row["id"],),
        ).fetchall()
        links = tuple(
            RelationLink(target_id=r["target_id"], relation=r["relation"]) for r in rel_rows
        )
        return SpecMemoryRecord(
            id=row["id"],
            revision=int(row["revision"]),
            kind=row["kind"],
            text=row["text"],
            scope=row["scope"],
            owner_id=row["owner_id"],
            repo_id=row["repo_id"],
            status=row["status"],
            verification=row["verification"],
            source_key=row["source_key"],
            tags=tuple(str(t) for t in json.loads(row["tags_json"] or "[]")),
            evidence=evidence,
            links=links,
            pinned=bool(row["pinned"]),
            superseded_by=row["superseded_by"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            metadata=dict(json.loads(row["metadata_json"] or "{}")),
        )

    def _is_suppressed_tx(self, scope: str, owner_id: str, hash_key: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM suppressions WHERE hash_key = ? AND scope = ? AND owner_id = ?",
            (hash_key, scope, owner_id),
        ).fetchone()
        return row is not None

    def _write_record_tx(
        self,
        *,
        record_id: str,
        revision: int,
        kind: str,
        text: str,
        scope: str,
        owner_id: str,
        repo_id: str,
        status: str,
        verification: str,
        source_key: str,
        tags: tuple[str, ...],
        evidence: tuple[EvidenceRef, ...],
        links: tuple[RelationLink, ...],
        pinned: bool,
        superseded_by: str,
        created_at: str,
        updated_at: str,
        metadata: dict[str, Any],
    ) -> SpecMemoryRecord:
        if self.repo_id and repo_id and self.repo_id != repo_id:
            raise ScopePermissionError("Record belongs to a different repository")
        self._conn.execute(
            """
            INSERT INTO records (
                id, revision, kind, text, scope, owner_id, repo_id,
                status, verification, source_key, tags_json, pinned,
                superseded_by, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                revision,
                kind,
                text,
                scope,
                owner_id,
                repo_id,
                status,
                verification,
                source_key,
                json.dumps(list(tags), ensure_ascii=False),
                1 if pinned else 0,
                superseded_by,
                created_at,
                updated_at,
                json.dumps(metadata, ensure_ascii=False),
            ),
        )
        for ev in evidence:
            self._conn.execute(
                "INSERT INTO evidence(record_id, payload_json) VALUES(?, ?)",
                (record_id, json.dumps(ev.to_dict(), ensure_ascii=False)),
            )
        for link in links:
            if link.relation not in RELATION_TYPES:
                raise ValueError(f"Unsupported relation type: {link.relation}")
            self._conn.execute(
                "INSERT OR IGNORE INTO relations(source_id, target_id, relation) VALUES(?, ?, ?)",
                (record_id, link.target_id, link.relation),
            )

        all_symbols = [s for ev in evidence for s in ev.symbols]
        all_paths = [p for ev in evidence for p in ev.file_paths]
        tokens = extract_search_tokens(text, symbols=all_symbols, paths=all_paths, tags=tags)
        self._conn.executemany(
            "INSERT OR IGNORE INTO record_tokens(record_id, token, kind) VALUES(?, ?, ?)",
            [(record_id, tok, tok_kind) for tok, tok_kind in tokens],
        )
        return SpecMemoryRecord(
            id=record_id,
            revision=revision,
            kind=kind,
            text=text,
            scope=scope,
            owner_id=owner_id,
            repo_id=repo_id,
            status=status,
            verification=verification,
            source_key=source_key,
            tags=tags,
            evidence=evidence,
            links=links,
            pinned=pinned,
            superseded_by=superseded_by,
            created_at=created_at,
            updated_at=updated_at,
            metadata=dict(metadata),
        )

    def remember(
        self,
        text: str,
        *,
        scope: str,
        owner_id: str,
        repo_id: str = "",
        kind: str = "decision",
        status: str = "accepted",
        verification: str = "user_confirmed",
        source_key: str = "",
        tags: Sequence[str] = (),
        evidence: Sequence[EvidenceRef] = (),
        links: Sequence[RelationLink] = (),
        pinned: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> SpecMemoryRecord | None:
        """Incrementally store a memory record (idempotent on ``source_key``).

        Returns ``None`` if ``source_key`` was previously suppressed by Forget.
        """
        cleaned_text = str(text or "").strip()
        if not cleaned_text:
            raise ValueError("Memory text cannot be empty")
        if scope not in SCOPES:
            raise ValueError(f"Unsupported scope: {scope}")
        cleaned_owner = str(owner_id or "").strip()
        if not cleaned_owner:
            raise ValueError("owner_id is required")
        if kind not in RECORD_KINDS:
            raise ValueError(f"Unsupported record kind: {kind}")
        if status not in LIFECYCLE_STATES or status == "deleted":
            raise ValueError(f"Unsupported initial status: {status}")
        if verification not in VERIFICATION_STATES:
            raise ValueError(f"Unsupported verification state: {verification}")

        cleaned_tags = tuple(dict.fromkeys(str(t).strip() for t in tags if str(t).strip()))
        ev_tuple = tuple(evidence)
        link_tuple = tuple(links)
        meta = dict(metadata or {})
        effective_repo = repo_id or self.repo_id
        cleaned_source_key = str(source_key or "").strip()

        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                if (
                    status == "proposed" or verification != "user_confirmed"
                ) and self._is_suppressed_tx(
                    scope,
                    cleaned_owner,
                    _hash_key("text", _normalize_text_for_hash(cleaned_text)),
                ):
                    self._conn.execute("ROLLBACK")
                    return None
                if cleaned_source_key:
                    if self._is_suppressed_tx(
                        scope,
                        cleaned_owner,
                        _hash_key("source_key", cleaned_source_key),
                    ):
                        self._conn.execute("ROLLBACK")
                        return None
                    existing = self._conn.execute(
                        "SELECT * FROM records WHERE scope = ? AND owner_id = ? AND source_key = ? "
                        "AND status != 'deleted' LIMIT 1",
                        (scope, cleaned_owner, cleaned_source_key),
                    ).fetchone()
                    if existing is not None:
                        record = self._hydrate_record(existing)
                        self._conn.execute("COMMIT")
                        return record

                now = utc_now_iso()
                record_id = f"mem_{uuid.uuid4().hex[:16]}"
                record = self._write_record_tx(
                    record_id=record_id,
                    revision=1,
                    kind=kind,
                    text=cleaned_text,
                    scope=scope,
                    owner_id=cleaned_owner,
                    repo_id=effective_repo,
                    status=status,
                    verification=verification,
                    source_key=cleaned_source_key,
                    tags=cleaned_tags,
                    evidence=ev_tuple,
                    links=link_tuple,
                    pinned=bool(pinned),
                    superseded_by="",
                    created_at=now,
                    updated_at=now,
                    metadata=meta,
                )
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

            self._fts_upsert(record.id, record.text, record.tags, record.evidence)
            return record

    def observe(
        self,
        text: str,
        *,
        scope: str,
        owner_id: str,
        source_key: str,
        repo_id: str = "",
        kind: str = "check_result",
        verification: str = "observed",
        tags: Sequence[str] = (),
        evidence: Sequence[EvidenceRef] = (),
        links: Sequence[RelationLink] = (),
        metadata: dict[str, Any] | None = None,
    ) -> SpecMemoryRecord | None:
        """Record an idempotent host-attested observation from a coding run."""
        if not str(source_key or "").strip():
            raise ValueError("observe requires a stable non-empty source_key")
        return self.remember(
            text,
            scope=scope,
            owner_id=owner_id,
            repo_id=repo_id,
            kind=kind,
            status="accepted",
            verification=verification,
            source_key=source_key,
            tags=tags,
            evidence=evidence,
            links=links,
            pinned=False,
            metadata=metadata,
        )

    def _scope_clause(self, allowed_scopes: Sequence[tuple[str, str]]) -> tuple[str, list[str]]:
        clean = [(str(s), str(o)) for s, o in allowed_scopes if str(s) in SCOPES and str(o).strip()]
        if not clean:
            return "1 = 0", []
        parts = []
        params: list[str] = []
        for scope, owner_id in clean:
            parts.append("(scope = ? AND owner_id = ?)")
            params.extend([scope, owner_id])
        return "(" + " OR ".join(parts) + ")", params

    def inspect(
        self,
        record_id: str,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        repo_snapshot: RepoSnapshot | None = None,
    ) -> dict[str, Any] | None:
        """Inspect one record strictly within ``allowed_scopes``.

        Returns ``None`` if the record does not exist OR lies outside
        ``allowed_scopes`` so unauthorized callers cannot probe record existence.
        """
        if not isinstance(record_id, str) or not record_id.strip():
            return None
        clause, scope_params = self._scope_clause(allowed_scopes)
        with self._lock:
            self._ensure_open()
            row = self._conn.execute(
                f"SELECT * FROM records WHERE id = ? AND status != 'deleted' AND {clause}",
                [record_id.strip(), *scope_params],
            ).fetchone()
            if row is None:
                return None
            record = self._hydrate_record(row)
            applicability, reason = evaluate_applicability(record, repo_snapshot)
            return {
                "record": record.to_dict(),
                "applicability": applicability,
                "applicability_reason": reason,
            }

    def list_records(
        self,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        repo_snapshot: RepoSnapshot | None = None,
        include_history: bool = False,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List authorized records for inspector UI views."""
        clause, scope_params = self._scope_clause(allowed_scopes)
        status_filter = (
            "status NOT IN ('deleted', 'retracted')"
            if include_history
            else "status IN ('accepted', 'proposed')"
        )
        capped = max(1, min(int(limit), 500))
        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(
                f"SELECT * FROM records WHERE {status_filter} AND {clause} "
                "ORDER BY pinned DESC, updated_at DESC, id DESC LIMIT ?",
                [*scope_params, capped],
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                record = self._hydrate_record(row)
                applicability, reason = evaluate_applicability(record, repo_snapshot)
                out.append(
                    {
                        "record": record.to_dict(),
                        "applicability": applicability,
                        "applicability_reason": reason,
                    }
                )
            return out

    def count_records(
        self,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        include_history: bool = False,
        proposals_only: bool = False,
    ) -> int:
        clause, scope_params = self._scope_clause(allowed_scopes)
        status_filter = (
            "status NOT IN ('deleted', 'retracted')"
            if include_history
            else "status IN ('accepted', 'proposed')"
        )
        if proposals_only:
            status_filter = "status = 'proposed'"
        with self._lock:
            self._ensure_open()
            row = self._conn.execute(
                f"SELECT COUNT(*) AS cnt FROM records WHERE {status_filter} AND {clause}",
                scope_params,
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def correct(
        self,
        record_id: str,
        *,
        expected_revision: int,
        new_text: str,
        allowed_scopes: Sequence[tuple[str, str]],
        reason: str = "",
        evidence: Sequence[EvidenceRef] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SpecMemoryRecord:
        """Supersede an authorized memory record with optimistic revision locking."""
        cleaned_text = str(new_text or "").strip()
        if not cleaned_text:
            raise ValueError("Corrected memory text cannot be empty")
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("Valid record_id is required")

        clause, scope_params = self._scope_clause(allowed_scopes)
        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    f"SELECT * FROM records WHERE id = ? AND status != 'deleted' AND {clause}",
                    [record_id.strip(), *scope_params],
                ).fetchone()
                if row is None:
                    raise KeyError("Memory record not found in permitted scope")
                old = self._hydrate_record(row)
                if old.status == "proposed":
                    raise ValueError("Accept this proposal before correcting it")
                if old.status == "superseded" or old.superseded_by:
                    raise RevisionConflictError(
                        f"Memory record {old.id} was already superseded by {old.superseded_by or 'a newer revision'}"
                    )
                if old.revision != int(expected_revision):
                    raise RevisionConflictError(
                        f"Memory revision mismatch: expected {expected_revision}, current is {old.revision}"
                    )
                now = utc_now_iso()
                new_id = f"mem_{uuid.uuid4().hex[:16]}"

                # Find active dependent derivatives (such as promoted repo-scope copies)
                # within allowed_scopes so obsolete shared advice never stays active.
                invalidated_ids: list[str] = []
                visited_deriv = {old.id}
                queue_deriv = [old.id]
                while queue_deriv:
                    src_id = queue_deriv.pop(0)
                    derivs = self._conn.execute(
                        f"SELECT r.id FROM relations rel JOIN records r ON r.id = rel.source_id "
                        f"WHERE rel.target_id = ? AND rel.relation = 'derived_from' "
                        f"AND r.status NOT IN ('deleted', 'retracted', 'superseded') AND {clause}",
                        [src_id, *scope_params],
                    ).fetchall()
                    for drow in derivs:
                        did = str(drow["id"])
                        if did not in visited_deriv:
                            visited_deriv.add(did)
                            invalidated_ids.append(did)
                            queue_deriv.append(did)

                if metadata is not None:
                    meta = dict(metadata)
                else:
                    meta = dict(old.metadata)
                    if evidence is not None:
                        meta.pop("symbol_hashes", None)
                        meta.pop("module_ast_hashes", None)
                if reason.strip():
                    meta["correction_reason"] = reason.strip()
                meta["supersedes_id"] = old.id
                if invalidated_ids:
                    meta["invalidated_derivatives"] = list(invalidated_ids)
                new_links = tuple(
                    dict.fromkeys(
                        (
                            *old.links,
                            RelationLink(target_id=old.id, relation="supersedes"),
                            *(
                                RelationLink(target_id=did, relation="supersedes")
                                for did in invalidated_ids
                            ),
                        )
                    )
                )
                new_record = self._write_record_tx(
                    record_id=new_id,
                    revision=old.revision + 1,
                    kind=old.kind,
                    text=cleaned_text,
                    scope=old.scope,
                    owner_id=old.owner_id,
                    repo_id=old.repo_id,
                    status="accepted",
                    verification="user_confirmed",
                    source_key="",
                    tags=old.tags,
                    evidence=tuple(evidence) if evidence is not None else old.evidence,
                    links=new_links,
                    pinned=old.pinned,
                    superseded_by="",
                    created_at=now,
                    updated_at=now,
                    metadata=meta,
                )
                self._conn.execute(
                    "UPDATE records SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?",
                    (new_id, now, old.id),
                )
                for did in invalidated_ids:
                    self._conn.execute(
                        "UPDATE records SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?",
                        (new_id, now, did),
                    )
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

            self._fts_delete([old.id, *invalidated_ids])
            self._fts_upsert(new_record.id, new_record.text, new_record.tags, new_record.evidence)
            return new_record

    def accept_proposal(
        self,
        record_id: str,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
    ) -> SpecMemoryRecord:
        """Promote a reviewed imported proposal into active accepted memory."""
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("Memory record ID is required")
        clause, scope_params = self._scope_clause(allowed_scopes)
        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    f"SELECT * FROM records WHERE id = ? AND status = 'proposed' AND {clause}",
                    [record_id.strip(), *scope_params],
                ).fetchone()
                if row is None:
                    raise KeyError("Proposed memory record not found in permitted scope")
                now = utc_now_iso()
                self._conn.execute(
                    "UPDATE records SET status = 'accepted', verification = 'user_confirmed', "
                    "updated_at = ? WHERE id = ?",
                    (now, row["id"]),
                )
                updated_row = self._conn.execute(
                    "SELECT * FROM records WHERE id = ?", (row["id"],)
                ).fetchone()
                rec = self._hydrate_record(updated_row)
                if rec.scope == "agent":
                    rec_files = [p for e in rec.evidence for p in e.file_paths]
                    rec_syms = [s for e in rec.evidence for s in e.symbols]
                    peers = self._conn.execute(
                        f"SELECT * FROM records WHERE status = 'accepted' AND scope = 'agent' "
                        f"AND owner_id = ? AND id != ? AND {clause}",
                        [rec.owner_id, rec.id, *scope_params],
                    ).fetchall()
                    superseded_ids: list[str] = []
                    for peer_row in peers:
                        peer = self._hydrate_record(peer_row)
                        peer_files = [p for e in peer.evidence for p in e.file_paths]
                        peer_syms = [s for e in peer.evidence for s in e.symbols]
                        if is_exact_polarity_inversion(
                            rec.text,
                            peer.text,
                            files_a=rec_files,
                            files_b=peer_files,
                            symbols_a=rec_syms,
                            symbols_b=peer_syms,
                        ):
                            superseded_ids.append(peer.id)

                    # Cascade supersession to any derived copies (e.g. promoted repo records)
                    # inside allowed_scopes, matching correct().
                    all_to_supersede: list[str] = []
                    visited_sup = set(superseded_ids)
                    queue_sup = list(superseded_ids)
                    while queue_sup:
                        sid = queue_sup.pop(0)
                        all_to_supersede.append(sid)
                        derivs = self._conn.execute(
                            f"SELECT r.id FROM relations rel JOIN records r ON r.id = rel.source_id "
                            f"WHERE rel.target_id = ? AND rel.relation = 'derived_from' "
                            f"AND r.status NOT IN ('deleted', 'retracted', 'superseded') AND {clause}",
                            [sid, *scope_params],
                        ).fetchall()
                        for drow in derivs:
                            did = str(drow["id"])
                            if did not in visited_sup:
                                visited_sup.add(did)
                                queue_sup.append(did)

                    for sid in all_to_supersede:
                        self._conn.execute(
                            "UPDATE records SET status = 'superseded', superseded_by = ?, "
                            "updated_at = ? WHERE id = ?",
                            (rec.id, now, sid),
                        )
                    self._pending_fts_deletes = all_to_supersede
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            for sid in getattr(self, "_pending_fts_deletes", ()):
                self._fts_delete(sid)
            self._pending_fts_deletes = []
            self._fts_upsert(rec.id, rec.text, rec.tags, rec.evidence)
            return rec

    def promote_to_repo(
        self,
        record_id: str,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        repo_id: str,
        expected_revision: int | None = None,
        promoted_by: str = "",
    ) -> dict[str, Any]:
        """Atomically promote a current, accepted agent memory into shared repo scope.

        Rejects superseded, proposed, deleted, or revision-mismatched sources inside
        one transaction so stale or unapproved advice can never become active in repo scope.
        """
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("Choose a memory to share with this repository")
        exact_id = record_id.strip()
        clause, scope_params = self._scope_clause(allowed_scopes)
        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    f"SELECT * FROM records WHERE id = ? AND status != 'deleted' AND {clause}",
                    [exact_id, *scope_params],
                ).fetchone()
                if row is None:
                    raise ValueError("Memory not found for this Superagent")
                rec = self._hydrate_record(row)
                if rec.status == "superseded" or rec.superseded_by:
                    raise ValueError("Superseded memory cannot be promoted")
                if rec.status != "accepted":
                    raise ValueError(
                        f"Only accepted memories can be promoted (current status: {rec.status})"
                    )
                if expected_revision is not None and rec.revision != int(expected_revision):
                    raise RevisionConflictError(
                        f"Memory revision mismatch: expected {expected_revision}, current is {rec.revision}"
                    )
                if rec.scope == "repo":
                    self._conn.execute("COMMIT")
                    return {"record": rec.to_dict(), "already_shared": True}
                if rec.scope != "agent":
                    raise ValueError(
                        f"Only durable agent memories can be promoted to repo scope (current scope: {rec.scope})"
                    )
                exp = (rec.metadata or {}).get("expires_at")
                if isinstance(exp, (int, float)) and exp <= time.time():
                    raise ValueError("Expired memory cannot be promoted to repo scope")

                source_key = f"promote:{rec.id}:r{rec.revision}"
                existing = self._conn.execute(
                    "SELECT * FROM records WHERE scope = 'repo' AND owner_id = ? "
                    "AND source_key = ? AND status != 'deleted' LIMIT 1",
                    (repo_id, source_key),
                ).fetchone()
                if existing is not None:
                    hydrated = self._hydrate_record(existing)
                    self._conn.execute("COMMIT")
                    return {"record": hydrated.to_dict(), "already_shared": False}

                if self._is_suppressed_tx("repo", repo_id, _hash_key("source_key", source_key)) or (
                    self._is_suppressed_tx(
                        "repo",
                        repo_id,
                        _hash_key("text", _normalize_text_for_hash(rec.text)),
                    )
                ):
                    self._conn.execute("COMMIT")
                    return {"record": None, "suppressed": True, "already_shared": False}

                now = utc_now_iso()
                new_id = f"mem_{uuid.uuid4().hex[:16]}"
                shared = self._write_record_tx(
                    record_id=new_id,
                    revision=1,
                    kind=rec.kind,
                    text=rec.text,
                    scope="repo",
                    owner_id=repo_id,
                    repo_id=repo_id,
                    status="accepted",
                    verification=rec.verification,
                    source_key=source_key,
                    tags=rec.tags,
                    evidence=rec.evidence,
                    links=(RelationLink(target_id=rec.id, relation="derived_from"),),
                    pinned=rec.pinned,
                    superseded_by="",
                    created_at=now,
                    updated_at=now,
                    metadata={
                        "promoted_from_agent": promoted_by,
                        "promoted_from_memory": rec.id,
                    },
                )
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            self._fts_upsert(shared.id, shared.text, shared.tags, shared.evidence)
            return {"record": shared.to_dict(), "already_shared": False}

    def forget(
        self,
        record_id: str,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        expected_revision: int | None = None,
        suppress: bool = True,
    ) -> ForgetReceipt:
        """Permanently delete a permitted memory record and its derived/superseded chain.

        Requires a literal exact immutable ID (never SQL LIKE wildcard matching).
        Never stores forgotten text in logs or suppression tombstones.
        """
        if not isinstance(record_id, str) or not record_id.strip():
            return ForgetReceipt(forgotten=False, reason="invalid_id", status="rejected")
        exact_id = record_id.strip()
        if any(ch in exact_id for ch in ("%", "*", "?", "\x00")):
            return ForgetReceipt(forgotten=False, reason="invalid_id", status="rejected")
        clause, scope_params = self._scope_clause(allowed_scopes)

        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                target = self._conn.execute(
                    f"SELECT id, revision, scope, owner_id, source_key, text FROM records "
                    f"WHERE status != 'deleted' AND {clause} AND id = ?",
                    [*scope_params, exact_id],
                ).fetchone()
                if target is None:
                    self._conn.execute("ROLLBACK")
                    return ForgetReceipt(forgotten=False, reason="not_found", status="not_found")

                if expected_revision is not None and int(target["revision"]) != int(
                    expected_revision
                ):
                    self._conn.execute("ROLLBACK")
                    raise RevisionConflictError(
                        f"Memory revision mismatch: expected {expected_revision}, current is {target['revision']}"
                    )

                # Resolve permitted derived_from descendants AND supersedes lineage
                # (so forgetting a correction also deletes superseded priors and their
                # promoted shared derivatives within allowed_scopes). Track any linked
                # copies outside allowed_scopes in remaining_copies.
                to_delete: list[sqlite3.Row] = [target]
                visited = {target["id"]}
                remaining_copies: list[str] = []
                queue = [target["id"]]
                permitted_set = {(str(s), str(o)) for s, o in allowed_scopes}
                while queue:
                    cur_id = queue.pop(0)
                    # Outgoing supersedes edges (cur_id -> older revision / invalidated derivative)
                    priors = self._conn.execute(
                        "SELECT r.id, r.revision, r.scope, r.owner_id, r.source_key, r.text "
                        "FROM relations rel JOIN records r ON r.id = rel.target_id "
                        "WHERE rel.source_id = ? AND rel.relation = 'supersedes' "
                        "AND r.status != 'deleted'",
                        (cur_id,),
                    ).fetchall()
                    # Incoming derived_from edges (derivative -> cur_id)
                    children = self._conn.execute(
                        "SELECT r.id, r.revision, r.scope, r.owner_id, r.source_key, r.text "
                        "FROM relations rel JOIN records r ON r.id = rel.source_id "
                        "WHERE rel.target_id = ? AND rel.relation = 'derived_from' "
                        "AND r.status != 'deleted'",
                        (cur_id,),
                    ).fetchall()
                    for linked in [*priors, *children]:
                        lid = str(linked["id"])
                        if lid in visited:
                            continue
                        visited.add(lid)
                        if (
                            str(linked["scope"]),
                            str(linked["owner_id"]),
                        ) in permitted_set:
                            to_delete.append(linked)
                            queue.append(lid)
                        else:
                            remaining_copies.append(lid)

                now = utc_now_iso()
                removed_ids = [r["id"] for r in to_delete]
                if suppress:
                    for row in to_delete:
                        self._conn.execute(
                            "INSERT OR IGNORE INTO suppressions(hash_key, scope, owner_id, created_at) "
                            "VALUES(?, ?, ?, ?)",
                            (
                                _hash_key("record_id", row["id"]),
                                row["scope"],
                                row["owner_id"],
                                now,
                            ),
                        )
                        norm_text = _normalize_text_for_hash(row["text"])
                        if norm_text:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO suppressions(hash_key, scope, owner_id, created_at) "
                                "VALUES(?, ?, ?, ?)",
                                (
                                    _hash_key("text", norm_text),
                                    row["scope"],
                                    row["owner_id"],
                                    now,
                                ),
                            )
                        if row["source_key"]:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO suppressions(hash_key, scope, owner_id, created_at) "
                                "VALUES(?, ?, ?, ?)",
                                (
                                    _hash_key("source_key", row["source_key"]),
                                    row["scope"],
                                    row["owner_id"],
                                    now,
                                ),
                            )

                placeholders = ",".join("?" for _ in removed_ids)
                self._conn.execute(
                    f"DELETE FROM relations WHERE target_id IN ({placeholders}) OR source_id IN ({placeholders})",
                    [*removed_ids, *removed_ids],
                )
                self._conn.execute(f"DELETE FROM records WHERE id IN ({placeholders})", removed_ids)
                gen = self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

            self._fts_delete(removed_ids)
            return ForgetReceipt(
                forgotten=True,
                record_id=target["id"],
                removed_ids=tuple(removed_ids),
                remaining_copies=tuple(remaining_copies),
                generation=gen,
                status="removed_locally",
            )

    def clear_owner(
        self,
        *,
        scope: str,
        owner_id: str,
        suppress: bool = False,
    ) -> int:
        """Delete all records owned by one ``(scope, owner_id)`` partition only."""
        if scope not in SCOPES or not str(owner_id or "").strip():
            raise ValueError("Valid scope and owner_id are required")
        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                rows = self._conn.execute(
                    "SELECT id, source_key FROM records WHERE scope = ? AND owner_id = ?",
                    (scope, owner_id),
                ).fetchall()
                ids = [r["id"] for r in rows]
                if not ids:
                    self._conn.execute("COMMIT")
                    return 0
                now = utc_now_iso()
                if suppress:
                    for row in rows:
                        if row["source_key"]:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO suppressions(hash_key, scope, owner_id, created_at) "
                                "VALUES(?, ?, ?, ?)",
                                (
                                    _hash_key("source_key", row["source_key"]),
                                    scope,
                                    owner_id,
                                    now,
                                ),
                            )
                placeholders = ",".join("?" for _ in ids)
                self._conn.execute(
                    f"DELETE FROM relations WHERE target_id IN ({placeholders})", ids
                )
                self._conn.execute(f"DELETE FROM records WHERE id IN ({placeholders})", ids)
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

            self._fts_delete(ids)
            return len(ids)

    def recall(
        self,
        query: str,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        repo_snapshot: RepoSnapshot | None = None,
        symbols: Sequence[str] = (),
        paths: Sequence[str] = (),
        limit: int = 3,
        max_tokens: int = 600,
        include_stale: bool = False,
        include_history: bool = False,
        include_proposed: bool = False,
        include_uncertain: bool = False,
        snapshot_resolver: Any = None,
        semantic_ids: Sequence[str] = (),
        semantic_generation: int | None = None,
        active_task_id: str | None = None,
        now_ts: float | None = None,
    ) -> RecallResult:
        """Scoped hybrid recall (exact symbol/path + token overlap + ephemeral FTS5 RRF).

        Strictly restricts candidate collection to ``allowed_scopes`` BEFORE any
        ranking or counting. Imported ``proposed`` records wait for explicit
        acceptance unless ``include_proposed=True``. Enforces both item and
        token ceilings strictly (including the first hit).
        """
        clause, scope_params = self._scope_clause(allowed_scopes)
        if include_history:
            status_filter = "status NOT IN ('deleted', 'retracted')"
        elif include_proposed:
            status_filter = "status IN ('accepted', 'proposed')"
        else:
            status_filter = "status = 'accepted'"
        capped_limit = max(0, min(int(limit), 25))
        token_budget = max(0, int(max_tokens))

        with self._lock:
            self._ensure_open()
            # Another process may have committed a correction or Forget.
            version = self._conn.execute("PRAGMA data_version").fetchone()[0]
            if version != self._data_version:
                self._init_ephemeral_fts()
                self._data_version = version
            gen = self.generation()
            if capped_limit == 0 or token_budget == 0:
                return RecallResult(items=(), stale=(), generation=gen, estimated_tokens=0)

            r_clause = clause.replace("scope = ?", "r.scope = ?").replace(
                "owner_id = ?", "r.owner_id = ?"
            )
            r_status = f"r.{status_filter}"
            pinned_rows = self._conn.execute(
                f"SELECT id FROM records WHERE {status_filter} AND pinned = 1 AND {clause}",
                scope_params,
            ).fetchall()
            pinned_ids = {r["id"] for r in pinned_rows}

            q_tokens = extract_search_tokens(query, symbols=symbols, paths=paths)
            exact_query_anchors = {
                tok for tok, kind in q_tokens if kind in ("symbol", "path", "ident")
            }
            lexical_query_terms = {
                tok for tok, kind in q_tokens if kind in ("term", "alias", "path_lower", "tag")
            }

            # An external index supplies hints only. Re-authorize every ID here.
            semantic = []
            if semantic_ids and semantic_generation == gen:
                ids = list(dict.fromkeys(semantic_ids[:100]))
                marks = ",".join("?" for _ in ids)
                allowed = {
                    r["id"]
                    for r in self._conn.execute(
                        f"SELECT id FROM records WHERE id IN ({marks}) AND status='accepted' AND {clause}",
                        [*ids, *scope_params],
                    )
                }
                semantic = [rid for rid in ids if rid in allowed]

            if (
                not exact_query_anchors
                and not lexical_query_terms
                and not pinned_ids
                and not semantic
            ):
                return RecallResult(items=(), stale=(), generation=gen, estimated_tokens=0)

            # Stable deterministic tie-break key per candidate record_id, completely
            # independent of randomly generated UUID record_ids.
            tie_keys: dict[str, tuple[str, str]] = {}

            def _register_tie_key(rid: str, source_key: str | None, text: str | None) -> None:
                if rid not in tie_keys:
                    tie_keys[rid] = (
                        str(source_key or ""),
                        hashlib.sha256(str(text or "").encode("utf-8")).hexdigest(),
                    )

            def _ensure_tie_keys(rids: Iterable[str]) -> None:
                missing = [r for r in dict.fromkeys(rids) if r not in tie_keys]
                if not missing:
                    return
                ph = ",".join("?" for _ in missing)
                for row in self._conn.execute(
                    f"SELECT id, source_key, text FROM records WHERE id IN ({ph})",
                    missing,
                ).fetchall():
                    _register_tie_key(row["id"], row["source_key"], row["text"])

            # Signal 1: Exact symbol / identifier / path matches (scoped directly in SQL).
            exact_hits: dict[str, int] = {}
            if exact_query_anchors:
                placeholders = ",".join("?" for _ in exact_query_anchors)
                rows = self._conn.execute(
                    f"SELECT rt.record_id, COUNT(DISTINCT rt.token) AS cnt, "
                    f"r.source_key AS source_key, r.text AS text "
                    f"FROM record_tokens rt JOIN records r ON r.id = rt.record_id "
                    f"WHERE rt.token IN ({placeholders}) AND rt.kind IN ('symbol', 'path', 'ident') "
                    f"AND {r_status} AND {r_clause} "
                    f"GROUP BY rt.record_id",
                    [*list(exact_query_anchors), *scope_params],
                ).fetchall()
                for row in rows:
                    rid = row["record_id"]
                    exact_hits[rid] = int(row["cnt"])
                    _register_tie_key(rid, row["source_key"], row["text"])

            # Signal 2: Normalized lexical token overlap (scoped directly in SQL).
            single_ident_query = (
                bool((query or "").strip())
                and len((query or "").strip().split()) == 1
                and not symbols
                and not paths
                and len(exact_query_anchors) == 1
                and len(lexical_query_terms) >= 2
            )
            min_token_matches = len(lexical_query_terms) if single_ident_query else 1
            token_hits: dict[str, int] = {}
            if lexical_query_terms:
                placeholders = ",".join("?" for _ in lexical_query_terms)
                rows = self._conn.execute(
                    f"SELECT rt.record_id, COUNT(DISTINCT rt.token) AS cnt, "
                    f"r.source_key AS source_key, r.text AS text "
                    f"FROM record_tokens rt JOIN records r ON r.id = rt.record_id "
                    f"WHERE rt.token IN ({placeholders}) "
                    f"AND {r_status} AND {r_clause} "
                    f"GROUP BY rt.record_id",
                    [*list(lexical_query_terms), *scope_params],
                ).fetchall()
                for row in rows:
                    if int(row["cnt"]) >= min_token_matches:
                        rid = row["record_id"]
                        token_hits[rid] = int(row["cnt"])
                        _register_tie_key(rid, row["source_key"], row["text"])

            # Signal 3: Ephemeral in-memory FTS5 BM25 ranking (filtered to permitted IDs).
            fts_ranked: list[str] = []
            fts_query = _fts_query_terms(" ".join([query or "", *symbols, *paths]))
            if self._fts_conn is not None and fts_query:
                try:
                    rows = self._fts_conn.execute(
                        "SELECT record_id, bm25(fts_records) AS rank "
                        f"FROM fts_records WHERE fts_records MATCH ? AND {clause} AND {status_filter} "
                        "ORDER BY rank ASC LIMIT 250",
                        (fts_query, *scope_params),
                    ).fetchall()
                    cand_ranks = [(r[0], float(r[1])) for r in rows]
                    cand_ids = [r[0] for r in cand_ranks]
                    if cand_ids:
                        ph = ",".join("?" for _ in cand_ids)
                        allowed_fts: set[str] = set()
                        for r in self._conn.execute(
                            f"SELECT id, source_key, text FROM records WHERE id IN ({ph}) AND {status_filter} AND {clause}",
                            [*cand_ids, *scope_params],
                        ).fetchall():
                            allowed_fts.add(r["id"])
                            _register_tie_key(r["id"], r["source_key"], r["text"])
                        filtered_fts = [
                            (cid, rank) for cid, rank in cand_ranks if cid in allowed_fts
                        ]
                        filtered_fts.sort(
                            key=lambda pair: (round(pair[1], 12), tie_keys.get(pair[0], ("", "")))
                        )
                        fts_ranked = [cid for cid, _ in filtered_fts]
                except sqlite3.OperationalError:
                    fts_ranked = []

            if semantic:
                _ensure_tie_keys(semantic)
            if pinned_ids:
                _ensure_tie_keys(pinned_ids)

            # Reciprocal Rank Fusion (k = 60).
            scores: dict[str, float] = {}
            reasons: dict[str, list[str]] = {}
            k = 60.0

            def add_rank_list(ranked_ids: Sequence[str], weight: float, label: str) -> None:
                for pos, rid in enumerate(ranked_ids, start=1):
                    scores[rid] = scores.get(rid, 0.0) + (weight / (k + pos))
                    reasons.setdefault(rid, []).append(label)

            if exact_hits:
                ordered_exact = sorted(
                    exact_hits,
                    key=lambda rid: (-exact_hits[rid], tie_keys.get(rid, ("", ""))),
                )
                add_rank_list(ordered_exact, 2.0, "exact_anchor")

            if token_hits:
                ordered_tokens = sorted(
                    token_hits,
                    key=lambda rid: (-token_hits[rid], tie_keys.get(rid, ("", ""))),
                )
                add_rank_list(ordered_tokens, 1.0, "lexical_token")

            if semantic:
                add_rank_list(semantic, 1.0, "semantic")

            if fts_ranked:
                add_rank_list(fts_ranked, 1.2, "fts5_bm25")

            # Include pinned items only when query is empty (session opening brief)
            # or as a gentle boost when they already matched.
            if not exact_query_anchors and not lexical_query_terms:
                for rid in sorted(pinned_ids, key=lambda r: tie_keys.get(r, ("", ""))):
                    scores[rid] = scores.get(rid, 0.0) + 0.015
                    reasons.setdefault(rid, []).append("pinned")
            else:
                for rid in sorted(pinned_ids, key=lambda r: tie_keys.get(r, ("", ""))):
                    if rid in scores:
                        scores[rid] += 0.005
                        reasons[rid].append("pinned")

            if not scores:
                return RecallResult(items=(), stale=(), generation=gen, estimated_tokens=0)

            _ensure_tie_keys(scores.keys())
            ranked_ids = sorted(
                scores,
                key=lambda rid: (-round(scores[rid], 12), tie_keys.get(rid, ("", ""))),
            )
            hydrated: list[tuple[str, SpecMemoryRecord]] = []
            needed_paths: list[str] = []
            seen_paths: set[str] = set()
            effective_now = time.time() if now_ts is None else float(now_ts)
            pool_cap = max(capped_limit * 6, 30)
            # Hydrate a bounded candidate pool, filtering expired/foreign task rows BEFORE capping.
            for rid in ranked_ids:
                row = self._conn.execute("SELECT * FROM records WHERE id = ?", (rid,)).fetchone()
                if row is None:
                    continue
                rec = self._hydrate_record(row)
                meta = rec.metadata or {}
                exp = meta.get("expires_at")
                if isinstance(exp, (int, float)) and exp <= effective_now:
                    continue
                if rec.scope == "task" and active_task_id is not None:
                    tkey = meta.get("task_key")
                    if not tkey or tkey != active_task_id:
                        continue
                hydrated.append((rid, rec))
                for ev in rec.evidence:
                    for p in (*ev.file_blobs.keys(), *ev.file_paths):
                        if p not in seen_paths:
                            seen_paths.add(p)
                            needed_paths.append(p)
                if len(hydrated) >= pool_cap:
                    break

            effective_snapshot = repo_snapshot
            if snapshot_resolver is not None and needed_paths:
                resolved_snap = snapshot_resolver(needed_paths)
                if resolved_snap is not None:
                    effective_snapshot = resolved_snap

            active_hits: list[RecallHit] = []
            stale_hits: list[RecallHit] = []
            used_tokens = 0

            for rid, record in hydrated:
                applicability, app_reason = evaluate_applicability(record, effective_snapshot)
                if applicability == "outside_scope":
                    continue
                hit = RecallHit(
                    record=record,
                    score=scores[rid],
                    applicability=applicability,
                    applicability_reason=app_reason,
                    match_reasons=tuple(dict.fromkeys(reasons.get(rid, ()))),
                )
                if applicability == "stale" and not include_stale:
                    if len(stale_hits) < capped_limit:
                        stale_hits.append(hit)
                    continue
                if applicability == "uncertain" and not include_uncertain:
                    continue

                ev_bits = []
                for ev in record.evidence:
                    if ev.check_command:
                        ev_bits.append(ev.check_command)
                    if ev.branch:
                        ev_bits.append(ev.branch)
                    ev_bits.extend(ev.file_paths[:3])
                item_tokens = estimate_tokens(record.text) + estimate_tokens(" ".join(ev_bits)) + 20
                if used_tokens + item_tokens > token_budget:
                    continue
                active_hits.append(hit)
                used_tokens += item_tokens
                if len(active_hits) >= capped_limit:
                    break

            # A concurrent correction or deletion wins over a slow checkout read.
            latest = self.generation()
            if latest != gen:
                return RecallResult(generation=latest)
            return RecallResult(
                items=tuple(active_hits),
                stale=tuple(stale_hits),
                generation=gen,
                estimated_tokens=used_tokens,
            )

    def export_portable(
        self,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        include_history: bool = False,
    ) -> dict[str, Any]:
        """Export authorized records into a versioned portable manifest."""
        clause, args = self._scope_clause(allowed_scopes)
        status = (
            "status NOT IN ('deleted','retracted')"
            if include_history
            else "status IN ('accepted','proposed')"
        )
        with self._lock:
            self._ensure_open()
            self._conn.execute("BEGIN")
            try:
                rows = self._conn.execute(
                    f"SELECT * FROM records WHERE {status} AND {clause} ORDER BY created_at, id",
                    args,
                )
                records = []
                now_ts = time.time()
                for row in rows:
                    rec_dict = self._hydrate_record(row).to_dict()
                    if not include_history:
                        if rec_dict.get("scope") == "task":
                            continue
                        exp = (rec_dict.get("metadata") or {}).get("expires_at")
                        if isinstance(exp, (int, float)) and exp <= now_ts:
                            continue
                    records.append(rec_dict)
            finally:
                self._conn.execute("ROLLBACK")
        return {
            "format_version": PROTOCOL_VERSION,
            "exporter": "specmem-core",
            "exported_at": utc_now_iso(),
            "complete_snapshot": True,
            "record_count": len(records),
            "records": records,
        }

    def import_portable(
        self,
        bundle: dict[str, Any],
        *,
        target_scope: str,
        target_owner: str,
        repo_id: str = "",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Import a portable bundle with ID remapping, scope clamping, and anti-resurrection."""
        if not isinstance(bundle, dict) or bundle.get("format_version") != PROTOCOL_VERSION:
            raise ValueError("Unsupported portable memory format version")
        raw_records = bundle.get("records")
        if not isinstance(raw_records, list):
            raise ValueError("Portable bundle must contain a records list")

        imported: list[str] = []
        skipped_suppressed = 0
        skipped_invalid = 0
        for item in raw_records:
            if not isinstance(item, dict) or item.get("status", "accepted") not in (
                "accepted",
                "proposed",
            ):
                skipped_invalid += 1
                continue
            if (
                not isinstance(item.get("text"), str)
                or not isinstance(item.get("tags", []), list)
                or not all(isinstance(t, str) for t in item.get("tags", []))
            ):
                skipped_invalid += 1
                continue
            text = item["text"].strip()
            if not text:
                skipped_invalid += 1
                continue
            foreign_id = str(item.get("id") or "")
            try:
                foreign_rev = int(item.get("revision") or 1)
            except (TypeError, ValueError, OverflowError):
                skipped_invalid += 1
                continue
            identity = json.dumps(
                [bundle.get("exporter", "import"), foreign_id, foreign_rev, text],
                ensure_ascii=False,
            )
            source_key = "import:" + _hash_key("import", identity)
            kind = str(item.get("kind") or "observation")
            if kind not in RECORD_KINDS:
                kind = "observation"
            with self._lock:
                self._ensure_open()
                if foreign_id and self._is_suppressed_tx(
                    target_scope, target_owner, _hash_key("record_id", foreign_id)
                ):
                    skipped_suppressed += 1
                    continue
                if self._is_suppressed_tx(
                    target_scope,
                    target_owner,
                    _hash_key("text", _normalize_text_for_hash(text)),
                ):
                    skipped_suppressed += 1
                    continue
            if dry_run:
                imported.append(foreign_id or "new")
                continue
            ev_list = [
                EvidenceRef(
                    import_locator=f"{bundle.get('exporter', 'import')}:{foreign_id}",
                    source_provider=str(bundle.get("exporter") or "import"),
                )
            ]
            created = self.remember(
                text,
                scope=target_scope,
                owner_id=target_owner,
                repo_id=repo_id or self.repo_id,
                kind=kind,
                status="proposed",
                verification="unverified",
                source_key=source_key,
                tags=tuple(str(t) for t in (item.get("tags") or ()) if str(t).strip()),
                evidence=ev_list,
                metadata={"imported_from": foreign_id},
            )
            if created is None:
                skipped_suppressed += 1
            else:
                imported.append(created.id)

        return {
            "dry_run": dry_run,
            "imported_count": len(imported),
            "imported_ids": imported,
            "skipped_suppressed": skipped_suppressed,
            "skipped_invalid": skipped_invalid,
        }

    def consolidate(
        self,
        *,
        allowed_scopes: Sequence[tuple[str, str]],
        repo_snapshot: RepoSnapshot | None = None,
        dry_run: bool = False,
        synthesized_text: str = "",
        source_ids: Sequence[str] = (),
        synthesis_provider: str = "deterministic",
    ) -> dict[str, Any]:
        """Deterministically deduplicate/compact active memories or apply a grounded synthesis.

        - Preserves ``derived_from`` lineage so ``forget`` cascades cleanly.
        - Never resurrects suppressed/forgotten records.
        - Never promotes unverified observations to verified/observed without evidence.
        """
        clause, scope_params = self._scope_clause(allowed_scopes)
        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(
                f"SELECT * FROM records WHERE {clause} AND status = 'accepted' "
                "ORDER BY updated_at DESC, created_at DESC",
                scope_params,
            ).fetchall()
            records = [self._hydrate_record(r) for r in rows]

            # Path 1: Explicit grounded synthesis over specific active accepted source records
            # (e.g. produced by Apple Foundation Models during idle time).
            clean_synth = str(synthesized_text or "").strip()
            clean_sources = [str(s).strip() for s in source_ids if str(s).strip()]
            if clean_synth and clean_sources:
                by_id = {r.id: r for r in records}
                sources = [by_id[sid] for sid in clean_sources if sid in by_id]
                if len(sources) != len(clean_sources) or len(sources) < 2:
                    raise ValueError(
                        "Synthesis requires at least two active accepted source memories in scope"
                    )
                primary = sources[0]
                if not all(
                    (s.scope, s.owner_id) == (primary.scope, primary.owner_id) for s in sources
                ):
                    raise ValueError(
                        "All synthesis source memories must belong to the same owner scope"
                    )
                if self._is_suppressed_tx(
                    primary.scope,
                    primary.owner_id,
                    _hash_key("text", _normalize_text_for_hash(clean_synth)),
                ):
                    return {
                        "dry_run": dry_run,
                        "merged_count": 0,
                        "superseded_ids": [],
                        "created_id": "",
                        "skipped_suppressed": True,
                        "active_count": len(records),
                        "generation": self.generation(),
                    }

                # Never elevate verification above the weakest source's evidence tier.
                ver_rank = {
                    "unverified": 0,
                    "inferred": 1,
                    "observed": 2,
                    "user_confirmed": 3,
                }
                lowest = min(sources, key=lambda s: ver_rank.get(s.verification, 0)).verification
                synth_ver = "observed" if lowest in {"observed", "user_confirmed"} else "inferred"

                merged_tags: list[str] = []
                merged_evidence: list[EvidenceRef] = []
                for s in sources:
                    for t in s.tags:
                        if t not in merged_tags:
                            merged_tags.append(t)
                    merged_evidence.extend(s.evidence)
                links = tuple(
                    RelationLink(target_id=s.id, relation="derived_from") for s in sources
                )
                if dry_run:
                    return {
                        "dry_run": True,
                        "merged_count": len(sources),
                        "superseded_ids": [s.id for s in sources],
                        "created_id": "dry_run",
                        "active_count": len(records) - len(sources) + 1,
                        "generation": self.generation(),
                    }

                now = utc_now_iso()
                new_id = f"mem_{uuid.uuid4().hex[:16]}"
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    new_rec = self._write_record_tx(
                        record_id=new_id,
                        revision=1,
                        kind=primary.kind,
                        text=clean_synth,
                        scope=primary.scope,
                        owner_id=primary.owner_id,
                        repo_id=primary.repo_id,
                        status="accepted",
                        verification=synth_ver,
                        source_key="",
                        tags=tuple(merged_tags[:16]),
                        evidence=tuple(merged_evidence[:8]),
                        links=links,
                        pinned=any(s.pinned for s in sources),
                        superseded_by="",
                        created_at=now,
                        updated_at=now,
                        metadata={
                            "consolidated_by": synthesis_provider,
                            "source_count": len(sources),
                        },
                    )
                    for s in sources:
                        self._conn.execute(
                            "UPDATE records SET status = 'superseded', superseded_by = ?, "
                            "updated_at = ? WHERE id = ?",
                            (new_id, now, s.id),
                        )
                    self._bump_generation_tx()
                    self._conn.execute("COMMIT")
                except Exception:
                    self._conn.execute("ROLLBACK")
                    raise
                for s in sources:
                    self._fts_delete(s.id)
                self._fts_upsert(new_rec.id, new_rec.text, new_rec.tags, new_rec.evidence)
                return {
                    "dry_run": False,
                    "merged_count": len(sources),
                    "superseded_ids": [s.id for s in sources],
                    "created_id": new_id,
                    "active_count": len(records) - len(sources) + 1,
                    "generation": self.generation(),
                }

            # Path 2: Deterministic deduplication of identical text fingerprints or
            # repeated identical (check_command, exit_code) records in the same scope/kind.
            groups: dict[tuple[str, str, str, str], list[SpecMemoryRecord]] = {}
            for rec in records:
                text_fp = _normalize_text_for_hash(rec.text)
                check_key = ""
                if rec.kind in {"check_result", "failure_signature"}:
                    for ev in rec.evidence:
                        if ev.check_command and ev.exit_code is not None:
                            check_key = f"check:{ev.check_command.strip()}:{ev.exit_code}"
                            break
                group_key = (
                    rec.scope,
                    rec.owner_id,
                    rec.kind,
                    check_key or f"text:{text_fp}",
                )
                groups.setdefault(group_key, []).append(rec)

            superseded_pairs: list[tuple[SpecMemoryRecord, SpecMemoryRecord]] = []
            for group in groups.values():
                if len(group) < 2:
                    continue
                canonical = group[0]  # newest by updated_at DESC
                for dup in group[1:]:
                    if dup.pinned and not canonical.pinned:
                        continue
                    superseded_pairs.append((dup, canonical))

            # Identify candidate synthesis clusters (3+ related active records in same kind)
            # for optional on-device Apple Foundation Models consolidation.
            kind_buckets: dict[tuple[str, str, str], list[SpecMemoryRecord]] = {}
            superseded_set = {dup.id for dup, _ in superseded_pairs}
            for rec in records:
                if rec.id in superseded_set:
                    continue
                if repo_snapshot is not None:
                    app_status, _ = evaluate_applicability(rec, repo_snapshot)
                    if app_status == "stale":
                        continue
                kind_buckets.setdefault((rec.scope, rec.owner_id, rec.kind), []).append(rec)

            candidates = [
                {
                    "scope": scope,
                    "owner_id": owner_id,
                    "kind": kind,
                    "source_ids": [r.id for r in bucket[:5]],
                    "texts": [r.text for r in bucket[:5]],
                }
                for (scope, owner_id, kind), bucket in kind_buckets.items()
                if len(bucket) >= 3
            ]

            if dry_run or not superseded_pairs:
                return {
                    "dry_run": dry_run,
                    "merged_count": len(superseded_pairs),
                    "superseded_ids": [dup.id for dup, _ in superseded_pairs],
                    "created_id": "",
                    "candidates": candidates,
                    "active_count": len(records) - len(superseded_pairs),
                    "generation": self.generation(),
                }

            now = utc_now_iso()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for dup, canonical in superseded_pairs:
                    self._conn.execute(
                        "UPDATE records SET status = 'superseded', superseded_by = ?, "
                        "updated_at = ? WHERE id = ?",
                        (canonical.id, now, dup.id),
                    )
                    # Record derived_from edge so forgetting canonical cascades cleanly.
                    self._conn.execute(
                        "INSERT OR IGNORE INTO relations(source_id, target_id, relation) VALUES(?, ?, ?)",
                        (canonical.id, dup.id, "derived_from"),
                    )
                self._bump_generation_tx()
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

            for dup, _ in superseded_pairs:
                self._fts_delete(dup.id)

            return {
                "dry_run": False,
                "merged_count": len(superseded_pairs),
                "superseded_ids": [dup.id for dup, _ in superseded_pairs],
                "created_id": "",
                "candidates": candidates,
                "active_count": len(records) - len(superseded_pairs),
                "generation": self.generation(),
            }
