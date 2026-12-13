#!/usr/bin/env python3
"""Create a project-local skill from the framework's versioned template."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
import uuid
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from project_binding import inspect_project, make_instance
from platform_support import portable_name
from render_project_views import render as render_project_views
from research_work import new_task_uid, task_id_for_workspace


SKILL_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TEMPLATE_ROOT = Path(__file__).resolve().parent / "project-skill-template"


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def render(source: Path, destination: Path, replacements: dict[str, str]) -> None:
    text = source.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        raise ValueError(f"unresolved template token in {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8", newline="\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--skill-name", required=True)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--goal", required=True)
    parser.add_argument("--scope", action="append", required=True)
    parser.add_argument("--non-goal", action="append", default=[])
    parser.add_argument("--assumption", action="append", default=[])
    parser.add_argument("--evidence-standard", action="append", required=True)
    parser.add_argument("--criterion", action="append", required=True)
    parser.add_argument("--high-task", action="append", default=[])
    parser.add_argument("--low-task", action="append", default=[])
    return parser.parse_args()


def discovery_result(project_root: Path, skill_name: str) -> dict[str, str | None]:
    current = Path.cwd().resolve()
    upward_scope = [current]
    if not (current / ".git").exists():
        for parent in current.parents:
            upward_scope.append(parent)
            if (parent / ".git").exists():
                break
        else:
            upward_scope = [current]
    canonical = project_root.resolve() / ".agents" / "skills" / skill_name
    alias = next((scope / ".agents" / "skills" / skill_name for scope in upward_scope
                  if (scope / ".agents" / "skills" / skill_name).is_symlink()
                  and (scope / ".agents" / "skills" / skill_name).resolve() == canonical), None)
    status = "current-scope" if project_root.resolve() in upward_scope or alias else "new-project-root-session-required"
    return {
        "status": status,
        "current_working_directory": str(current),
        "launch_directory": str(project_root),
        "invocation": f"${skill_name}",
        "canonical_skill_root": str(canonical),
        "workspace_entry": str(alias) if alias else None,
    }


def initialize(args: argparse.Namespace, *, project_id: str | None = None) -> dict:
    root = args.project_root.expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"project root is not a directory: {root}")
    if not portable_name(args.skill_name) or not SKILL_RE.fullmatch(args.skill_name) or len(args.skill_name) > 63:
        raise SystemExit("skill name must be portable and <=63 chars of lowercase letters, digits, and single hyphens")
    if not args.project_name.strip() or "\n" in args.project_name:
        raise SystemExit("project name must be a non-empty single line")

    skill_root = root / ".agents" / "skills" / args.skill_name
    if skill_root.exists():
        raise SystemExit(f"destination already exists: {skill_root}")

    framework_root = Path(__file__).resolve().parents[2]
    template_root = TEMPLATE_ROOT
    framework_map = json.loads((framework_root / "references" / "framework-map.json").read_text(encoding="utf-8"))
    framework_version = framework_map["framework_version"]
    generated_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    project_id = project_id or f"proj-{uuid.uuid4()}"

    replacements = {
        "SKILL_NAME": args.skill_name,
        "PROJECT_NAME_HEADING": args.project_name,
        "PROJECT_NAME_JSON": json.dumps(args.project_name, ensure_ascii=False),
        "DESCRIPTION_JSON": json.dumps(
            f'Manage the long-running project "{args.project_name}" through explicit maintainer, explorer, and integration sessions. Invoke explicitly for this project only.',
            ensure_ascii=False,
        ),
        "DEFAULT_PROMPT_JSON": json.dumps(
            f"Use ${args.skill_name} to continue this managed project.", ensure_ascii=False
        ),
        "GENERATED_AT": generated_at,
        "PROJECT_ID": project_id,
    }

    try:
        render(template_root / "SKILL.md.tmpl", skill_root / "SKILL.md", replacements)
        render(
            template_root / "agents" / "openai.yaml.tmpl",
            skill_root / "agents" / "openai.yaml",
            replacements,
        )
        render(
            template_root / "project-instructions.md.tmpl",
            skill_root / "project-instructions.md",
            replacements,
        )

        records = []
        task_ids: dict[str, list[str]] = {"high": [], "low": []}
        task_board: dict[str, list[dict[str, str]]] = {"high": [], "low": []}
        task_number = 1
        for priority, titles in (("high", args.high_task), ("low", args.low_task)):
            for title in titles:
                task_id = task_id_for_workspace(f"task-{task_number:03d}")
                task_number += 1
                task_ids[priority].append(task_id)
                records.append(
                    {
                        "id": task_id,
                        "kind": "task",
                        "task_uid": new_task_uid(),
                        "title": title,
                        "confirmation_status": "accepted",
                        "content": {},
                    }
                )
                task_board[priority].append({"task_id": task_id, "status": "pending"})

        relations = [
            {
                "id": f"relation-{index:03d}",
                "from": "objective-001",
                "type": "contains",
                "to": task_id,
                "confirmation_status": "accepted",
            }
            for index, task_id in enumerate(task_ids["high"] + task_ids["low"], start=1)
        ]
        project_state = {
            "schema": "ltpm-project-state/v2",
            "project_id": project_id,
            "project_name": args.project_name,
            "revision": 0,
            "objective_contract": {
                "objective_id": "objective-001",
                "objective_revision": 0,
                "objective": args.goal,
                "scope": args.scope,
                "non_goals": args.non_goal,
                "assumptions": args.assumption,
                "evidence_standard": args.evidence_standard,
                "completion_standard": args.criterion,
            },
            "current_focus": {
                "active_task_id": (task_ids["high"] + task_ids["low"] + [None])[0],
                "task_contract": None,
            },
        }
        board = {
            "schema": "ltpm-task-board/v1",
            "project_id": project_id,
            "project_revision": 0,
            "tasks": task_board,
        }
        record_store = {
            "schema": "ltpm-record-store/v2",
            "project_id": project_id,
            "project_revision": 0,
            "records": records,
            "relations": relations,
        }
        source_registry = {
            "schema": "ltpm-source-registry/v1",
            "project_id": project_id,
            "project_revision": 0,
            "sources": [],
        }
        index_manifest = {
            "schema": "ltpm-index-manifest/v1",
            "project_id": project_id,
            "status": "not-built",
            "generated_from_revision": None,
            "generated_at": None,
            "coverage": {
                "authorized_scope": [
                    "state/project.json",
                    "state/task-board.json",
                    "records/store.json",
                    "sources/registry.json metadata",
                ],
                "indexed_record_ids": [],
                "indexed_source_ids": [],
                "indexed_paths": [],
                "exclusions": [
                    {
                        "scope": "registered source contents",
                        "reason": "no retrieval index has been built or authorized",
                    },
                    {
                        "scope": "work/",
                        "reason": "pending material is not formal project knowledge",
                    },
                ],
            },
        }
        write_json(skill_root / "state" / "project.json", project_state)
        write_json(skill_root / "state" / "task-board.json", board)
        write_json(skill_root / "records" / "store.json", record_store)
        write_json(skill_root / "sources" / "registry.json", source_registry)
        write_json(skill_root / "index" / "manifest.json", index_manifest)
        write_json(
            skill_root / "framework" / "instance.json",
            make_instance(skill_root, project_id, args.skill_name, framework_version, generated_at),
        )
        for relative in (
            "records/materials",
            "work/explorations",
            "work/candidate-tools",
            "work/transactions",
            "packages/inbox",
            "packages/outbox",
            "packages/archive",
            "packages/archive/receipts",
        ):
            (skill_root / relative).mkdir(parents=True, exist_ok=True)
        render_project_views(skill_root)
        from render_project_page import render as render_project_page
        render_project_page(skill_root)
    except Exception:
        if skill_root.exists():
            shutil.rmtree(skill_root)
        raise

    binding = inspect_project(skill_root)
    if binding["status"] != "compatible":
        raise SystemExit(f"generated child is not compatible: {'; '.join(binding['issues'])}")
    return {
        "created": str(skill_root),
        "project_id": project_id,
        "revision": 0,
        "binding_status": binding["status"],
        "entry_protocol": binding["entry_protocol"],
        "views": {
            "machine": str(skill_root / "views" / "project-map.json"),
            "human_review": str(skill_root / "views" / "project-map.md"),
            "human_explanation": str(skill_root / "views" / "project.html"),
        },
        "discovery": discovery_result(root, args.skill_name),
    }


def main() -> int:
    print(json.dumps(initialize(parse_args()), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
