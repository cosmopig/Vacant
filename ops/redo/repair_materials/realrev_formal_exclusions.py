"""Build the private title-exclusion list for the formal realrev fetch.

The canonical ``excluded_titles.json`` output is private because it contains
article titles.  The companion summary deliberately contains only counts and
SHA-256 digests.  Source directories are discovered mechanically beneath the
caller-provided private materials root; no source path or title is embedded in
this module.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

EXCLUSION_SUMMARY_SCHEMA = "vacant.realrev_formal_exclusions.summary/1"
EXCLUDED_TITLES_NAME = "excluded_titles.json"
SUMMARY_NAME = "excluded_titles.summary.json"
SOURCE_PREFIXES = ("realrev", "repairmat")
CACHE_SUFFIXES = ("_cache", "-cache")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_title(title: str) -> str:
    out = str(title).replace("_", " ").strip()
    if not out:
        return out
    return out[0].upper() + out[1:]


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def titles_from_set_entry(set_entry: dict[str, Any]) -> set[str]:
    titles: set[str] = set()
    revisions = set_entry.get("revisions")
    revision_cycles = revisions if isinstance(revisions, list) else [revisions]
    for cycle in revision_cycles:
        if not isinstance(cycle, dict):
            continue
        for revision in cycle.values():
            if isinstance(revision, dict) and isinstance(revision.get("title"), str):
                title = canonical_title(revision["title"])
                if title:
                    titles.add(title)
    claims = set_entry.get("claims")
    if isinstance(claims, list):
        for claim in claims:
            if isinstance(claim, dict) and isinstance(claim.get("entity"), str):
                title = canonical_title(claim["entity"])
                if title:
                    titles.add(title)
    return titles


def titles_from_manifest(path: Path) -> tuple[set[str], int]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"manifest is not valid JSON (key {source_key(path)}): {exc}") from exc
    sets = data.get("sets")
    if not isinstance(sets, list):
        raise ValueError(f"manifest has no set list (key {source_key(path)})")
    titles: set[str] = set()
    for set_entry in sets:
        if isinstance(set_entry, dict):
            titles.update(titles_from_set_entry(set_entry))
    if not titles:
        raise ValueError(f"manifest has no usable title fields (key {source_key(path)})")
    return titles, len(sets)


def source_key(path: Path) -> str:
    """Stable value-free key for a source path."""
    return hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:16]


def is_cache_dir(path: Path) -> bool:
    name = path.name.lower()
    return name == "cache" or any(name.endswith(suffix) for suffix in CACHE_SUFFIXES)


def iter_source_manifest_paths(d2_private: Path, out_dir: Path) -> list[Path]:
    """Find material manifests under realrev/repairmat private roots.

    The output directory itself is always skipped so regenerated exclusions can
    never include the formal batch being prepared.  Cache roots are skipped by
    generic suffix rather than by any deployment-specific path.
    """
    root = Path(d2_private).resolve()
    output = Path(out_dir).resolve()
    found: list[Path] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        if is_cache_dir(child):
            continue
        if not child.name.startswith(SOURCE_PREFIXES):
            continue
        try:
            if child.resolve() == output or output in child.resolve().parents:
                continue
        except OSError:
            continue
        for manifest in sorted(child.rglob("manifest.json")):
            try:
                resolved = manifest.resolve()
            except OSError:
                continue
            if resolved == output or output in resolved.parents:
                continue
            if any(part in {".build_staging", ".resume"} for part in manifest.parts):
                continue
            found.append(manifest)
    return found


def build_formal_exclusions(
    d2_private: Path,
    out_dir: Path,
    required_manifests: list[Path] | None = None,
) -> dict[str, Any]:
    root = Path(d2_private).resolve()
    output = Path(out_dir).resolve()
    if not root.is_dir():
        raise ValueError("private materials root does not exist or is not a directory")

    all_titles: set[str] = set()
    sources: list[dict[str, Any]] = []
    errors: list[str] = []
    manifest_paths = iter_source_manifest_paths(root, output)
    seen_paths = {path.resolve() for path in manifest_paths}
    for required in required_manifests or []:
        required_path = Path(required).resolve()
        if not required_path.is_file():
            raise ValueError("required source manifest is missing")
        if required_path not in seen_paths:
            manifest_paths.append(required_path)
            seen_paths.add(required_path)

    for manifest_path in manifest_paths:
        try:
            key_source = manifest_path.relative_to(root)
        except ValueError:
            key_source = manifest_path
        key = source_key(key_source)
        record: dict[str, Any] = {
            "source_key": key,
            "manifest_sha256": sha256_bytes(manifest_path.read_bytes()),
        }
        try:
            titles, set_count = titles_from_manifest(manifest_path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        record["sets"] = set_count
        record["titles"] = len(titles)
        all_titles.update(titles)
        sources.append(record)

    if errors:
        raise ValueError("; ".join(errors))
    if not sources:
        raise ValueError("no source material manifests found")

    ordered = sorted(all_titles)
    payload = (json.dumps(ordered, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(output / EXCLUDED_TITLES_NAME, payload)
    summary = {
        "schema": EXCLUSION_SUMMARY_SCHEMA,
        "excluded_count": len(ordered),
        "source_manifest_count": len(sources),
        "excluded_titles_sha256": sha256_bytes(payload),
        "sources": sorted(sources, key=lambda item: item["source_key"]),
    }
    atomic_write_bytes(
        output / SUMMARY_NAME,
        (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--d2-private",
        type=Path,
        default=Path(os.environ.get("D2_PRIVATE", "")),
        help="private materials root (default: D2_PRIVATE)",
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="private output directory")
    parser.add_argument(
        "--require-manifest",
        type=Path,
        action="append",
        default=[],
        help="manifest that must be present and included (repeatable)",
    )
    args = parser.parse_args(argv)
    if not str(args.d2_private):
        parser.error("D2_PRIVATE is not set; pass --d2-private")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    summary = build_formal_exclusions(args.d2_private, args.out_dir, args.require_manifest)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
