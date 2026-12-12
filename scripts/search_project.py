#!/usr/bin/env python3
"""Search authorized formal project metadata and always report retrieval coverage."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from project_binding import require_binding


def text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def search(skill_root: Path, query: str) -> dict:
    binding = require_binding(skill_root, write=False)
    project = load(skill_root / "state" / "project.json")
    store = load(skill_root / "records" / "store.json")
    registry = load(skill_root / "sources" / "registry.json")
    manifest = load(skill_root / "index" / "manifest.json")
    needle = query.casefold()
    results = []
    for record in store.get("records", []):
        if needle in text(record).casefold():
            results.append(
                {
                    "kind": "formal-record",
                    "id": record.get("id"),
                    "record_kind": record.get("kind"),
                    "title": record.get("title"),
                    "location": "records/store.json",
                }
            )
    for source in registry.get("sources", []):
        if needle in text(source).casefold():
            results.append(
                {
                    "kind": "source-registry-metadata",
                    "id": source.get("source_id"),
                    "source_type": source.get("source_type"),
                    "title": source.get("title"),
                    "location": "sources/registry.json",
                }
            )
    searched = [
        {
            "scope": "accepted formal record metadata and content stored in records/store.json",
            "record_ids": [record.get("id") for record in store.get("records", [])],
        },
        {
            "scope": "accepted source registry metadata; registered source bodies were not opened",
            "source_ids": [source.get("source_id") for source in registry.get("sources", [])],
        },
    ]
    not_searched = list(manifest.get("coverage", {}).get("exclusions", []))
    statement = (
        f"Found {len(results)} match(es) within the searched and authorized scope."
        if results
        else "No matches were found within the explicitly reported searched and authorized scope; index status and unsearched sources are reported below, and this does not establish absence from the project."
    )
    return {
        "query": query,
        "project_id": project.get("project_id"),
        "project_revision": project.get("revision"),
        "binding_status": binding["status"],
        "results": results,
        "coverage": {
            "index_status": manifest.get("status"),
            "index_generated_from_revision": manifest.get("generated_from_revision"),
            "searched": searched,
            "not_searched": not_searched,
            "statement": statement,
        },
    }


def compact_result(result, limit=10, offset=0):
    """Preserve coverage claims, with bounded hit lists and counted ID inventories."""
    if limit < 1 or offset < 0:
        raise ValueError("limit must be positive and offset must be nonnegative")
    result = json.loads(json.dumps(result))
    coverage = result.get('coverage', {})
    for scope in coverage.get('searched', []):
        for key in ('record_ids', 'source_ids'):
            if key in scope:
                scope[key.removesuffix('_ids') + '_count'] = len(scope.pop(key))
    if 'metadata_source_ids' in coverage:
        coverage['metadata_source_count'] = len(coverage.pop('metadata_source_ids'))
    for key in ('results', 'matches'):
        if key in result and isinstance(result[key], list):
            items = result[key]
            result[key] = items[offset:offset + limit]
            result['pagination'] = {'total': len(items), 'offset': offset,
                                    'next_offset': offset + limit if offset + limit < len(items) else None}
    result['detail_hint'] = 'Omit --compact for the original complete result and coverage ID lists.'
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-skill", required=True, type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--scope", choices=("formal", "materials"), default="formal")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    try:
        root = args.project_skill.expanduser().resolve()
        if args.scope == "materials":
            from research_catalog import search_materials
            binding = require_binding(root, write=False)
            result = {**search_materials(root, args.query), "binding_status": binding["status"]}
        else:
            result = search(root, args.query)
        if args.compact:
            result = compact_result(result, args.limit, args.offset)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
