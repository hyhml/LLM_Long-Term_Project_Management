#!/usr/bin/env python3
"""Render the offline human explanation of a project's research structure."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from research_catalog import build_catalog
from render_project_views import write_atomic


def render(root, *, include_material_text=False):
    catalog = build_catalog(root, include_text=include_material_text, include_project_text=False, summary_only=True)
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
