#!/usr/bin/env python3
"""Create pending research work and stage report artifacts for formal review."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from pathlib import Path

from platform_support import portable_name

TREE_SCHEMA = "ltpm-research-content-tree/v1"
REPORT_SCHEMA = "ltpm-research-report/v1"
REPORT_DIR = "records/materials/reports"
SAFE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")


def is_safe_id(value):
    return isinstance(value, str) and SAFE_ID.fullmatch(value) is not None and portable_name(value)


def safe_id(value):
    if not is_safe_id(value):
        raise ValueError(f"invalid local identifier: {value!r}")
    return value


def task_id_for_workspace(value):
    if not is_safe_id(value):
        raise ValueError(
            f"invalid task ID {value!r} for a workspace. Use 1-128 ASCII letters, digits, '-' or '_', "
            "starting with a letter or digit, e.g. task-001. Keep descriptive text in the title."
        )
    return value


def new_task_uid():
    return str(uuid.uuid4())


def check_task_uid(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", value):
        raise ValueError("task_uid must be a canonical UUID v4")
    return value


def check_task_identity(task, project_id):
    """Older tasks may have no UID. A delegation always refers to the sender's task."""
    if "task_uid" in task:
        check_task_uid(task["task_uid"])
    if "assignment" not in task:
        return
    ref = task["assignment"]
    if not isinstance(ref, dict) or ref.get("project_id") != project_id:
        raise ValueError("assignment belongs to a different project")
    task_id_for_workspace(ref.get("task_id"))
    if "package_id" in ref and not all(isinstance(ref.get(k), str) and re.fullmatch("[0-9a-f]{64}", ref[k])
                                       for k in ("package_id", "context_sha256")):
        raise ValueError("invalid assignment identity")
    if "task_uid" in ref and check_task_uid(ref["task_uid"]) == task.get("task_uid"):
        raise ValueError("a local execution and its assignment must have distinct task_uid values")


def check_transfer_identity(data):
    task_id_for_workspace(data.get("task_id"))
    if "task_uid" in data:
        check_task_uid(data["task_uid"])
    if "assigned_from" in data:
        task_id_for_workspace(data["assigned_from"])
    if "assigned_from_uid" in data:
        if "assigned_from" not in data:
            raise ValueError("assigned_from_uid requires assigned_from")
        if check_task_uid(data["assigned_from_uid"]) == data.get("task_uid"):
            raise ValueError("assignment and execution must have distinct task_uid values")


def assignment_status(data, store):
    """A returned task's own number belongs to the sending workspace only."""
    check_transfer_identity(data)
    if "assigned_from" not in data:
        return "independent"
    if "assigned_from_uid" not in data:
        return "needs-review"
    matches = [r for r in store["records"]
               if r["kind"] == "task" and r.get("task_uid") == data["assigned_from_uid"]]
    return "matched" if len(matches) == 1 and matches[0]["id"] == data["assigned_from"] else "mismatch"


def content_is(record, schema):
    return (
        record.get("kind") == "artifact"
        and isinstance(record.get("content"), dict)
        and record["content"].get("schema") == schema
    )


def reports(store):
    return {item["id"]: item for item in store["records"] if content_is(item, REPORT_SCHEMA)}


def report_path(report_id):
    return f"{REPORT_DIR}/{safe_id(report_id)}.md"


def regular_file(root, relative):
    path = root / relative
    for component in (path, *path.parents):
        if component == root:
            break
        if component.is_symlink():
            raise ValueError(f"symlink in file path: {relative}")
    if not path.is_file():
        raise ValueError(f"missing regular file: {relative}")
    return path


def report_digest(body):
    if not body.decode("utf-8").strip():
        raise ValueError("report must be nonempty UTF-8 Markdown")
    return hashlib.sha256(body).hexdigest()


