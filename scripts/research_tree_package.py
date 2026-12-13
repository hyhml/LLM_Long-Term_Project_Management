#!/usr/bin/env python3
"""Transfer accepted research, task assignments and task results between devices."""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.bootstrap.init_project import SKILL_RE, discovery_result, initialize
from modules.handoff.handoff import (
    MAX_ENTRIES, MAX_ENTRY_BYTES, MAX_TOTAL_BYTES, canonical_json, read_verified_payload, sha256_bytes, sha256_file,
)
from platform_support import publish_new, portable_name
from project_binding import require_binding
from project_transaction import empty_index, encoded, write_atomic
from render_project_views import load_object, render
from research_work import (
    assignment_status, check_task_identity, check_transfer_identity,
    TREE_SCHEMA, content_is, regular_file, report_digest, report_path, reports, task_id_for_workspace, write_new,
)
from modules.validation.validate_project import validate, validate_research_tree, validate_task_contract

FORMAT = "ltpm-research-tree"
SCHEMA = 1
SUFFIX = ".ltresearch"
TREE_MEMBER = "tree.json"
TASK_FORMAT = "ltpm-research-task"
TASK_MEMBER = "task.json"
TASK_REPORT = "report.md"
OBJECTIVE_FIELDS = (
    "objective_id", "objective_revision", "objective", "scope", "non_goals", "assumptions",
    "evidence_standard", "completion_standard",
)


def inventory(payload):
    entries = [{"path": name, "size": len(body), "sha256": sha256_bytes(body)}
               for name, body in sorted(payload.items())]
    if (len(entries) > MAX_ENTRIES or any(entry["size"] > MAX_ENTRY_BYTES for entry in entries)
            or sum(entry["size"] for entry in entries) > MAX_TOTAL_BYTES):
        raise ValueError("research tree package exceeds archive limits")
    return entries


def snapshot(root, *, include_bodies=True):
    binding = require_binding(root, write=False)
    errors = validate(root, allow_legacy=True, existing_task_ids=None)
    if errors:
        raise ValueError("project needs validation before export: " + "; ".join(errors))
    state = load_object(root / "state/project.json")
    store = load_object(root / "records/store.json")
    sources = load_object(root / "sources/registry.json")
    if any(value["project_revision"] != state["revision"] for value in (store, sources)):
        raise ValueError("project changed during export; preview again")
    tree = next((record for record in store["records"] if content_is(record, TREE_SCHEMA)), None)
    if tree is None:
        raise ValueError("project has no accepted research tree")
    archive = reports(store)
    content = tree["content"]
    labels = {item["id"]: item["title"] for item in store["records"]}
    labels.update({item["source_id"]: item["title"] for item in sources["sources"]})
    external = content.get("unavailable_evidence", {})
    portable_refs = {
        ref: labels.get(ref, external.get(ref, ref))
        for node in content["nodes"] for ref in node["evidence_refs"]
        if ref not in archive and ref != tree["id"]
    }
    tree["content"] = {**content, "workflow": "object-centered", "unavailable_evidence": portable_refs}
    portable_reports = []
    for record in archive.values():
        content = record["content"]
        origin = content.get("origin", {})
        if "returned_task" in origin:
            content = {**content, "origin": {key: value for key, value in origin.items() if key != "returned_task"}}
        portable_reports.append({**record, "content": content})
    data = {
        "project_id": state["project_id"], "revision": state["revision"],
        "project_name": state["project_name"], "skill_name": binding["skill_name"],
        "objective": {field: state["objective_contract"][field] for field in OBJECTIVE_FIELDS},
        "tree": tree, "reports": portable_reports,
    }
    cited = {ref for report in portable_reports for ref in report["content"].get("source_refs", [])}
    cited.update(ref for node in tree["content"]["nodes"] for ref in node["evidence_refs"])
    # Citation identities belong to the reports. Original bodies and device paths stay local.
    data["sources"] = [
        {key: source[key] for key in ("source_id", "title", "source_type", "confirmation_status", "access_scope",
                                     "doi", "url", "citation") if key in source}
        for source in sources["sources"] if source["source_id"] in cited
    ]
    # Local comparison needs report identities and verified digests, not a second
    # in-memory copy of all Markdown bodies. Validation above checks stored files.
    payload = {TREE_MEMBER: canonical_json(data)} if include_bodies else {}
    for report_id in (archive if include_bodies else ()):
        path = report_path(report_id)
        source = regular_file(root, path)
        if source.stat().st_size > MAX_ENTRY_BYTES:
            raise ValueError(f"report exceeds archive entry limit: {report_id}")
        body = source.read_bytes()
        if report_digest(body) != archive[report_id]["content"]["sha256"]:
            raise ValueError(f"report body changed during export: {report_id}")
        payload[path] = body
    if load_object(root / "state/project.json")["revision"] != state["revision"]:
        raise ValueError("project changed during export; preview again")
    return data, payload


