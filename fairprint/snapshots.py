"""Shared HTTP + raw-snapshot discipline for both venue adapters.

Snapshot discipline (PLAN.md section 2, non-negotiable):
- Every cycle writes one immutable snapshot directory named by its UTC
  stamp; raw payloads are stored verbatim (the exact JSON the venue
  returned), never edited, never patched.
- A manifest.json in each snapshot records, per file: source URL,
  fetch time (UTC), HTTP status, byte count and SHA-256 — so every
  number downstream is traceable to a payload field.
- A failed fetch raises FetchError; callers abort the cycle and leave
  previous snapshots untouched.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "FairPrint/0.1 (market-integrity bureau; keyless read-only)"


class FetchError(Exception):
    """A venue fetch failed.  The cycle that hit it fails with it —
    data is never patched to make a cycle pass."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def snapshot_id(moment: datetime | None = None) -> str:
    """UTC stamp used as a snapshot directory name, e.g. 20261203T142530Z."""
    moment = moment or utcnow()
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open(url: str, timeout: float) -> tuple[bytes, int]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.status
    except (urllib.error.URLError, OSError) as exc:
        raise FetchError(f"GET {url} failed: {exc}") from exc


def http_get_json(url: str, timeout: float = 30.0) -> tuple[object, dict]:
    """GET -> (parsed JSON, fetch meta).  Both venue hosts sometimes
    return gzip bodies without content-encoding negotiation; detect the
    gzip magic bytes and decompress explicitly."""
    raw, status = _open(url, timeout)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise FetchError(f"GET {url}: body is not JSON: {exc}") from exc
    meta = {"url": url, "status": status, "fetched_at": iso(utcnow()),
            "bytes": len(raw)}
    return payload, meta


def http_get_text(url: str, timeout: float = 30.0) -> tuple[str, dict]:
    """GET -> (text body, fetch meta).  Used for Pascal rules_url files."""
    raw, status = _open(url, timeout)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8", errors="replace")
    meta = {"url": url, "status": status, "fetched_at": iso(utcnow()),
            "bytes": len(raw)}
    return text, meta


class SnapshotWriter:
    """Writes one immutable snapshot directory + its manifest."""

    def __init__(self, root: Path, stamp: str, venue: str):
        self.dir = Path(root) / venue / stamp
        self.dir.mkdir(parents=True, exist_ok=False)
        self.stamp = stamp
        self.venue = venue
        self.files: dict[str, dict] = {}
        self._lock = threading.Lock()

    def write_json(self, name: str, payload, meta: dict,
                   compact: bool = False) -> Path:
        path = self.dir / f"{name}.json"
        body = (json.dumps(payload, separators=(",", ":"), sort_keys=True)
                if compact else
                json.dumps(payload, indent=1, sort_keys=True))
        path.write_text(body, encoding="utf-8")
        with self._lock:
            self.files[f"{name}.json"] = {
                **meta,
                "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            }
        return path

    def write_text(self, name: str, text: str, meta: dict) -> Path:
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        with self._lock:
            self.files[name] = {
                **meta,
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        return path

    def finish(self, extra: dict | None = None) -> Path:
        manifest = {"venue": self.venue, "snapshot_id": self.stamp,
                    "created_at": iso(utcnow()), "files": self.files}
        if extra:
            manifest.update(extra)
        path = self.dir / "manifest.json"
        path.write_text(json.dumps(manifest, indent=1, sort_keys=True),
                        encoding="utf-8")
        return path


def latest_snapshot(root: Path, venue: str) -> Path | None:
    """Newest snapshot directory for a venue, or None."""
    base = Path(root) / venue
    if not base.is_dir():
        return None
    dirs = sorted(d for d in base.iterdir() if d.is_dir())
    return dirs[-1] if dirs else None


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
