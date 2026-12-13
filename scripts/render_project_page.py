#!/usr/bin/env python3
"""Render the offline human explanation of a project's research structure."""
from __future__ import annotations

import argparse
import re
import json
from pathlib import Path

from research_catalog import build_catalog
from research_work import assignment_status, regular_file
from render_project_views import write_atomic


def transfer_rows(root, catalog):
    """Project only filenames and status. Pending transfers never become tree nodes."""
    rows = []
    tasks = catalog["task_records"]
    accepted = {r["returned_task"]: r["id"] for r in catalog["reports"] if isinstance(r["returned_task"], str)}
    for kind, directory in (("assignment", "received-assignments"), ("result", "returned-tasks")):
        base = root / "work" / directory
        if not base.is_dir() or base.is_symlink() or base.parent.is_symlink():
            continue
        for folder in sorted(base.iterdir()):
            if folder.is_symlink() or not re.fullmatch("[a-f0-9]{64}", folder.name):
                continue
            try:
                relative = folder.relative_to(root).as_posix()
                receipt = json.loads(regular_file(root, relative + "/receipt.json").read_text(encoding="utf-8"))
                if not isinstance(receipt, dict) or receipt.get("project_id") != catalog["project_id"]:
                    continue
                status = assignment_status(receipt, {"records": tasks}) if kind == "result" else None
                local = next((t["id"] for t in tasks if t.get("assignment", {}).get("package_id") == folder.name), None)
                if status == "matched":
                    local = receipt["assigned_from"]
                sources = folder / "sources"
                names = []
                if not sources.is_symlink() and sources.is_dir():
                    names = sorted(p.name for p in sources.iterdir() if not p.is_symlink() and p.is_file())
                rows.append({"kind": kind, "title": receipt["title"], "task": receipt["task_id"],
                             "local": local, "report": accepted.get(folder.name), "inputs": names,
                             "directory": relative, "status": status, "key": folder.name})
            except (OSError, ValueError, KeyError, TypeError):
                rows.append({"kind": "unreadable", "key": folder.name})
    return rows


def render(root, *, include_material_text=False):
    catalog = build_catalog(root, include_text=include_material_text, include_project_text=False, summary_only=True)
    catalog["transfers"] = transfer_rows(root, catalog)
    catalog["material_text_included"] = include_material_text
    catalog["reviews"] = [{"id": item["id"], "title": item["title"], "content": {
        "proposal": item["content"]["proposal"], "discussions": item["content"]["discussions"],
    }} for item in catalog["reviews"]]
    assets = Path(__file__).resolve().parents[1] / "assets"
    template = (assets / "project-page.html").read_text(encoding="utf-8")
    for slot, filename in (("__PROJECT_STYLE__", "project-page.css"),
                           ("__TREE_LAYOUT__", "research-tree-layout.js"), ("__PROJECT_SCRIPT__", "project-page.js")):
        template = template.replace(slot, (assets / filename).read_text(encoding="utf-8"))
    data = json.dumps(catalog, ensure_ascii=False).replace("<", "\\u003c")
    output = root / "views/project.html"
    if output.is_symlink() or output.parent.is_symlink():
        raise ValueError("project page destination must not be a symlink")
    write_atomic(output, template.replace("__PROJECT_DATA__", data))
    return {"page": str(output), "project_revision": catalog["revision"],
            "commentary_needs_review": catalog["commentary"]["needs_review"],
            "coverage": catalog["coverage"]}


def refresh_if_present(root):
    """A failed derived-page refresh must not misreport an accepted commit as failed."""
    try:
        if not (root / "views/project.html").exists() and not build_catalog(root)["tree"]:
            return {"status": "not-created", "hint": "run render_project_page.py --project-skill CHILD"}
        return {"status": "updated", **render(root)}
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"status": "stale", "error": str(error), "hint": "regenerate the offline project page"}


def main():
    from project_binding import require_binding
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-skill", type=Path, required=True)
    parser.add_argument("--include-material-text", action="store_true", help="embed explicitly registered UTF-8 material text for offline body search")
    args = parser.parse_args()
    try:
        root = args.project_skill.expanduser().resolve()
        require_binding(root, write=True)
        result = render(root, include_material_text=args.include_material_text)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