def check_output(output, suffixes):
    if not portable_name(output.name) or output.suffix.lower() not in suffixes or output.exists() or not output.parent.is_dir():
        raise ValueError("choose a new ZIP file in an existing directory")


def export_plan(root, output):
    check_output(output, (".zip", SUFFIX))
    data, payload = snapshot(root)
    manifest = {
        "format": FORMAT, "schema_version": SCHEMA, "project_id": data["project_id"],
        "revision": data["revision"], "entries": inventory(payload),
    }
    preview = {
        **manifest,
        "destination": str(output), "project_name": data["project_name"],
        "research_tree": data["tree"]["title"],
        "report_titles": [record["title"] for record in data["reports"]],
        "references_to_locate": data["tree"]["content"]["unavailable_evidence"],
    }
    preview["preview_sha256"] = sha256_bytes(canonical_json(preview))
    return preview, manifest, payload


def export(root, output, approval):
    preview, manifest, payload = export_plan(root, output)
    return publish_zip(output, approval, preview, manifest, payload, verify)


def publish_zip(output, approval, preview, manifest, payload, verification):
    if preview["preview_sha256"] != approval:
        raise ValueError("the approved preview no longer matches the package")
    with tempfile.TemporaryDirectory(prefix=".ltpm-zip-", dir=output.parent) as temporary:
        path = Path(temporary) / "payload"
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", canonical_json(manifest))
            for name, body in sorted(payload.items()):
                archive.writestr(name, body)
        verification(path)
        publish_new(path, output)
    return {
        "exported": str(output), "format": manifest["format"], "project_id": manifest["project_id"],
        "revision": manifest["revision"],
    }


def source_member(name):
    if not portable_name(name):
        raise ValueError(f"invalid portable source filename: {name!r}")
    return "sources/" + name


def context_for(root):
    """Compare portable research, not device-local task board revisions or file paths."""
    data, _ = snapshot(root, include_bodies=False)
    shared = {key: data[key] for key in ("project_id", "objective", "tree", "reports")}
    return data, sha256_bytes(canonical_json(shared))


def assignment_data(root, task, data, contract_file):
    from read_context import read_context
    context = read_context(root, "task", task["id"])["task"]
    if not context["scheduling"] or context["scheduling"]["status"] not in ("pending", "active"):
        raise ValueError("only pending or active tasks can be assigned")
    contract = context["contract"]
    if contract_file:
        supplied = load_object(contract_file)
        if contract is not None and supplied != contract:
            raise ValueError("task contract differs from the confirmed contract")
        contract = supplied
    if not contract:
        raise ValueError("provide --contract with the agreed full task contract before dispatch")
    errors = validate_task_contract(contract)
    if errors:
        raise ValueError("; ".join(errors))
    tree, digest = context_for(root)
    data.update(stage="assignment", contract=contract, task_content=task["content"],
                tree_id=tree["tree"]["id"], context_sha256=digest,
                priority=context["scheduling"]["priority"])
    note = f"work/explorations/{task['id']}/task.md"
    if (root / note).exists():
        data["brief"] = regular_file(root, note).read_text(encoding="utf-8")


