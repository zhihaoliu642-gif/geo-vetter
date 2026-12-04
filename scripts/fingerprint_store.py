"""Cross-session SQLite MinHash + LSH syndication memory for GEO-Vetter.

Pure Python 3.10+ stdlib (`sqlite3`, `struct`, `hashlib`). Persists only compact
128-permutation BLAKE2b MinHash signatures (1024 bytes per page), normalized domains,
timestamps, and pruned domain-overlap edges — never full URLs, query strings,
local file paths, raw HTML, or page prose.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
import struct
import time
from typing import Any

MINHASH_NUM_PERMS = 128
LSH_BANDS = 32
LSH_ROWS = 2
LSH_SIG_PERMS = LSH_BANDS * LSH_ROWS  # 64 permutations partitioned into 32x2 bands
SYNDICATION_MINHASH_THRESHOLD = 0.25
DEFAULT_MAX_PAGES = 50_000

_SIG_STRUCT = struct.Struct(f"<{MINHASH_NUM_PERMS}Q")
_BAND_STRUCT = struct.Struct(f"<H{LSH_ROWS}Q")


def _normalize_domain(domain: str | None) -> str:
    return (domain or "").strip().lower().removeprefix("www.")


def pack_signature(signature: tuple[int, ...]) -> bytes:
    """Serialize a 128-permutation unsigned 64-bit MinHash tuple to 1024 bytes."""
    if len(signature) != MINHASH_NUM_PERMS:
        raise ValueError(f"Expected {MINHASH_NUM_PERMS} permutations, got {len(signature)}.")
    return _SIG_STRUCT.pack(*signature)


def unpack_signature(blob: bytes) -> tuple[int, ...]:
    """Deserialize 1024-byte BLOB back into a 128-permutation MinHash tuple."""
    if len(blob) != _SIG_STRUCT.size:
        raise ValueError(f"Expected {_SIG_STRUCT.size}-byte signature BLOB, got {len(blob)}.")
    return _SIG_STRUCT.unpack(blob)


def minhash_similarity(sig_a: tuple[int, ...], sig_b: tuple[int, ...]) -> float:
    """Estimated Jaccard similarity across two equal-length MinHash signatures."""
    if not sig_a or not sig_b or len(sig_a) != len(sig_b):
        return 0.0
    matches = sum(1 for x, y in zip(sig_a, sig_b) if x == y)
    return matches / len(sig_a)


def compute_band_keys(signature: tuple[int, ...]) -> list[str]:
    """Compute 32 LSH bucket keys (2 rows per band) over the first 64 permutations."""
    if len(signature) < LSH_SIG_PERMS:
        raise ValueError(f"Need at least {LSH_SIG_PERMS} permutations for {LSH_BANDS}x{LSH_ROWS} LSH.")
    keys: list[str] = []
    for band_idx in range(LSH_BANDS):
        start = band_idx * LSH_ROWS
        packed = _BAND_STRUCT.pack(band_idx, *signature[start : start + LSH_ROWS])
        digest = hashlib.blake2b(packed, digest_size=8, person=b"gv_lsh01").hexdigest()
        keys.append(digest)
    return keys


class FingerprintStore:
    """Bounded LRU SQLite store of 128-perm MinHash signatures, 32x2 LSH buckets, and domain edges."""

    def __init__(self, db_path: Path | str, *, max_pages: int = DEFAULT_MAX_PAGES) -> None:
        self.db_path = Path(db_path)
        self.max_pages = max(1, int(max_pages))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        self._init_schema()

    def _init_schema(self) -> None:
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS fingerprints (
                page_hash TEXT PRIMARY KEY,
                signature BLOB NOT NULL,
                domain TEXT NOT NULL,
                first_seen REAL NOT NULL,
                last_seen REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_fingerprints_last_seen
                ON fingerprints(last_seen ASC, page_hash ASC);
            CREATE INDEX IF NOT EXISTS idx_fingerprints_domain
                ON fingerprints(domain);

            CREATE TABLE IF NOT EXISTS lsh_buckets (
                bucket_key TEXT NOT NULL,
                page_hash TEXT NOT NULL,
                PRIMARY KEY (bucket_key, page_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_lsh_buckets_page_hash
                ON lsh_buckets(page_hash);

            CREATE TABLE IF NOT EXISTS syndication_edges (
                domain_a TEXT NOT NULL,
                domain_b TEXT NOT NULL,
                max_similarity REAL NOT NULL,
                evidence_kind TEXT NOT NULL,
                first_seen REAL NOT NULL,
                last_seen REAL NOT NULL,
                PRIMARY KEY (domain_a, domain_b)
            );
            """
        )
        # Drop legacy plain-URL column if upgrading from an earlier dev cache.
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(fingerprints)").fetchall()}
        if "url" in cols:
            try:
                self._conn.execute("ALTER TABLE fingerprints DROP COLUMN url")
            except sqlite3.DatabaseError:
                pass
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> FingerprintStore:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def query_similar(
        self,
        *,
        page_hash: str,
        signature: tuple[int, ...],
        domain: str,
        threshold: float = SYNDICATION_MINHASH_THRESHOLD,
    ) -> list[dict[str, Any]]:
        """Retrieve candidate matches via 32x2 LSH buckets and verify via full 128-perm MinHash."""
        norm_domain = _normalize_domain(domain)
        if not norm_domain or not signature:
            return []

        band_keys = compute_band_keys(signature)
        placeholders = ",".join("?" for _ in band_keys)
        rows = self._conn.execute(
            f"""
            SELECT DISTINCT f.page_hash, f.signature, f.domain, f.first_seen
            FROM lsh_buckets AS b
            JOIN fingerprints AS f ON f.page_hash = b.page_hash
            WHERE b.bucket_key IN ({placeholders})
              AND f.page_hash != ?
              AND f.domain != ''
              AND f.domain != ?
            """,
            (*band_keys, page_hash, norm_domain),
        ).fetchall()

        matches: list[dict[str, Any]] = []
        matched_hashes: list[str] = []
        for cand_hash, blob, cand_domain, first_seen in rows:
            sim = minhash_similarity(signature, unpack_signature(blob))
            if sim >= threshold:
                matched_hashes.append(cand_hash)
                matches.append({
                    "page_hash": cand_hash,
                    "domain": cand_domain,
                    "minhash_similarity": round(sim, 4),
                    "first_seen": first_seen,
                })

        if matched_hashes:
            now = time.time()
            upd_placeholders = ",".join("?" for _ in matched_hashes)
            try:
                self._conn.execute(
                    f"UPDATE fingerprints SET last_seen = ? WHERE page_hash IN ({upd_placeholders})",
                    (now, *matched_hashes),
                )
                self._conn.commit()
            except sqlite3.DatabaseError:
                # Read-only caches (e.g. PRAGMA query_only=ON) still serve historical lookups cleanly.
                pass

        matches.sort(key=lambda item: (-item["minhash_similarity"], item["domain"], item["page_hash"]))
        return matches

    def query_known_network(self, domain: str) -> list[dict[str, Any]]:
        """Return historical syndication partners for `domain` from `syndication_edges`."""
        norm_domain = _normalize_domain(domain)
        if not norm_domain:
            return []

        rows = self._conn.execute(
            """
            SELECT domain_a, domain_b, max_similarity, evidence_kind, last_seen
            FROM syndication_edges
            WHERE domain_a = ? OR domain_b = ?
            ORDER BY max_similarity DESC
            """,
            (norm_domain, norm_domain),
        ).fetchall()

        partners: list[dict[str, Any]] = []
        for dom_a, dom_b, max_sim, kind, last_seen in rows:
            partner = dom_b if dom_a == norm_domain else dom_a
            if partner and partner != norm_domain:
                partners.append({
                    "domain": partner,
                    "max_similarity": round(float(max_sim), 4),
                    "evidence_kind": kind,
                    "last_seen": last_seen,
                })
        return partners

    def record_page(
        self,
        *,
        page_hash: str,
        signature: tuple[int, ...],
        domain: str,
        timestamp: float | None = None,
    ) -> None:
        """Upsert a page's 128-perm MinHash signature and 32x2 LSH buckets with bounded LRU eviction."""
        norm_domain = _normalize_domain(domain)
        if not norm_domain:
            return
        blob = pack_signature(signature)
        band_keys = compute_band_keys(signature)
        now = time.time() if timestamp is None else float(timestamp)

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO fingerprints (page_hash, signature, domain, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(page_hash) DO UPDATE SET
                    signature = excluded.signature,
                    domain = excluded.domain,
                    last_seen = excluded.last_seen
                """,
                (page_hash, blob, norm_domain, now, now),
            )
            self._conn.execute("DELETE FROM lsh_buckets WHERE page_hash = ?", (page_hash,))
            self._conn.executemany(
                "INSERT OR IGNORE INTO lsh_buckets (bucket_key, page_hash) VALUES (?, ?)",
                [(key, page_hash) for key in band_keys],
            )
            self._evict_overflow_locked()

    def _evict_overflow_locked(self) -> None:
        row = self._conn.execute("SELECT COUNT(*) FROM fingerprints").fetchone()
        total = int(row[0]) if row else 0
        excess = total - self.max_pages
        if excess <= 0:
            return
        victims = [
            r[0]
            for r in self._conn.execute(
                "SELECT page_hash FROM fingerprints ORDER BY last_seen ASC, page_hash ASC LIMIT ?",
                (excess,),
            ).fetchall()
        ]
        if not victims:
            return
        placeholders = ",".join("?" for _ in victims)
        self._conn.execute(f"DELETE FROM lsh_buckets WHERE page_hash IN ({placeholders})", victims)
        self._conn.execute(f"DELETE FROM fingerprints WHERE page_hash IN ({placeholders})", victims)
        self._conn.execute(
            """
            DELETE FROM syndication_edges
            WHERE domain_a NOT IN (SELECT DISTINCT domain FROM fingerprints)
               OR domain_b NOT IN (SELECT DISTINCT domain FROM fingerprints)
            """
        )

    def record_syndication_edge(
        self,
        domain_a: str,
        domain_b: str,
        *,
        similarity: float,
        evidence_kind: str,
        timestamp: float | None = None,
    ) -> None:
        """Persist a domain-level syndication link between two distinct known domains."""
        a = _normalize_domain(domain_a)
        b = _normalize_domain(domain_b)
        if not a or not b or a == b:
            return
        left, right = (a, b) if a < b else (b, a)
        now = time.time() if timestamp is None else float(timestamp)

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO syndication_edges (domain_a, domain_b, max_similarity, evidence_kind, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(domain_a, domain_b) DO UPDATE SET
                    max_similarity = MAX(syndication_edges.max_similarity, excluded.max_similarity),
                    evidence_kind = CASE
                        WHEN excluded.max_similarity >= syndication_edges.max_similarity
                        THEN excluded.evidence_kind
                        ELSE syndication_edges.evidence_kind
                    END,
                    last_seen = excluded.last_seen
                """,
                (left, right, float(similarity), evidence_kind, now, now),
            )

    def stats(self) -> dict[str, int]:
        pages = int(self._conn.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0])
        lsh_entries = int(self._conn.execute("SELECT COUNT(*) FROM lsh_buckets").fetchone()[0])
        edges = int(self._conn.execute("SELECT COUNT(*) FROM syndication_edges").fetchone()[0])
        return {
            "pages": pages,
            "lsh_entries": lsh_entries,
            "syndication_edges": edges,
        }
