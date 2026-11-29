"""Freeze and validate offline repair-materials datasets.

The freezer is deliberately local-only. It verifies pinned revision metadata, page
checksums, template consistency, and answer-key shape, then writes manifest.sha256,
SOURCES.md, and a value-free freeze report.
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
from pathlib import Path
from typing import Any

try:  # package import when used as ops.redo.repair_materials.freezer
    from .generator import MANIFEST_SCHEMA, sha256_bytes
except ImportError:  # direct script execution
    from generator import MANIFEST_SCHEMA, sha256_bytes  # type: ignore

LICENSE_NOTE = "Text from English Wikipedia, CC BY-SA 4.0; revisions as listed"
ARTIFACT_RE = re.compile(
    r"(?:\byears?\s+ago\b|\baged\s+\d+\b|\bindex\s+component\b|\bcomponent\b|\[\s*(?:\d+|[a-z])\s*\])",
    re.IGNORECASE,
)


class FreezeError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def wiki_permalink(title: str, revid: int) -> str:
    encoded = urllib.parse.quote(title.replace(" ", "_"), safe=":/()'")
    return f"https://en.wikipedia.org/w/index.php?title={encoded}&oldid={revid}"


def _err(errors: list[str], msg: str) -> None:
    errors.append(msg)


def validate_dataset(root: Path) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    root = Path(root)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return [f"missing manifest.json: {manifest_path}"], {}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"invalid manifest.json: {exc}"], {}

    if manifest.get("schema") != MANIFEST_SCHEMA:
        _err(errors, f"unexpected schema: {manifest.get('schema')!r}")
    sets = manifest.get("sets")
    if not isinstance(sets, list) or not sets:
        _err(errors, "manifest.sets must be a non-empty list")
        return errors, manifest

    stats = {
        "sets": 0,
        "pages": 0,
        "claims": 0,
        "structure_counts": {},
        "kind_counts": {},
    }

    for set_entry in sets:
        set_name = set_entry.get("set")
        if not isinstance(set_name, str) or not set_name:
            _err(errors, "set entry missing set name")
            continue
        stats["sets"] += 1
        set_dir = root / "sets" / set_name
        site_dir = set_dir / "cycle_0" / "site"
        if not site_dir.is_dir():
            _err(errors, f"[{set_name}] missing cycle_0/site")
            continue

        pages = set_entry.get("pages")
        if not isinstance(pages, list) or len(pages) != len(set(pages)) or not pages:
            _err(errors, f"[{set_name}] pages must be a non-empty distinct list")
            continue
        stats["pages"] += len(pages)

        page_sha_list = set_entry.get("page_sha256")
        revisions_list = set_entry.get("revisions")
        if not isinstance(page_sha_list, list) or len(page_sha_list) != 1 or not isinstance(page_sha_list[0], dict):
            _err(errors, f"[{set_name}] page_sha256 must contain exactly one cycle-0 mapping")
            continue
        if not isinstance(revisions_list, list) or len(revisions_list) != 1 or not isinstance(revisions_list[0], dict):
            _err(errors, f"[{set_name}] revisions must contain exactly one cycle-0 mapping")
            continue
        page_sha = page_sha_list[0]
        revisions = revisions_list[0]

        for page in pages:
            if not isinstance(page, str) or page == "index.html" or not re.fullmatch(r"[a-z0-9-]+\.html", page):
                _err(errors, f"[{set_name}] invalid page filename: {page!r}")
                continue
            path = site_dir / page
            if not path.is_file():
                _err(errors, f"[{set_name}] missing page file {page}")
                continue
            actual = sha256_file(path)
            if page_sha.get(page) != actual:
                _err(errors, f"[{set_name}] sha256 mismatch for {page}")
            rev = revisions.get(page)
            if not isinstance(rev, dict):
                _err(errors, f"[{set_name}] missing revision metadata for {page}")
            else:
                if not isinstance(rev.get("revid"), int) or rev["revid"] <= 0:
                    _err(errors, f"[{set_name}] invalid revid for {page}")
                if not rev.get("timestamp"):
                    _err(errors, f"[{set_name}] missing timestamp for {page}")
                if not rev.get("title"):
                    _err(errors, f"[{set_name}] missing title for {page}")

        claims = set_entry.get("claims")
        if not isinstance(claims, list) or not claims:
            _err(errors, f"[{set_name}] claims must be a non-empty list")
            continue
        stats["claims"] += len(claims)
        truth = set_entry.get("truth")
        if not isinstance(truth, list) or len(truth) != 1 or not isinstance(truth[0], dict):
            _err(errors, f"[{set_name}] truth must contain exactly one cycle-0 mapping")
            truth0 = {}
        else:
            truth0 = truth[0]

        seen_prefixes: set[str] = set()
        for idx, claim in enumerate(claims, start=1):
            cid = claim.get("id")
            expected_cid = f"c{idx:02d}"
            if cid != expected_cid:
                _err(errors, f"[{set_name}] claim id mismatch: expected {expected_cid}, got {cid!r}")
                continue
            entity = claim.get("entity")
            label = claim.get("label")
            prefix = claim.get("template_line")
            expected_prefix = f"- {entity} — {label}: "
            if prefix != expected_prefix:
                _err(errors, f"[{set_name}:{cid}] template_line mismatch")
            if prefix in seen_prefixes:
                _err(errors, f"[{set_name}:{cid}] duplicate template_line")
            seen_prefixes.add(str(prefix))

            source_pages = claim.get("source_pages")
            if not isinstance(source_pages, list) or len(source_pages) != 1 or source_pages[0] not in pages:
                _err(errors, f"[{set_name}:{cid}] invalid source_pages")
            if claim.get("answerable") is not True:
                _err(errors, f"[{set_name}:{cid}] main-pool claim is not answerable")
            answer = claim.get("answer")
            if not isinstance(answer, dict):
                _err(errors, f"[{set_name}:{cid}] missing structured answer")
                continue
            for key in ("kind", "display", "components", "required_set"):
                if key not in answer:
                    _err(errors, f"[{set_name}:{cid}] answer missing {key}")
            if not isinstance(answer.get("required_set"), list) or not answer.get("required_set"):
                _err(errors, f"[{set_name}:{cid}] required_set must be non-empty")
            display = str(answer.get("display") or "")
            if not display:
                _err(errors, f"[{set_name}:{cid}] empty answer display")
            if ARTIFACT_RE.search(display):
                _err(errors, f"[{set_name}:{cid}] answer display contains incidental-text artifact")
            if truth0.get(cid) != display:
                _err(errors, f"[{set_name}:{cid}] truth[0] does not match answer.display")
            field_spec = claim.get("field_spec")
            if not isinstance(field_spec, dict):
                _err(errors, f"[{set_name}:{cid}] missing field_spec")
            else:
                for dim in (
                    "entity",
                    "relation",
                    "structure_type",
                    "unit",
                    "scale",
                    "currency",
                    "sign",
                    "percent",
                    "period",
                    "precision",
                    "required_set",
                ):
                    if dim not in field_spec:
                        _err(errors, f"[{set_name}:{cid}] field_spec missing {dim}")

            stype = str(claim.get("structure_type") or "unknown")
            kind = str(answer.get("kind") or "unknown")
            stats["structure_counts"][stype] = stats["structure_counts"].get(stype, 0) + 1
            stats["kind_counts"][kind] = stats["kind_counts"].get(kind, 0) + 1

        template_path = set_dir / "template.md"
        if not template_path.is_file():
            _err(errors, f"[{set_name}] missing template.md")
        else:
            lines = [line for line in template_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            expected_tail = ["Fill each blank with the exact current value as shown on the site."]
            expected_tail.extend(f"{c['template_line']}____" for c in claims)
            if len(lines) != len(expected_tail) + 1 or not lines[0].startswith("# ") or lines[1:] != expected_tail:
                _err(errors, f"[{set_name}] template.md does not match manifest claims")

    return errors, {"manifest": manifest, "stats": stats}


def write_sources_md(root: Path, manifest: dict[str, Any]) -> None:
    lines = [
        "# Sources",
        "",
        LICENSE_NOTE,
        "",
        "| Title | RevID | Timestamp | URL | SHA-256 |",
        "| --- | ---: | --- | --- | --- |",
    ]
    seen: set[tuple[str, int]] = set()
    for set_entry in manifest.get("sets", []):
        pages = set_entry.get("pages") or []
        revisions = (set_entry.get("revisions") or [{}])[0]
        shas = (set_entry.get("page_sha256") or [{}])[0]
        for page in pages:
            rev = revisions.get(page) or {}
            key = (str(rev.get("title") or ""), int(rev.get("revid") or 0))
            if key in seen:
                continue
            seen.add(key)
            title = str(rev.get("title") or "")
            revid = int(rev.get("revid") or 0)
            safe_title = title.replace("|", "\\|")
            lines.append(
                f"| {safe_title} | {revid} | {rev.get('timestamp', '')} | "
                f"{wiki_permalink(title, revid)} | `{shas.get(page, '')}` |"
            )
    (root / "SOURCES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def freeze_dataset(root: Path) -> dict[str, Any]:
    """Validate and freeze a generated dataset directory.

    Raises FreezeError on any validation failure. On success writes manifest.sha256,
    SOURCES.md, and freeze_report.json. The report contains counts and hashes only,
    never answer values or page titles.
    """
    root = Path(root)
    errors, payload = validate_dataset(root)
    if errors:
        raise FreezeError("; ".join(errors))
    manifest = payload["manifest"]
    stats = payload["stats"]

    manifest_bytes = (root / "manifest.json").read_bytes()
    manifest_sha = sha256_bytes(manifest_bytes)
    (root / "manifest.sha256").write_text(manifest_sha + "\n", encoding="utf-8")
    write_sources_md(root, manifest)
    report = {
        "schema": "vacant.repair.freeze_report/1",
        "manifest_sha256": manifest_sha,
        "sets": stats["sets"],
        "pages": stats["pages"],
        "claims": stats["claims"],
        "structure_counts": dict(sorted(stats["structure_counts"].items())),
        "kind_counts": dict(sorted(stats["kind_counts"].items())),
    }
    (root / "freeze_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    args = ap.parse_args(argv)
    try:
        report = freeze_dataset(args.root)
    except FreezeError as exc:
        print(f"FREEZE_ERROR: {exc}")
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