def check_assignment(data):
    if (data.get("stage") != "assignment" or not isinstance(data.get("contract"), dict)
            or validate_task_contract(data["contract"])):
        raise ValueError("missing or invalid assignment contract")
    if (not isinstance(data.get("task_content"), dict)
            or not isinstance(data.get("brief", ""), str)
            or not isinstance(data.get("tree_id"), str)
            or not re.fullmatch("[0-9a-f]{64}", str(data.get("context_sha256", "")))
            or data.get("priority") not in ("high", "low")
            or "assigned_from" in data or "assignment_package" in data):
        raise ValueError("invalid task assignment")


def assignment_ref(manifest, data, key):
    return {"project_id": manifest["project_id"], "task_id": data["task_id"],
            **({"task_uid": data["task_uid"]} if "task_uid" in data else {}),
            "package_id": key, "context_sha256": data["context_sha256"]}


def assignment_context(root, key, *, require_match=True):
    """Re-check the received content before staging, starting or resuming work."""
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("invalid assignment package ID")
    folder = f"work/received-assignments/{key}"
    manifest = load_object(regular_file(root, f"{folder}/manifest.json"))
    if sha256_bytes(canonical_json(manifest)) != key:
        raise ValueError("assignment manifest changed")
    if (manifest.get("format") != TASK_FORMAT or manifest.get("schema_version") != SCHEMA
            or sum(e["path"] == TASK_MEMBER for e in manifest["entries"]) != 1):
        raise ValueError("invalid received task manifest")
    inputs = []
    for entry in manifest["entries"]:
        name = entry["path"]
        if name != TASK_MEMBER:
            if name != source_member(name.removeprefix("sources/")):
                raise ValueError("unexpected input name")
            inputs.append(f"{folder}/{name}")
        path = regular_file(root, f"{folder}/{name}")
        if path.stat().st_size != entry["size"] or sha256_file(path) != entry["sha256"]:
            raise ValueError("received input changed: " + name)
    data = load_object(regular_file(root, f"{folder}/{TASK_MEMBER}"))
    check_assignment(data)
    check_transfer_identity(data)
    shared, digest = context_for(root)
    if manifest["project_id"] != shared["project_id"]:
        raise ValueError("received assignment belongs to another project")
    matches = data["tree_id"] == shared["tree"]["id"] and digest == data["context_sha256"]
    if require_match and not matches:
        raise ValueError("research context changed: review the tree and reports and request a fresh assignment")
    return {**data, "assignment": assignment_ref(manifest, data, key),
            "sender_revision": manifest["revision"], "inputs": inputs,
            "context_status": "matched" if matches else "needs-review",
            "objective": shared["objective"], "tree": shared["tree"],
            "reports": [{"id": r["id"], "title": r["title"], "path": report_path(r["id"]),
                         "nodes": r["content"]["nodes"]} for r in shared["reports"]]}


def stage_assignment(root, args):
    """Only populate a prepared candidate. The normal review allocates a new local UID."""
    from project_transaction import transaction_root, write_atomic, encoded
    binding = require_binding(root, write=True)
    operation = transaction_root(root, args.operation)
    plan = load_object(operation / "plan.json")
    if (plan["status"] != "prepared" or plan["project_id"] != binding["project_id"]
            or plan["base_revision"] != binding["project_revision"]):
        raise ValueError("prepare a current transaction before staging an assignment")
    context = assignment_context(root, args.received)
    candidate = operation / "candidate"
    store_path = regular_file(candidate, "records/store.json")
    board_path = regular_file(candidate, "state/task-board.json")
    store, board = load_object(store_path), load_object(board_path)
    local = task_id_for_workspace(args.task)
    if any(r["id"].casefold() == local.casefold() or
           r.get("assignment", {}).get("package_id") == args.received for r in store["records"]):
        raise ValueError("already staged or accepted, or local ID in use")
    if (root / "work/explorations" / local).exists():
        raise ValueError("existing local work folder, choose a different task ID")
    record = {"id": local, "kind": "task", "title": context["title"], "confirmation_status": "accepted",
              "content": context["task_content"], "assignment": context["assignment"]}
    check_task_identity(record, binding["project_id"])
    store["records"].append(record)
    board["tasks"][context["priority"]].append({"task_id": local, "status": "pending"})
    write_atomic(store_path, encoded(store))
    write_atomic(board_path, encoded(board))
    return {"staged": local, "review_required": True, "delegation": context}