def write_new(root, relative, body):
    path = root / relative
    for component in (path, *path.parents):
        if component == root:
            break
        if component.is_symlink():
            raise ValueError(f"symlink in output path: {relative}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(body)
    return path


def delegation_context(root, task, *, require_match=True):
    ref = task.get("assignment", {})
    if "package_id" not in ref:
        return None
    from research_tree_package import assignment_context
    context = assignment_context(root, ref["package_id"], require_match=require_match)
    if context["assignment"] != ref:
        raise ValueError("task assignment differs from the received package")
    return context


def start_task(root, task_id):
    task_id = task_id_for_workspace(task_id)
    state = json.loads((root / "state/project.json").read_text(encoding="utf-8"))
    board = json.loads((root / "state/task-board.json").read_text(encoding="utf-8"))
    store = json.loads((root / "records/store.json").read_text(encoding="utf-8"))
    task = next((item for item in store["records"] if item["id"] == task_id and item["kind"] == "task"), None)
    if not task:
        raise ValueError("task must first be confirmed on the project task board")
    statuses = [entry["status"] for items in board["tasks"].values() for entry in items if entry["task_id"] == task_id]
    if statuses != ["pending"] and statuses != ["active"]:
        raise ValueError("task must be pending or active")
    folder = f"work/explorations/{task_id}"
    title = task["title"].replace("\n", " ")
    nodes = ", ".join(ref["node_id"] for ref in task["content"].get("research_tree_refs", []))
    contract = state["current_focus"].get("task_contract") if state["current_focus"].get("active_task_id") == task_id else None
    body = f"# {title}\n\nTask: {task_id}\nProject revision: {state['revision']}\nResearch nodes: {nodes}\n"
    context = delegation_context(root, task)
    if context:
        if contract and contract != context["contract"]:
            raise ValueError("local and assigned contracts differ; review the full task before execution")
        contract = context["contract"]
        body += "\nOriginal task: " + context["task_id"] + "\n" + context.get("brief", "")
        body += "\nReceived inputs (relative to project skill):\n" + "\n".join(context["inputs"]) + "\n"
    if contract:
        body += "\nConfirmed task contract\n\n```json\n" + json.dumps(contract, ensure_ascii=False, indent=2) + "\n```\n"
    else:
        body += "\nRecord the confirmed scope, expected result and acceptance conditions before execution.\n"
    try:
        path = write_new(root, f"{folder}/task.md", body.encode("utf-8"))
        created = True
    except FileExistsError:
        path = regular_file(root, f"{folder}/task.md")
        created = False
    return {"task": str(path), "report": str(root / folder / "report.md"), "created": created}


def save_discussion(root, discussion_id, source, nodes=(), title=None):
    body = source.read_bytes()
    report_digest(body)
    path = write_new(root, f"work/discussions/{safe_id(discussion_id)}.md", body)
    try:
        from research_review import register_discussion
        register_discussion(root, discussion_id, nodes, title)
    except Exception:
        path.unlink()
        raise
    return {"pending_discussion": str(path)}


def stage_report(root, args):
    from project_transaction import read_json, transaction_root, write_atomic, encoded

    operation = transaction_root(root, args.operation)
    plan = read_json(operation / "plan.json")
    live = read_json(root / "state/project.json")
    if plan.get("status") != "prepared" or plan["project_id"] != live["project_id"] or plan["base_revision"] != live["revision"]:
        raise ValueError("prepare a current transaction before staging a report")
    candidate = operation / "candidate"
    store_path = candidate / "records/store.json"
    store = read_json(store_path)
    report_id = safe_id(args.report_id)
    title = args.title.strip()
    if not title or any(item["id"] == report_id for item in store["records"]):
        raise ValueError("report needs a title and an unused report record ID")
    trees = [item for item in store["records"] if content_is(item, TREE_SCHEMA)]
    if len(trees) != 1:
        raise ValueError("confirm a research tree before archiving reports")
    node_ids = set(args.node)
    if not node_ids <= {item["node_id"] for item in trees[0]["content"]["nodes"]}:
        raise ValueError("a report references unknown research nodes")
    receipt = None
    if args.returned_task:
        returned = safe_id(args.returned_task)
        folder = f"work/returned-tasks/{returned}"
        receipt = read_json(regular_file(root, f"{folder}/receipt.json"))
        if receipt["project_id"] != live["project_id"]:
            raise ValueError("received report belongs to a different project")
        source = f"{folder}/report.md"
        task_data = read_json(regular_file(root, f"{folder}/task.json"))
        fields = ("task_id", "task_uid", "assigned_from", "assigned_from_uid", "assignment_package", "context_sha256")
        origin = {key: receipt[key] for key in fields if key in receipt}
        if origin != {key: task_data[key] for key in fields if key in task_data}:
            raise ValueError("returned task identity differs from the received task")
        origin["returned_task"] = returned
        status = assignment_status(origin, store)
        if status == "mismatch":
            raise ValueError("assignment does not match the receiving task. Keep the return for review.")
        origin["assignment_status"] = status
    elif args.task:
        task_id = task_id_for_workspace(args.task)
        task = next((item for item in store["records"] if item["id"] == task_id and item["kind"] == "task"), None)
        if not task:
            raise ValueError("report source must be a confirmed project task")
        source = f"work/explorations/{task_id}/report.md"
        origin = {"task_id": task_id}
        if "task_uid" in task:
            origin["task_uid"] = task["task_uid"]
    else:
        discussion_id = safe_id(args.discussion)
        source = f"work/discussions/{discussion_id}.md"
        origin = {"discussion_id": discussion_id}
    body = regular_file(root, source).read_bytes()
    digest = report_digest(body)
    if receipt and receipt["report_sha256"] != digest:
        raise ValueError("received report no longer matches the verified task ZIP")
    report_file = report_path(report_id)
    archived = reports(store)
    if args.previous and (
        args.previous not in archived or any(item["content"].get("previous") == args.previous for item in archived.values())
    ):
        raise ValueError("previous report must be the latest archived version")
    content = {
        "schema": REPORT_SCHEMA, "sha256": digest, "nodes": sorted(node_ids),
        "origin": origin,
    }
    source_refs = sorted(set(args.source_ref))
    registry = read_json(candidate / "sources/registry.json")
    if not set(source_refs) <= {item["source_id"] for item in registry["sources"]}:
        raise ValueError("report references unknown registered sources")
    if source_refs:
        content["source_refs"] = source_refs
    if args.previous:
        content["previous"] = args.previous
    store["records"].append({
        "id": report_id, "kind": "artifact", "title": title,
        "confirmation_status": "accepted", "content": content,
    })
    target = write_new(candidate, report_file, body)
    try:
        write_atomic(store_path, encoded(store))
    except Exception:
        target.unlink()
        raise
    return {
        "staged_report": str(target),
        "sha256": digest,
        "decision": {"operation": "archive-report", "target": f"records/store.json#{report_id}", "sha256": digest},
    }


def main():
    from project_binding import require_binding

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-skill", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    task = commands.add_parser("start-task")
    task.add_argument("task_id")
    discussion = commands.add_parser("save-discussion")
    discussion.add_argument("discussion_id")
    discussion.add_argument("source", type=Path)
    stage = commands.add_parser("stage-report")
    stage.add_argument("--operation", required=True)
    stage.add_argument("--report-id", required=True)
    stage.add_argument("--title", required=True)
    stage.add_argument("--node", action="append", default=[])
    stage.add_argument("--previous")
    stage.add_argument("--source-ref", action="append", default=[])
    source = stage.add_mutually_exclusive_group(required=True)
    source.add_argument("--task")
    source.add_argument("--discussion")
    source.add_argument("--returned-task")
    discussion.add_argument("--node", action="append", default=[])
    discussion.add_argument("--title")
    registration = commands.add_parser("register-discussion")
    registration.add_argument("discussion_id")
    registration.add_argument("--node", action="append", default=[])
    registration.add_argument("--title")
    review = commands.add_parser("prepare-review")
    review.add_argument("--review-id", required=True)
    review.add_argument("--discussion", action="append", default=[])
    review.add_argument("--node", action="append", default=[])
    review.add_argument("--report", action="append", default=[])
    record = commands.add_parser("stage-review")
    record.add_argument("--review-id", required=True)
    record.add_argument("--record-id", required=True)
    record.add_argument("--title", required=True)
    record.add_argument("--operation", required=True)
    record.add_argument("--discussion", action="append", default=[])
    commands.add_parser("list-discussions")
    commands.add_parser("review-commentary")
    args = parser.parse_args()
    root = args.project_skill.expanduser().resolve()
    try:
        require_binding(root, write=True)
        if args.command == "start-task":
            result = start_task(root, args.task_id)
        elif args.command == "save-discussion":
            result = save_discussion(root, args.discussion_id, args.source, args.node, args.title)
        elif args.command == "register-discussion":
            from research_review import register_discussion
            result = register_discussion(root, args.discussion_id, args.node, args.title)
        elif args.command == "list-discussions":
            from research_catalog import build_catalog
            result = {"discussions": build_catalog(root)["discussions"]}
        elif args.command == "prepare-review":
            from research_review import prepare_review
            result = prepare_review(root, args)
        elif args.command == "stage-review":
            from research_review import stage_review
            result = stage_review(root, args)
        elif args.command == "review-commentary":
            from research_review import acknowledge_commentary
            result = acknowledge_commentary(root)
        else:
            result = stage_report(root, args)
        if args.command in {"start-task", "save-discussion", "register-discussion", "review-commentary"}:
            from render_project_page import refresh_if_present
            result["project_page"] = refresh_if_present(root)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
