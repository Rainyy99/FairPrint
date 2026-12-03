"""Rules cache — the birth screen's memory.

A market's resolution terms are fetched ONCE, at first sight, and
cached with a content hash (PLAN.md section 2).  If a venue ever
changes a market's rules_url or the text behind it, the hash moves
and the cache records the change instead of silently re-screening —
a market whose terms changed mid-life is itself a finding.

Layout: <cache_dir>/rules/<symbol>.md + <cache_dir>/index.json
{symbol: {rules_url, sha256, fetched_at}}.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from . import pascal, snapshots
from .scoring_prediction import screen_rules

_INDEX_LOCK = threading.Lock()


def _index_path(cache_dir: Path) -> Path:
    return Path(cache_dir) / "index.json"


def _load_index(cache_dir: Path) -> dict:
    path = _index_path(cache_dir)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _save_index(cache_dir: Path, index: dict) -> None:
    path = _index_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=1, sort_keys=True),
                    encoding="utf-8")


def get_rules(cache_dir, symbol: str, rules_url: str):
    """-> (text, meta) — from cache when the URL is unchanged, else
    fetched and stored.  meta records {cached: bool, changed: bool}:
    ``changed`` means the text behind a previously-seen market moved.
    """
    cache_dir = Path(cache_dir)
    path = cache_dir / "rules" / f"{symbol}.md"
    with _INDEX_LOCK:
        entry = _load_index(cache_dir).get(symbol)
    if entry and entry.get("rules_url") == rules_url and path.is_file():
        return path.read_text(encoding="utf-8"), {**entry, "cached": True,
                                                  "changed": False}
    # the network fetch stays OUTSIDE the lock (the tranche fetches in
    # parallel); only the index read-modify-write is serialised
    text = pascal.fetch_rules(rules_url)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    with _INDEX_LOCK:
        index = _load_index(cache_dir)
        changed = bool(index.get(symbol)
                       and index[symbol].get("sha256") != digest)
        index[symbol] = {"rules_url": rules_url, "sha256": digest,
                         "fetched_at": snapshots.iso(snapshots.utcnow())}
        _save_index(cache_dir, index)
        stored = index[symbol]
    return text, {**stored, "cached": False, "changed": changed}


def screen_for(cache_dir, symbol: str, rules_url: str):
    """-> (screen dict, meta) for one market, via the cache."""
    text, meta = get_rules(cache_dir, symbol, rules_url)
    screen = screen_rules(text)
    screen["rules_sha256"] = meta["sha256"]
    screen["rules_changed_since_birth"] = meta["changed"]
    return screen, meta