def task_export_plan(root, output, task_id, sources, assigned_from=None, assigned_from_uid=None,
                     stage="result", contract_file=None):
    check_output(output, (".zip",))
    binding = require_binding(root, write=False)
    task_id = task_id_for_workspace(task_id)
    store = load_object(root / "records/store.json")
    task = next((item for item in store["records"] if item["id"] == task_id and item["kind"] == "task"), None)
    if task is None:
        raise ValueError("task packaging requires a confirmed local task")
    check_task_identity(task, binding["project_id"])
    data = {"task_id": task_id, "title": task["title"]}
    if "task_uid" in task:
        data["task_uid"] = task["task_uid"]
    if stage == "assignment":
        if assigned_from or assigned_from_uid:
            raise ValueError("assignment identity comes from the sending task")
        assignment_data(root, task, data, contract_file)
    elif contract_file:
        raise ValueError("--contract is for assignment only")
    elif "assignment" in task:
        ref = task["assignment"]
        if ((assigned_from is not None and assigned_from != ref["task_id"]) or
                (assigned_from_uid is not None and assigned_from_uid != ref.get("task_uid"))):
            raise ValueError("export conflicts with the confirmed task assignment")
        assigned_from, assigned_from_uid = ref["task_id"], ref.get("task_uid")
        if "package_id" in ref:
            data["assignment_package"] = ref["package_id"]
            data["context_sha256"] = ref["context_sha256"]
    if assigned_from is not None:
        data["assigned_from"] = assigned_from
    if assigned_from_uid is not None:
        data["assigned_from_uid"] = assigned_from_uid
    check_transfer_identity(data)
    inputs = {}
    if stage == "result":
        inputs[TASK_REPORT] = regular_file(root, f"work/explorations/{task_id}/report.md")
    selected = set()
    private = (Path(__file__).resolve().parents[1] / "private").resolve()
    for source in sources:
        name = source_member(source.name)
        if source.is_symlink() or not source.is_file() or name.casefold() in selected:
            raise ValueError(f"invalid or duplicate source file: {source}")
        resolved = source.resolve()
        if private in resolved.parents:
            raise ValueError("the manager's private machine files cannot be transferred")
        selected.add(name.casefold())
        inputs[name] = resolved
    sizes = [source.stat().st_size for source in inputs.values()]
    if any(size > MAX_ENTRY_BYTES for size in sizes) or sum(sizes) > MAX_TOTAL_BYTES:
        raise ValueError("task package exceeds archive limits")
    payload = {TASK_MEMBER: canonical_json(data), **{name: path.read_bytes() for name, path in inputs.items()}}
    if stage == "result":
        report_digest(payload[TASK_REPORT])
    if (store["project_revision"] != binding["project_revision"]
            or load_object(root / "state/project.json")["revision"] != binding["project_revision"]):
        raise ValueError("project changed during export; preview again")
    manifest = {
        "format": TASK_FORMAT, "schema_version": SCHEMA, "project_id": binding["project_id"],
        "revision": binding["project_revision"], "entries": inventory(payload),
    }
    preview = {**manifest, **data, "destination": str(output),
               "files": {name: str(path) for name, path in inputs.items()}}
    preview["preview_sha256"] = sha256_bytes(canonical_json(preview))
    return preview, manifest, payload


