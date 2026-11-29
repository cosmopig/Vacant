#!/usr/bin/env python3
"""Independent replication-batch exclusion overlap check.

This checker deliberately reuses the fetcher's own title normalization and list
loader: ``canonical_title`` in ``realrev_slow_fetch.py`` lines 72–74 (which
delegates to ``normalize_wiki_title`` in ``ops/d2/realrev_gen/realrev_lib.py``
lines 117–121) and ``load_title_list`` in ``realrev_slow_fetch.py`` lines
521–525.  A hit is exact string equality after that normalization.

The JSON report is intentionally limited to aggregate counts and the input
file hash.  It never contains article titles, set names, answer values, or
private paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterator

try:
    from .realrev_slow_fetch import canonical_title, load_title_list
except ImportError:  # direct script execution
    from realrev_slow_fetch import canonical_title, load_title_list  # type: ignore


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def passed_set_dirs(materials_root: Path) -> list[Path]:
    root = Path(materials_root)
    if not root.is_dir():
        return []
    out: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or not child.name.startswith("set_"):
            continue
        validity_path = child / "validity.json"
        if not validity_path.is_file():
            continue
        try:
            validity = json.loads(validity_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if validity.get("passed") is True:
            out.append(child)
    return out


def iter_page_titles(set_dir: Path) -> Iterator[str]:
    """Yield canonical cycle-0 page titles in manifest page order.

    The per-set materials manifest stores ``pages`` as filenames and cycle-0
    revision metadata as ``revisions[0][filename]['title']``.  A passed group
    with a malformed shape is a hard error rather than a silent pass.
    """
    manifest_path = Path(set_dir) / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("unreadable passed-set manifest") from exc
    entries = manifest.get("sets")
    if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
        raise ValueError("passed-set manifest must contain exactly one set object")
    entry = entries[0]
    pages = entry.get("pages")
    revisions = entry.get("revisions")
    if not isinstance(pages, list) or not all(isinstance(x, str) for x in pages):
        raise ValueError("passed-set manifest pages must be a string list")
    if not isinstance(revisions, list) or not revisions or not isinstance(revisions[0], dict):
        raise ValueError("passed-set manifest cycle-0 revisions missing")
    cycle0 = revisions[0]
    for filename in pages:
        revision = cycle0.get(filename)
        if not isinstance(revision, dict) or not isinstance(revision.get("title"), str):
            raise ValueError("passed-set manifest page revision title missing")
        title = canonical_title(revision["title"])
        if title:
            yield title


def check_replication_exclusions(*, materials_root: Path, excluded_titles_path: Path) -> dict[str, int | str]:
    excluded_path = Path(excluded_titles_path)
    excluded = load_title_list(excluded_path)
    sets = passed_set_dirs(Path(materials_root))
    comparisons = 0
    hits = 0
    for set_dir in sets:
        for title in iter_page_titles(set_dir):
            comparisons += 1
            hits += int(title in excluded)
    return {
        "sets_checked": len(sets),
        "title_comparisons": comparisons,
        "hits": hits,
        "excluded_titles_file_sha256": sha256_file(excluded_path),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--materials-root", type=Path, required=True)
    ap.add_argument("--excluded-titles", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    try:
        result = check_replication_exclusions(
            materials_root=args.materials_root,
            excluded_titles_path=args.excluded_titles,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"replication exclusion check input error: {exc}", file=sys.stderr)
        return 2
    atomic_write_json(args.out, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 3 if int(result["hits"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
