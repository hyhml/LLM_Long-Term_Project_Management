#!/usr/bin/env python3
"""Validate authoritative project data, derived views, and retrieval coverage metadata."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from project_binding import CURRENT_DATA_SCHEMAS, INSTANCE_SCHEMA, MANAGER_SKILL, managed_hashes
from render_project_views import TREE_SCHEMA, build_project_map, build_project_markdown, load_inputs, load_object
from research_work import check_task_identity, regular_file, report_digest, report_path, reports, task_id_for_workspace


REQUIRED = (
    "SKILL.md",
    "agents/openai.yaml",
    "project-instructions.md",
    "framework/instance.json",
    "state/project.json",
    "state/task-board.json",
    "records/store.json",
    "sources/registry.json",
    "views/project-map.json",
    "index/manifest.json",
)
SCHEMAS = {
    "project": "ltpm-project-state/v2",
    "board": "ltpm-task-board/v1",
    "store": "ltpm-record-store/v2",
    "sources": "ltpm-source-registry/v1",
    "view": "ltpm-project-map-view/v3",
    "index": "ltpm-index-manifest/v1",
}
PRIORITIES = {"high", "low"}
TASK_STATUSES = {"pending", "active", "blocked", "done"}
RELATIONS = {
    "contains",
    "depends_on",
    "causes",
    "supports",
    "contradicts",
    "tests",
    "produces",
    "supersedes",
    "blocks",
    "derived_from",
    "evaluates",
    "decides",
    "cites",
}
CORE_KINDS = {"task", "claim", "evidence", "attempt", "review", "decision", "question", "artifact", "risk"}
DISALLOWED_FORMAL_KINDS = {"log", "cache", "raw-output", "temporary"}
FAILED_ATTEMPT_FIELDS = {
    "attempted",
    "failure_reason",
    "failure_conditions",
    "retry_conditions",
    "evidence_or_reproduction",
}
TASK_CONTRACT_SCHEMA = "ltpm-task-contract/v1"
CLASSIFICATION_LAYERS = {"framework", "data", "mixed", "none/read-only"}
DATA_SUBTYPES = {"project", "regression", "evaluation", "environment", "private-user"}
AUDIENCES = {"runtime-user", "developer", "both"}
CONTROL_FIELDS = {"write_authority", "storage_targets", "validation_route", "version_route", "release_boundary"}


def validate_research_tree(content: dict, endpoints: set[str]) -> tuple[list[str], set[str]]:
    errors: list[str] = []
    nodes = content.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return ["research content tree requires a non-empty nodes list"], set()
    by_id: dict[str, dict] = {}
    if content.get("workflow") not in (None, "object-centered"):
        errors.append("unsupported research tree workflow")
    external = content.get("unavailable_evidence", {})
    if not isinstance(external, dict) or any(not non_empty(key) or not non_empty(value) for key, value in external.items()):
        errors.append("unavailable evidence must map reference IDs to labels")
        external = {}
    for node in nodes:
        if not isinstance(node, dict):
            errors.append("research tree node must be an object")
            continue
        node_id = node.get("node_id")
        if not isinstance(node_id, str) or not node_id.strip() or node_id in by_id:
            errors.append("research tree node IDs must be non-empty and unique")
            continue
        by_id[node_id] = node
        for field in ("title", "question", "evidence_assessment"):
            if not non_empty(node.get(field)):
                errors.append(f"research tree node {node_id} requires {field}")
        for field in ("depends_on", "evidence_refs", "open_gaps"):
            values = node.get(field)
            if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
                errors.append(f"research tree node {node_id} {field} must be a string list")
        ideas = node.get("user_ideas", [])
        if not isinstance(ideas, list) or any(
            not isinstance(idea, dict) or not non_empty(idea.get("text"))
            or idea.get("status") not in ("idea", "current", "superseded")
            for idea in ideas
        ):
            errors.append(f"research tree node {node_id} has invalid user ideas")
        if "parent_id" not in node:
            errors.append(f"research tree node {node_id} requires parent_id")
        parent = node.get("parent_id")
        if parent is not None and (not isinstance(parent, str) or not parent.strip()):
            errors.append(f"research tree node {node_id} parent_id must be null or a non-empty string")
    for node_id, node in by_id.items():
        linked = ([node.get("parent_id")] if node.get("parent_id") is not None else []) + (
            node.get("depends_on") if isinstance(node.get("depends_on"), list) else []
        )
        for linked_id in linked:
            if not isinstance(linked_id, str) or linked_id not in by_id:
                errors.append(f"research tree node {node_id} references unknown node {linked_id}")
            if linked_id == node_id:
                errors.append(f"research tree node {node_id} cannot reference itself")
        if isinstance(node.get("evidence_refs"), list):
            for reference in node["evidence_refs"]:
                if not isinstance(reference, str) or (reference not in endpoints and reference not in external):
                    errors.append(f"research tree node {node_id} references unknown evidence {reference}")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        if node_id in visiting:
            errors.append(f"research tree has a dependency cycle at {node_id}")
            return
        visiting.add(node_id)
        node = by_id[node_id]
        links = ([node.get("parent_id")] if node.get("parent_id") is not None else []) + (
            node.get("depends_on") if isinstance(node.get("depends_on"), list) else []
        )
        for linked_id in links:
            if isinstance(linked_id, str) and linked_id in by_id:
                visit(linked_id)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in by_id:
        visit(node_id)
    return errors, set(by_id)


def non_empty(value: object) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(value)
    if isinstance(value, dict):
        return bool(value)
    return value is not None


def valid_extension(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*:[a-z0-9]+(?:-[a-z0-9]+)*", value) is not None


def validate_task_contract(value: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, dict):
        return ["task_contract must be null or an object"]
    if value.get("schema") != TASK_CONTRACT_SCHEMA:
        errors.append("task_contract has an unsupported schema")
    for field in ("expected_result", "stop_condition"):
        if not non_empty(value.get(field)):
            errors.append(f"task_contract {field} must not be empty")
    for field in ("scope", "non_goals", "acceptance_evidence", "allowed_side_effects"):
        items = value.get(field)
        if not isinstance(items, list) or any(not isinstance(item, str) or not item.strip() for item in items):
            errors.append(f"task_contract {field} must be a list of non-empty strings")
    if isinstance(value.get("scope"), list) and not value["scope"]:
        errors.append("task_contract scope must not be empty")
    if isinstance(value.get("acceptance_evidence"), list) and not value["acceptance_evidence"]:
        errors.append("task_contract acceptance_evidence must not be empty")

    classification = value.get("classification")
    if not isinstance(classification, dict):
        errors.append("task_contract classification must be an object")
    else:
        layer = classification.get("layer")
        if layer not in CLASSIFICATION_LAYERS:
            errors.append("task_contract classification layer is invalid")
        if layer == "data" and classification.get("data_subtype") not in DATA_SUBTYPES:
            errors.append("task_contract classification data_subtype is invalid")
        if classification.get("audience") not in AUDIENCES:
            errors.append("task_contract classification audience is invalid")
        if layer != "data" or classification.get("data_subtype") != "project":
            errors.append("a formal project task contract must be classified as data:project")

    control = value.get("control_plan")
    if not isinstance(control, dict):
        errors.append("task_contract control_plan must be an object")
    else:
        missing = CONTROL_FIELDS - set(control)
        if missing:
            errors.append(f"task_contract control_plan is missing: {', '.join(sorted(missing))}")
        for field in ("storage_targets", "validation_route"):
            items = control.get(field)
            if not isinstance(items, list) or not items or any(not isinstance(item, str) or not item.strip() for item in items):
                errors.append(f"task_contract control_plan {field} must be a non-empty string list")
        for field in ("write_authority", "version_route", "release_boundary"):
            if not non_empty(control.get(field)):
                errors.append(f"task_contract control_plan {field} must not be empty")
    return errors


def validate(
    root: Path,
    allow_legacy: bool = False,
    allow_managed_mismatch: bool = False,
    *,
    existing_task_ids: frozenset[str] | None = frozenset(),
) -> list[str]:
    """Check all task IDs by default, or just additions relative to the live set.

    None is for callers that preserve the entire task store (adapter checks
    and read-only tree export). It never relaxes record or reference checks.
    """
    errors: list[str] = []
    legacy = allow_legacy and not (root / "framework" / "instance.json").is_file() and (root / "framework" / "version.json").is_file()
    required = tuple(relative for relative in REQUIRED if relative not in {"project-instructions.md", "framework/instance.json"})
    required += ("framework/version.json",) if legacy else ("project-instructions.md", "framework/instance.json")
    for relative in required:
        if not (root / relative).is_file():
            errors.append(f"missing required file: {relative}")
    if errors:
        return errors

    skill_text = (root / "SKILL.md").read_text(encoding="utf-8")
    if not re.search(r"^name: [a-z0-9]+(?:-[a-z0-9]+)*$", skill_text, re.MULTILINE):
        errors.append("SKILL.md has no valid skill name")
    openai_text = (root / "agents" / "openai.yaml").read_text(encoding="utf-8")
    if "allow_implicit_invocation: false" not in openai_text:
        errors.append("project skill must disable implicit invocation")

    try:
        project, board, store, sources = load_inputs(root)
        view = load_object(root / "views" / "project-map.json")
        index = load_object(root / "index" / "manifest.json")
        adapter = load_object(root / "framework" / ("version.json" if legacy else "instance.json"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(str(exc))
        return errors

    values = {"project": project, "board": board, "store": store, "sources": sources, "view": view, "index": index}
    for name, schema in SCHEMAS.items():
        if values[name].get("schema") != schema:
            errors.append(f"unsupported {name} schema")

    project_id = project.get("project_id")
    project_ids = [board.get("project_id"), store.get("project_id"), sources.get("project_id"), view.get("project_id"), index.get("project_id"), adapter.get("project_id")]
    if not isinstance(project_id, str) or not project_id or any(value != project_id for value in project_ids):
        errors.append("project_id is missing or inconsistent")
    if not legacy:
        if adapter.get("schema") != INSTANCE_SCHEMA:
            errors.append("unsupported project instance schema")
        if adapter.get("manager_skill") != MANAGER_SKILL:
            errors.append("project instance has an unsupported manager_skill")
        match = re.search(r"^name: ([a-z0-9]+(?:-[a-z0-9]+)*)$", skill_text, re.MULTILINE)
        observed_skill_name = match.group(1) if match else None
        if adapter.get("skill_name") != observed_skill_name:
            errors.append("SKILL.md name and instance skill_name must match")
        declared_schemas = adapter.get("data_schemas")
        if not isinstance(declared_schemas, dict) or any(
            declared_schemas.get(key) != value for key, value in CURRENT_DATA_SCHEMAS.items()
        ):
            errors.append("project instance data_schemas are missing or unsupported")
        ownership = adapter.get("ownership")
        if not isinstance(ownership, dict):
            errors.append("project instance ownership declaration is missing")
        else:
            expected_hashes = ownership.get("managed_hashes")
            if not isinstance(expected_hashes, dict) or not expected_hashes:
                errors.append("project instance managed hashes are missing")
            else:
                try:
                    if managed_hashes(root, sorted(expected_hashes)) != expected_hashes and not allow_managed_mismatch:
                        errors.append("framework-managed adapter file hash mismatch")
                except ValueError as exc:
                    errors.append(str(exc))
    if not non_empty(project.get("project_name")):
        errors.append("project_name must not be empty")
    revision = project.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        errors.append("project revision must be a non-negative integer")
    for name, value in (("task board", board), ("record store", store), ("source registry", sources)):
        if value.get("project_revision") != revision:
            errors.append(f"{name} revision does not match project revision")

    contract = project.get("objective_contract")
    contract_ids: set[str] = set()
    if not isinstance(contract, dict):
        errors.append("objective_contract must be an object")
    else:
        objective_id = contract.get("objective_id")
        if not isinstance(objective_id, str) or not objective_id:
            errors.append("objective_contract requires a stable objective_id")
        else:
            contract_ids.add(objective_id)
        if not isinstance(contract.get("objective_revision"), int) or isinstance(contract.get("objective_revision"), bool) or contract.get("objective_revision", -1) < 0:
            errors.append("objective_revision must be a non-negative integer")
        if not non_empty(contract.get("objective")):
            errors.append("objective must not be empty")
        for field in ("scope", "non_goals", "assumptions", "evidence_standard", "completion_standard"):
            if not isinstance(contract.get(field), list) or any(not isinstance(item, str) or not item.strip() for item in contract.get(field, [])):
                errors.append(f"objective_contract {field} must be a list of non-empty strings")
        for required_non_empty in ("scope", "evidence_standard", "completion_standard"):
            if isinstance(contract.get(required_non_empty), list) and not contract[required_non_empty]:
                errors.append(f"objective_contract {required_non_empty} must not be empty")

    records = store.get("records")
    if not isinstance(records, list):
        errors.append("records must be a list")
        records = []
    record_ids: set[str] = set()
    task_ids: set[str] = set()
    task_uids: set[str] = set()
    assignments: set[str] = set()
    tree_records: list[dict] = []
    for record in records:
        if not isinstance(record, dict):
            errors.append("formal record must be an object")
            continue
        record_id = record.get("id")
        if not isinstance(record_id, str) or not record_id or record_id in record_ids:
            errors.append("formal record IDs must be non-empty and unique")
            continue
        record_ids.add(record_id)
        if not non_empty(record.get("title")):
            errors.append(f"formal record title must not be empty: {record_id}")
        if record.get("confirmation_status") != "accepted":
            errors.append(f"formal record is not accepted: {record_id}")
        kind = record.get("kind")
        if kind in DISALLOWED_FORMAL_KINDS:
            errors.append(f"transient material cannot be a formal record: {record_id}")
        elif kind not in CORE_KINDS and not valid_extension(kind):
            errors.append(f"invalid record kind for {record_id}; use a core kind or namespaced extension")
        if kind == "task":
            task_ids.add(record_id)
            try:
                check_task_identity(record, project_id)
                assignment_key = record.get("assignment", {}).get("package_id")
                if assignment_key:
                    if assignment_key in assignments:
                        errors.append(f"duplicate received assignment for {record_id}")
                    assignments.add(assignment_key)
                if "task_uid" in record:
                    if record["task_uid"] in task_uids:
                        errors.append(f"duplicate task_uid for {record_id}")
                    task_uids.add(record["task_uid"])
            except ValueError as error:
                errors.append(f"task {record_id}: {error}")
            if existing_task_ids is not None and record_id not in existing_task_ids:
                try:
                    task_id_for_workspace(record_id)
                except ValueError as error:
                    errors.append(str(error))
        content = record.get("content")
        if not isinstance(content, dict):
            errors.append(f"formal record content must be an object: {record_id}")
            continue
        if kind == "attempt" and content.get("outcome") == "failed":
            missing = sorted(field for field in FAILED_ATTEMPT_FIELDS if not non_empty(content.get(field)))
            if missing:
                errors.append(f"failed attempt {record_id} lacks reusable failure context: {', '.join(missing)}")
        if kind == "artifact" and content.get("schema") == TREE_SCHEMA:
            tree_records.append(record)
        if kind == "review" and content.get("schema") == "ltpm-research-review/v1":
            try:
                from research_catalog import digest_object
                context = content["context"]
                selected = {(item["id"], item["sha256"]) for item in context["discussions"]}
                if (context["project_id"] != project["project_id"]
                        or context["tree_sha256"] != digest_object(context["tree"])
                        or not non_empty(content["proposal"])
                        or any((item["id"], item["sha256"]) not in selected for item in content["discussions"])):
                    raise ValueError("inconsistent snapshot or discussion selection")
            except (KeyError, TypeError, ValueError) as error:
                errors.append(f"invalid research review {record_id}: {error}")

    board_tasks = board.get("tasks")
    listed_task_ids: list[str] = []
    if not isinstance(board_tasks, dict) or set(board_tasks) != PRIORITIES:
        errors.append("task board must contain exactly high and low task lists")
    else:
        for priority, entries in board_tasks.items():
            if not isinstance(entries, list):
                errors.append(f"task board {priority} must be a list")
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    errors.append(f"task board {priority} entry must be an object")
                    continue
                task_id = entry.get("task_id")
                if not isinstance(task_id, str) or not task_id:
                    errors.append(f"task board {priority} task_id must be a non-empty string")
                    continue
                listed_task_ids.append(task_id)
                if task_id not in task_ids:
                    errors.append(f"task board references an unknown task: {task_id}")
                if entry.get("status") not in TASK_STATUSES:
                    errors.append(f"invalid task status for {task_id}")
        if len(listed_task_ids) != len(set(listed_task_ids)) or set(listed_task_ids) != task_ids:
            errors.append("every formal task must appear exactly once in the task board")

    focus = project.get("current_focus")
    if not isinstance(focus, dict):
        errors.append("current_focus must be an object")
    else:
        if focus.get("active_task_id") is not None and focus.get("active_task_id") not in task_ids:
            errors.append("active_task_id is not a known formal task")
        if focus.get("task_contract") is not None:
            errors.extend(validate_task_contract(focus.get("task_contract")))

    source_values = sources.get("sources")
    if not isinstance(source_values, list):
        errors.append("sources registry must contain a sources list")
        source_values = []
    source_ids: set[str] = set()
    for source in source_values:
        if not isinstance(source, dict):
            errors.append("registered source must be an object")
            continue
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id or source_id in source_ids:
            errors.append("source IDs must be non-empty and unique")
            continue
        source_ids.add(source_id)
        if source.get("confirmation_status") != "accepted":
            errors.append(f"registered source is not accepted: {source_id}")
        for field in ("source_type", "title", "access_scope"):
            if not non_empty(source.get(field)):
                errors.append(f"registered source {source_id} requires {field}")
        paths = source.get("search_text_paths", [])
        if not isinstance(paths, list) or any(not non_empty(path) for path in paths):
            errors.append(f"registered source {source_id} search_text_paths must be a string list")

    from tool_assets import validate_artifacts
    errors.extend(validate_artifacts(root, {"records": [item for item in records if isinstance(item, dict)]}))

    tree_node_ids: set[str] = set()
    if len(tree_records) > 1:
        errors.append("a project may have at most one accepted research content tree")
    elif tree_records:
        tree_errors, tree_node_ids = validate_research_tree(tree_records[0]["content"], record_ids | source_ids)
        errors.extend(tree_errors)
    archive = reports({"records": [record for record in records if isinstance(record, dict) and record.get("id") in record_ids]})
    successors: set[str] = set()
    for report_id, record in archive.items():
        content = record["content"]
        nodes = content.get("nodes")
        refs = content.get("source_refs", [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in source_ids for ref in refs):
            errors.append(f"report {report_id} references unknown registered sources")
        if not tree_records:
            errors.append(f"report {report_id} requires an accepted research tree")
        if not isinstance(nodes, list) or any(not isinstance(node, str) or node not in tree_node_ids for node in nodes):
            errors.append(f"report {report_id} references unknown research nodes")
        previous = content.get("previous")
        if previous is not None:
            if not isinstance(previous, str) or previous not in archive or previous in successors:
                errors.append(f"report {report_id} has an invalid previous version")
            else:
                successors.add(previous)
        seen = {report_id}
        while isinstance(previous, str) and previous in archive:
            if previous in seen:
                errors.append(f"report {report_id} has a version cycle")
                break
            seen.add(previous)
            previous = archive[previous]["content"].get("previous")
        try:
            digest = report_digest(regular_file(root, report_path(report_id)).read_bytes())
            if digest != content.get("sha256"):
                errors.append(f"report {report_id} body checksum mismatch")
        except (OSError, ValueError) as error:
            errors.append(str(error))
    for record in records:
        if not isinstance(record, dict) or record.get("kind") != "task":
            continue
        content = record.get("content")
        if not isinstance(content, dict) or "research_tree_refs" not in content:
            continue
        refs = content["research_tree_refs"]
        if not tree_records:
            errors.append(f"task {record.get('id')} references a missing research content tree")
            continue
        if not isinstance(refs, list) or not refs:
            errors.append(f"task {record.get('id')} research_tree_refs must be a non-empty list")
            continue
        for ref in refs:
            if not isinstance(ref, dict) or not isinstance(ref.get("node_id"), str) or ref["node_id"] not in tree_node_ids:
                errors.append(f"task {record.get('id')} references an unknown research tree node")
                continue
            for field in ("evidence_gap", "tree_update_after_task"):
                if not non_empty(ref.get(field)):
                    errors.append(f"task {record.get('id')} tree reference requires {field}")
            expected = ref.get("acceptance_evidence")
            if not isinstance(expected, list) or not expected or any(not isinstance(item, str) or not item.strip() for item in expected):
                errors.append(f"task {record.get('id')} tree reference requires acceptance_evidence")

    relations = store.get("relations")
    if not isinstance(relations, list):
        errors.append("relations must be a list")
        relations = []
    endpoints = contract_ids | record_ids | source_ids
    relation_ids: set[str] = set()
    for relation in relations:
        if not isinstance(relation, dict):
            errors.append("relation must be an object")
            continue
        relation_id = relation.get("id")
        if not isinstance(relation_id, str) or not relation_id or relation_id in relation_ids:
            errors.append("formal relation IDs must be non-empty and unique")
            continue
        relation_ids.add(relation_id)
        if relation.get("confirmation_status") != "accepted":
            errors.append(f"formal relation is not accepted: {relation_id}")
        relation_from = relation.get("from")
        relation_to = relation.get("to")
        if not isinstance(relation_from, str) or not isinstance(relation_to, str) or relation_from not in endpoints or relation_to not in endpoints:
            errors.append(f"relation references an unknown endpoint: {relation_id}")
        relation_type = relation.get("type")
        if relation_type not in RELATIONS and not valid_extension(relation_type):
            errors.append(f"invalid relation type: {relation_type}")

    coverage = index.get("coverage")
    if index.get("status") not in {"not-built", "ready", "stale"}:
        errors.append("index status must be not-built, ready, or stale")
    if not isinstance(coverage, dict):
        errors.append("index manifest must report coverage")
    else:
        for field in ("authorized_scope", "indexed_record_ids", "indexed_source_ids", "indexed_paths", "exclusions"):
            if not isinstance(coverage.get(field), list):
                errors.append(f"index coverage {field} must be a list")

    try:
        expected_view = build_project_map(project, board, store, sources)
        legacy_view = build_project_map(project, board, store, sources, legacy=True)
        pre_authority_view = dict(legacy_view)
        pre_authority_view.pop("authority", None)
        pre_authority_current_view = dict(expected_view)
        pre_authority_current_view.pop("authority", None)
        human_view_path = root / "views" / "project-map.md"
        legacy_without_human_view = not human_view_path.exists() and view in (pre_authority_view, pre_authority_current_view)
        legacy_with_human_view = view == legacy_view and human_view_path.exists()
        if view != expected_view and not legacy_without_human_view and not legacy_with_human_view:
            errors.append("views/project-map.json is stale or manually edited; regenerate it from formal data")
        if human_view_path.exists():
            expected_markdown = build_project_markdown(
                project, board, store, sources, legacy_view if legacy_with_human_view else expected_view,
                legacy=legacy_with_human_view,
            )
            if human_view_path.read_text(encoding="utf-8") != expected_markdown:
                errors.append("views/project-map.md is stale or manually edited; regenerate it from formal data")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill_root", type=Path)
    parser.add_argument("--allow-legacy", action="store_true")
    args = parser.parse_args()
    root = args.skill_root.expanduser().resolve()
    errors = validate(root, allow_legacy=args.allow_legacy)
    if errors:
        print(json.dumps({"valid": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    print(
        json.dumps(
            {
                "valid": True,
                "skill_root": str(root),
                "human_readable_view": (
                    "validated" if (root / "views" / "project-map.md").is_file()
                    else "missing-compatible-rebuildable"
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