def verify_task(path):
    manifest, payload = read_verified_payload(path, TASK_FORMAT, SCHEMA)
    data = json.loads(payload[TASK_MEMBER])
    if not isinstance(data, dict):
        raise ValueError("task metadata must be an object")
    if type(manifest.get("revision")) is not int or manifest["revision"] < 0:
        raise ValueError("invalid task revision")
    check_transfer_identity(data)
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ValueError("task package needs a title")
    if data.get("stage") == "assignment":
        check_assignment(data)
        if TASK_REPORT in payload:
            raise ValueError("unexpected report in an assignment")
    elif data.get("stage", "result") == "result":
        report_digest(payload[TASK_REPORT])
        if "assignment_package" in data or "context_sha256" in data:
            if "assigned_from" not in data or not all(
                    isinstance(data.get(k), str) and re.fullmatch("[0-9a-f]{64}", data[k])
                    for k in ("assignment_package", "context_sha256")):
                raise ValueError("invalid result assignment reference")
    else:
        raise ValueError("unsupported task transfer stage")
    sources = set(payload) - {TASK_MEMBER, TASK_REPORT}
    if any(name != source_member(name.removeprefix("sources/")) for name in sources):
        raise ValueError("unexpected member in task ZIP")
    if len({name.casefold() for name in sources}) != len(sources):
        raise ValueError("duplicate portable source filenames")
    return manifest, data, payload


def receive_task(root, path):
    manifest, data, payload = verify_task(path)
    binding = require_binding(root, write=True)
    if manifest["project_id"] != binding["project_id"]:
        raise ValueError("task ZIP belongs to a different project")
    dispatch = data.get("stage") == "assignment"
    receipt = {**data, "project_id": manifest["project_id"], "sender_revision": manifest["revision"]}
    if dispatch or "context_sha256" in data:
        _, digest = context_for(root)
        receipt["context_status"] = "matched" if data["context_sha256"] == digest else "needs-review"
    if not dispatch:
        receipt["report_sha256"] = report_digest(payload[TASK_REPORT])
    return_id = sha256_bytes(canonical_json(manifest))
    folder = f"work/received-assignments/{return_id}" if dispatch else f"work/returned-tasks/{return_id}"
    target = root / folder
    # A changed local research tree must not change an earlier immutable receipt.
    files = {**payload, "receipt.json": canonical_json({k: v for k, v in receipt.items() if k != "context_status"})}
    if dispatch:
        files["manifest.json"] = canonical_json(manifest)
    if target.exists():
        if any(regular_file(root, f"{folder}/{name}").read_bytes() != body for name, body in files.items()):
            raise ValueError("received task folder already contains changed files")
    else:
        for parent in target.parents:
            if parent == root:
                break
            if parent.is_symlink():
                raise ValueError("symlink in received task destination")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".ltpm-receive-", dir=target.parent) as temporary:
            staging = Path(temporary)
            for name, body in files.items():
                write_new(staging, name, body)
            staging.rename(target)
    store = load_object(root / "records/store.json")
    if dispatch:
        return {**receipt, "received_assignment": return_id, "pending_directory": str(target),
                "inputs": sorted(set(payload) - {TASK_MEMBER}), "review_required": True}
    receipt["assignment_status"] = assignment_status(data, store)
    if receipt["assignment_status"] == "needs-review":
        receipt["assignment_notice"] = "Only a task number was supplied. Review the original assignment before linking."
    elif receipt["assignment_status"] == "mismatch":
        receipt["assignment_notice"] = "The assignment does not match a local task. Retained for review only."
    if "assigned_from" in data:
        # Retain the old number-exists field. Only a matched UID establishes a link.
        receipt["assignment_found"] = receipt["assignment_status"] != "mismatch" and any(
            record["kind"] == "task" and record["id"] == data["assigned_from"] for record in store["records"]
        )
    return {**receipt, "returned_task": return_id, "pending_directory": str(target),
            "receiver_revision": binding["project_revision"]}


def verify(path):
    manifest, payload = read_verified_payload(path, FORMAT, SCHEMA)
    data = json.loads(payload[TREE_MEMBER])
    if (not isinstance(data, dict) or data["project_id"] != manifest["project_id"]
            or data["revision"] != manifest["revision"] or type(data["revision"]) is not int
            or data["revision"] < 0):
        raise ValueError("invalid package identity or revision")
    if (not isinstance(data["project_id"], str) or not data["project_id"].startswith("proj-")
            or not portable_name(data["skill_name"]) or not SKILL_RE.fullmatch(data["skill_name"]) or len(data["skill_name"]) > 63):
        raise ValueError("invalid project or child skill name")
    if set(data["objective"]) != set(OBJECTIVE_FIELDS):
        raise ValueError("invalid portable objective contract")
    tree = data["tree"]
    archive = reports({"records": data["reports"]})
    if len(archive) != len(data["reports"]) or tree["id"] in archive:
        raise ValueError("invalid or duplicate report records")
    if not content_is(tree, TREE_SCHEMA) or tree.get("confirmation_status") != "accepted":
        raise ValueError("package requires one accepted research tree")
    source_ids = set()
    for source in data.get("sources", []):
        source_id = source.get("source_id")
        if (not isinstance(source_id, str) or not source_id or source_id in source_ids
                or source.get("confirmation_status") != "accepted"
                or any(not isinstance(source.get(key), str) or not source[key].strip()
                       for key in ("title", "source_type", "access_scope"))
                or "search_text_paths" in source):
            raise ValueError("invalid portable citation metadata")
        source_ids.add(source_id)
    errors, nodes = validate_research_tree(tree["content"], {tree["id"], *archive, *source_ids})
    if errors:
        raise ValueError("; ".join(errors))
    expected = {TREE_MEMBER}
    successors = set()
    for report_id, report in archive.items():
        name = report_path(report_id)
        expected.add(name)
        content = report["content"]
        if (report.get("confirmation_status") != "accepted" or not isinstance(content.get("nodes"), list)
                or not set(content["nodes"]) <= nodes or content["sha256"] != report_digest(payload[name])
                or not isinstance(content.get("source_refs", []), list)
                or not set(content.get("source_refs", [])) <= source_ids):
            raise ValueError(f"invalid report: {report_id}")
        previous = content.get("previous")
        if previous is not None:
            if previous not in archive or previous in successors:
                raise ValueError(f"invalid report version: {report_id}")
            successors.add(previous)
        seen = {report_id}
        while previous is not None:
            if previous in seen or previous not in archive:
                raise ValueError(f"invalid report history: {report_id}")
            seen.add(previous)
            previous = archive[previous]["content"].get("previous")
    if set(payload) != expected:
        raise ValueError("package must contain only the research tree and its archived reports")
    return manifest, data, payload


def restore(path, destination):
    manifest, data, payload = verify(path)
    if not destination.is_dir() or any(destination.iterdir()):
        raise ValueError("restore requires an empty destination directory")
    objective = data["objective"]
    with tempfile.TemporaryDirectory(prefix=".ltpm-restore-", dir=destination.parent) as temporary:
        staging = Path(temporary)
        args = argparse.Namespace(
            project_root=staging, skill_name=data["skill_name"], project_name=data["project_name"],
            goal=objective["objective"], scope=objective["scope"], non_goal=objective["non_goals"],
            assumption=objective["assumptions"], evidence_standard=objective["evidence_standard"],
            criterion=objective["completion_standard"], high_task=[], low_task=[],
        )
        created = initialize(args, project_id=data["project_id"])
        root = Path(created["created"])
        state = load_object(root / "state/project.json")
        revision = data["revision"]
        state.update(revision=revision, objective_contract=objective, research_restored_from_revision=revision)
        write_atomic(root / "state/project.json", encoded(state))
        for name in ("state/task-board.json", "records/store.json", "sources/registry.json"):
            part = load_object(root / name)
            part["project_revision"] = revision
            if name == "records/store.json":
                part["records"] = [data["tree"], *data["reports"]]
            elif name == "sources/registry.json":
                part["sources"] = data.get("sources", [])
            write_atomic(root / name, encoded(part))
        write_atomic(root / "index/manifest.json", encoded(empty_index(data["project_id"], revision)))
        for name, body in payload.items():
            if name != TREE_MEMBER:
                write_new(root, name, body)
        render(root)
        from render_project_page import render as render_project_page
        render_project_page(root)
        errors = validate(root)
        if errors:
            raise ValueError("restored project is invalid: " + "; ".join(errors))
        write_new(root, "packages/archive/receipts/research-tree-restore.json", canonical_json(manifest))
        entries = destination / ".agents"
        entries.mkdir()
        try:
            (staging / ".agents/skills").rename(entries / "skills")
        except OSError:
            entries.rmdir()
            raise
    return {
        "restored": str(entries / "skills" / data["skill_name"]),
        "project_id": data["project_id"], "revision": revision,
        "discovery": discovery_result(destination, data["skill_name"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("preview", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("--project-skill", required=True, type=Path)
        sub.add_argument("--output", required=True, type=Path)
        if command == "export":
            sub.add_argument("--approved-preview-sha256", required=True)
    for command in ("preview-task", "export-task"):
        sub = commands.add_parser(command)
        sub.add_argument("--project-skill", required=True, type=Path)
        sub.add_argument("--task", required=True)
        sub.add_argument("--stage", choices=("assignment", "result"), default="result")
        sub.add_argument("--contract", type=Path, help="confirmed JSON contract for an assignment")
        sub.add_argument("--assigned-from", metavar="A_TASK_ID", help="original task ID if assigned by the receiving device")
        sub.add_argument("--assigned-from-uid", help="original task UID from the approved assignment brief")
        sub.add_argument("--source", type=Path, action="append", default=[])
        sub.add_argument("--output", required=True, type=Path)
        if command == "export-task":
            sub.add_argument("--approved-preview-sha256", required=True)
    stage = commands.add_parser("stage-assignment")
    stage.add_argument("--project-skill", required=True, type=Path)
    stage.add_argument("--operation", required=True)
    stage.add_argument("--received", required=True)
    stage.add_argument("--task", required=True, help="unused local task ID")
    receiver = commands.add_parser("receive-task")
    receiver.add_argument("package", type=Path)
    receiver.add_argument("--project-skill", required=True, type=Path)
    for command in ("verify", "restore", "compare"):
        sub = commands.add_parser(command)
        sub.add_argument("package", type=Path)
        if command == "restore":
            sub.add_argument("--destination", required=True, type=Path)
        if command == "compare":
            sub.add_argument("--project-skill", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "preview":
            result, _, _ = export_plan(args.project_skill.resolve(), args.output.resolve())
        elif args.command == "export":
            result = export(args.project_skill.resolve(), args.output.resolve(), args.approved_preview_sha256)
        elif args.command in ("preview-task", "export-task"):
            output = args.output.resolve()
            preview, manifest, payload = task_export_plan(
                args.project_skill.resolve(), output, args.task, args.source, args.assigned_from, args.assigned_from_uid,
                args.stage, args.contract
            )
            result = preview if args.command == "preview-task" else publish_zip(
                output, args.approved_preview_sha256, preview, manifest, payload, verify_task
            )
        elif args.command == "stage-assignment":
            result = stage_assignment(args.project_skill.resolve(), args)
        elif args.command == "receive-task":
            from render_project_page import refresh_if_present
            result = receive_task(args.project_skill.resolve(), args.package)
            result["project_page"] = refresh_if_present(args.project_skill.resolve())
        elif args.command == "restore":
            result = restore(args.package, args.destination.resolve())
        else:
            result, data, payload = verify(args.package)
            result["verified"] = True
            if args.command == "compare":
                local, _ = snapshot(args.project_skill.resolve())
                if local["project_id"] != data["project_id"]:
                    raise ValueError("package and local project have different identities")
                result["local_revision"] = local["revision"]
                result["same_research_tree"] = all(local[key] == data[key] for key in ("tree", "reports"))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
