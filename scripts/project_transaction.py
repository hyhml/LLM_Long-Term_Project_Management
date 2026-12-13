#!/usr/bin/env python3
"""Prepare and commit user-approved project changes through one revision protocol."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from platform_support import exclusive_lock, replace_file
from project_binding import require_binding
from research_work import TREE_SCHEMA, content_is, new_task_uid, regular_file, report_path, reports
from render_project_views import render as render_project_views
from validate_project import validate as validate_project
import transaction_review as review


OPERATION_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
AUTHORITATIVE_FILES = review.FILES
SUPPORT_FILES = (
    "SKILL.md",
    "agents/openai.yaml",
    "project-instructions.md",
    "framework/instance.json",
    "views/project-map.json",
    "views/project-map.md",
    "index/manifest.json",
)
CANDIDATE_FILES = AUTHORITATIVE_FILES + (
    "views/project-map.json",
    "views/project-map.md",
    "index/manifest.json",
)
CLEANUP_PREVIEW_SCHEMA = "ltpm-transaction-cleanup-preview/v1"
CLEANUP_RECEIPT_SCHEMA = "ltpm-transaction-cleanup-receipt/v1"


class TransactionError(ValueError):
    pass


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TransactionError(f"expected JSON object: {path}")
    return value


def encoded(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".transaction-", delete=False) as temporary:
        temporary.write(data)
        temporary_path = Path(temporary.name)
    try:
        replace_file(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise TransactionError(f"candidate cleanup refuses symlink: {path.relative_to(root)}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise TransactionError(f"candidate cleanup refuses non-file entry: {path.relative_to(root)}")
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        data = path.read_bytes()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def transaction_root(skill_root: Path, operation_id: str) -> Path:
    if not OPERATION_RE.fullmatch(operation_id) or len(operation_id) > 80:
        raise TransactionError("operation ID must be <=80 lowercase letters, digits, and single hyphens")
    return skill_root / "work" / "transactions" / operation_id


def existing_task_ids(store: dict) -> frozenset[str]:
    """Only a live task can retain its historical ID across an unrelated transaction."""
    records = store.get("records")
    if not isinstance(records, list):
        return frozenset()
    return frozenset(record["id"] for record in records
                     if isinstance(record, dict) and record.get("kind") == "task"
                     and isinstance(record.get("id"), str))


def prepare(skill_root: Path, operation_id: str, revises: str | None = None) -> dict:
    binding = require_binding(skill_root, write=True)
    source_store = read_json(skill_root / "records/store.json")
    errors = validate_project(skill_root, existing_task_ids=existing_task_ids(source_store))
    if errors:
        raise TransactionError(f"live project is invalid: {'; '.join(errors)}")
    root = transaction_root(skill_root, operation_id)
    if root.exists():
        raise TransactionError(f"transaction already exists: {root}")
    if revises and not review.history(transaction_root(skill_root, revises))["rounds"]:
        raise TransactionError("no previous proposal to revise")
    candidate = root / "candidate"
    from tool_assets import body_paths
    archive = reports(source_store)
    for relative in CANDIDATE_FILES + tuple(map(report_path, archive)) + body_paths(source_store):
        source = skill_root / relative
        if relative == "views/project-map.md" and not source.exists():
            continue
        destination = candidate / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    project = read_json(skill_root / "state" / "project.json")
    plan = {
        "schema": "ltpm-transaction-plan/v1",
        "operation_id": operation_id,
        "project_id": project["project_id"],
        "base_revision": project["revision"],
        "status": "prepared",
        "prepared_at": now(),
        "candidate": "candidate/",
        "revises": revises,
    }
    write_atomic(root / "plan.json", encoded(plan))
    return {
        "prepared": str(root),
        "candidate": str(candidate),
        "project_id": binding["project_id"],
        "base_revision": project["revision"],
    }


def validate_candidate(skill_root: Path, candidate: Path, prior_tasks: frozenset[str]) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="ltpm-transaction-validation-") as temporary_text:
        validation_root = Path(temporary_text) / "candidate"
        from tool_assets import body_paths
        source_store = read_json(candidate / "records/store.json")
        archive = reports(source_store)
        for relative in CANDIDATE_FILES + tuple(map(report_path, archive)) + body_paths(source_store):
            source = candidate / relative
            if relative not in CANDIDATE_FILES:
                source = regular_file(candidate, relative)
            if relative == "views/project-map.md" and not source.exists():
                continue
            destination = validation_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        for relative in SUPPORT_FILES:
            if relative in CANDIDATE_FILES:
                continue
            source = skill_root / relative
            destination = validation_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        return validate_project(validation_root, existing_task_ids=prior_tasks)


def cleanup_preview(skill_root: Path) -> dict:
    binding = require_binding(skill_root, write=True)
    project = read_json(skill_root / "state" / "project.json")
    transactions = skill_root / "work" / "transactions"
    eligible: list[dict] = []
    excluded: list[dict] = []
    for root in sorted(transactions.iterdir() if transactions.is_dir() else [], key=lambda path: path.name):
        if root.is_symlink() or not root.is_dir() or not OPERATION_RE.fullmatch(root.name):
            excluded.append({"operation_id": root.name, "reason": "unsafe-or-invalid-transaction-root"})
            continue
        candidate = root / "candidate"
        if not candidate.exists():
            continue
        reason: str | None = None
        try:
            plan = read_json(root / "plan.json")
            expected_receipt = Path("packages") / "archive" / "receipts" / f"{root.name}.json"
            if candidate.is_symlink() or not candidate.is_dir():
                reason = "candidate-is-not-a-regular-directory"
            elif plan.get("operation_id") != root.name or plan.get("project_id") != project.get("project_id"):
                reason = "plan-identity-mismatch"
            elif plan.get("status") != "committed":
                reason = "transaction-is-not-committed"
            elif plan.get("retained_for_review"):
                reason = "contains-retained-proposals"
            elif plan.get("receipt") not in (expected_receipt.as_posix(), expected_receipt.as_posix().replace("/", "\\")):
                reason = "plan-receipt-path-mismatch"
            else:
                receipt = read_json(skill_root / expected_receipt)
                if (
                    receipt.get("schema") != "ltpm-transaction-receipt/v1"
                    or receipt.get("operation_id") != root.name
                    or receipt.get("project_id") != project.get("project_id")
                    or receipt.get("base_revision") != plan.get("base_revision")
                    or receipt.get("new_revision") != plan.get("new_revision")
                    or receipt.get("validation") != "passed"
                ):
                    reason = "receipt-does-not-prove-committed-candidate"
            if reason is None:
                eligible.append(
                    {
                        "operation_id": root.name,
                        "candidate": candidate.relative_to(skill_root).as_posix(),
                        "candidate_tree_sha256": tree_sha256(candidate),
                        "receipt": expected_receipt.as_posix(),
                    }
                )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            reason = f"invalid-transaction-evidence: {exc}"
        if reason is not None:
            excluded.append({"operation_id": root.name, "reason": reason})
    preview = {
        "schema": CLEANUP_PREVIEW_SCHEMA,
        "project_id": binding["project_id"],
        "project_revision": project["revision"],
        "eligible": eligible,
        "excluded": excluded,
    }
    preview["preview_sha256"] = sha256(canonical(preview))
    return preview


def cleanup_committed(skill_root: Path, approved_preview_sha256: str) -> dict:
    preview = cleanup_preview(skill_root)
    if preview["preview_sha256"] != approved_preview_sha256:
        raise TransactionError("approved cleanup preview does not match current cleanup scope")
    if not preview["eligible"]:
        raise TransactionError("cleanup preview contains no eligible committed candidates")
    receipt_path = (
        skill_root
        / "packages"
        / "archive"
        / "receipts"
        / f"candidate-cleanup-{approved_preview_sha256[:12]}.json"
    )
    if receipt_path.exists():
        raise TransactionError(f"cleanup receipt already exists: {receipt_path}")
    cleaned: list[str] = []
    failed: list[dict[str, str]] = []
    for item in preview["eligible"]:
        candidate = skill_root / item["candidate"]
        try:
            shutil.rmtree(candidate)
            cleaned.append(item["operation_id"])
        except OSError as exc:
            failed.append({"operation_id": item["operation_id"], "error": str(exc)})
            break
    receipt = {
        "schema": CLEANUP_RECEIPT_SCHEMA,
        "project_id": preview["project_id"],
        "project_revision_before": preview["project_revision"],
        "project_revision_after": read_json(skill_root / "state" / "project.json")["revision"],
        "preview_sha256": approved_preview_sha256,
        "cleaned_operations": cleaned,
        "failed": failed,
        "created_at": now(),
        "validation": "passed" if not failed else "partial",
    }
    write_atomic(receipt_path, encoded(receipt))
    if failed:
        raise TransactionError(f"candidate cleanup was partial; see receipt: {receipt_path}")
    return {
        "cleanup": "completed",
        "project_id": preview["project_id"],
        "project_revision": preview["project_revision"],
        "cleaned_operations": cleaned,
        "receipt": str(receipt_path),
    }


def load_decisions(path: Path) -> dict:
    value = review.load(path)
    decisions = value.get("decisions")
    if not isinstance(decisions, list) or not decisions:
        raise TransactionError("decision ledger must contain a non-empty decisions list")
    change_ids: set[str] = set()
    for item in decisions:
        if not isinstance(item, dict):
            raise TransactionError("every decision must be an object")
        missing = {"change_id", "decision", "reason"} - set(item)
        if missing:
            raise TransactionError(f"decision is missing fields: {', '.join(sorted(missing))}")
        change_id = item.get("change_id")
        if not isinstance(change_id, str) or not change_id or change_id in change_ids:
            raise TransactionError("decision change_id values must be non-empty and unique")
        change_ids.add(change_id)
        if item.get("decision") not in review.CHOICES or not isinstance(item["reason"], str):
            raise TransactionError(f"invalid decision for {change_id}")
    return value


def empty_index(project_id: str, revision: int) -> dict:
    return {
        "schema": "ltpm-index-manifest/v1",
        "project_id": project_id,
        "status": "stale",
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
                {"scope": "project revision", "reason": f"index not rebuilt for revision {revision}"},
                {"scope": "registered source contents", "reason": "not indexed or authorized"},
                {"scope": "work/", "reason": "pending material is outside formal knowledge"},
            ],
        },
    }


def objective_change_is_authorized(live: dict, candidate: dict, decisions: list[dict]) -> None:
    old = live.get("objective_contract", {})
    new = candidate.get("objective_contract", {})
    if old.get("objective_id") != new.get("objective_id"):
        raise TransactionError("objective_id is stable; create a related node or a new project instead")
    if old == new:
        return
    authorized = any(
        item["decision"] in {"accepted", "accepted-with-modification"}
        and item["operation"] == "revise-objective"
        and item["target"] == "state/project.json#objective_contract"
        for item in decisions
    )
    if not authorized:
        raise TransactionError("objective contract changed without an accepted revise-objective decision")
    if new.get("objective_revision") != old.get("objective_revision", 0) + 1:
        raise TransactionError("an accepted objective revision must increment objective_revision exactly once")


def commit(skill_root: Path, operation_id: str, decisions_path: Path) -> dict:
    require_binding(skill_root, write=True)
    lock_path = skill_root / "work/transactions/.commit.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(lock_path):
        return commit_locked(skill_root, operation_id, decisions_path)


def review_research_edits(skill_root, candidate, decisions):
    from research_catalog import REVIEW_SCHEMA, digest_object
    from research_review import validate_context
    live = read_json(skill_root / "records/store.json")
    draft = read_json(candidate / "records/store.json")
    accepted = {
        (item["operation"], item["target"])
        for item in decisions if item["decision"] in {"accepted", "accepted-with-modification"}
    }
    def review_records(store):
        return {item["id"]: item for item in store["records"]
                if item.get("kind") == "review" and isinstance(item.get("content"), dict)
                and item["content"].get("schema") == REVIEW_SCHEMA}

    old_reviews, new_reviews = review_records(live), review_records(draft)
    if any(new_reviews.get(key) != value for key, value in old_reviews.items()):
        raise TransactionError("accepted research reviews are immutable")
    for key in new_reviews.keys() - old_reviews.keys():
        content = new_reviews[key]["content"]
        if not any(item["operation"] == "record-review" and item["target"] == f"records/store.json#{key}"
                   and item["decision"] in {"accepted", "accepted-with-modification"}
                   and item.get("sha256") == digest_object(content) for item in decisions):
            raise TransactionError("research review requires an accepted decision matching its digest")
        try:
            validate_context(skill_root, content["context"])
            selected = {(item["id"], item["sha256"]) for item in content["context"]["discussions"]}
            if (not content["proposal"].strip() or any(
                    (item["id"], item["sha256"]) not in selected for item in content["discussions"])):
                raise ValueError("invalid review proposal or accepted discussion selection")
        except (KeyError, TypeError, ValueError) as error:
            raise TransactionError(f"invalid research review: {error}") from error
    live_reports = reports(live)
    draft_reports = reports(draft)
    if any(draft_reports.get(key) != value for key, value in live_reports.items()):
        raise TransactionError("archived report versions are immutable")
    for report_id in live_reports:
        relative = report_path(report_id)
        if regular_file(candidate, relative).read_bytes() != regular_file(skill_root, relative).read_bytes():
            raise TransactionError(f"archived report body changed: {report_id}")
    new_reports = draft_reports.keys() - live_reports.keys()
    for report_id in new_reports:
        target = f"records/store.json#{report_id}"
        digest = draft_reports[report_id]["content"].get("sha256")
        if not any(item["operation"] == "archive-report" and item["target"] == target
                   and item["decision"] in {"accepted", "accepted-with-modification"}
                   and item.get("sha256") == digest for item in decisions):
            raise TransactionError(f"report requires an accepted archive decision matching its digest: {report_id}")
    before = {item["id"]: item for item in live["records"] if content_is(item, TREE_SCHEMA)}
    after = {item["id"]: item for item in draft["records"] if content_is(item, TREE_SCHEMA)}
    for tree_id in before.keys() | after.keys():
        if before.get(tree_id) != after.get(tree_id):
            operation = "update-record" if tree_id in before else "add-record"
            if tree_id not in after:
                operation = "remove-record"
            if (operation, f"records/store.json#{tree_id}") not in accepted:
                raise TransactionError(f"tree change requires a separate accepted decision: {tree_id}")
    return [report_path(report_id) for report_id in sorted(new_reports)]


def proposed_inputs(skill_root, operation_id):
    root = transaction_root(skill_root, operation_id)
    plan = read_json(root / "plan.json")
    if plan["operation_id"] != operation_id or plan["status"] != "prepared":
        raise TransactionError("review requires a prepared transaction")
    live = review.documents(skill_root)
    live_project = live[review.PROJECT]
    base_revision = plan.get("base_revision")
    if live_project.get("revision") != base_revision:
        raise TransactionError("stale transaction: live revision no longer matches base_revision")
    draft = review.documents(root / "candidate")
    candidate_project = draft[review.PROJECT]
    if plan.get("project_id") != live_project.get("project_id") or candidate_project.get("project_id") != live_project.get("project_id"):
        raise TransactionError("transaction project_id does not match the live project")
    if candidate_project.get("revision") != base_revision:
        raise TransactionError("candidate revision must remain at base_revision until commit")
    return root, plan, live, draft


def preview(skill_root, operation_id, previous=None):
    require_binding(skill_root, write=True)
    ledger = load_decisions(previous.expanduser()) if previous else None
    return review.preview(*proposed_inputs(skill_root, operation_id), previous=ledger)


def commit_locked(skill_root: Path, operation_id: str, decisions_path: Path) -> dict:
    binding = require_binding(skill_root, write=True)
    root, plan, live, draft = proposed_inputs(skill_root, operation_id)
    receipt_path = skill_root / "packages" / "archive" / "receipts" / f"{operation_id}.json"
    if receipt_path.exists():
        raise TransactionError(f"receipt already exists: {receipt_path}")
    ledger = load_decisions(decisions_path)
    if not ledger.get("preview_sha256"):
        if not any(item["decision"] in review.ACCEPT for item in ledger["decisions"]):
            raise TransactionError("nothing was accepted; use preview to preserve the review")
        objective_change_is_authorized(live[review.PROJECT], draft[review.PROJECT], ledger["decisions"])
        raise TransactionError("preview required before commit; use the generated decision template")
    decisions, selected, audit = review.reviewed(root, plan, live, draft, ledger)
    approved = [item for item in decisions if item["decision"] in review.ACCEPT]
    if not approved:
        return {"committed": False, "operation_id": operation_id, "review_file": str(audit),
                "revision": plan["base_revision"], "candidate": str(root / "candidate")}
    if review.digest_object(selected) == review.digest_object(live):
        raise TransactionError("selected changes have no effect; review dependent items")
    with tempfile.TemporaryDirectory(prefix=".selected-", dir=root) as directory:
        candidate = Path(directory)
        for name, data in selected.items():
            write_atomic(candidate / name, encoded(data))
        write_atomic(candidate / "index/manifest.json", (skill_root / "index/manifest.json").read_bytes())
        from tool_assets import body_paths
        store = selected[review.STORE]
        for name in tuple(map(report_path, reports(store))) + body_paths(store):
            source = regular_file(root / "candidate", name)
            target = candidate / name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(source, target)
            except OSError:
                shutil.copyfile(source, target)
        return publish_selected(skill_root, binding, root, plan, receipt_path, candidate,
                                ledger["preview_sha256"], decisions, audit, live, draft, selected)


def publish_selected(skill_root, binding, root, plan, receipt_path, candidate,
                     token, decisions, audit, live, draft, selected):
    operation_id = plan["operation_id"]
    base_revision = plan["base_revision"]
    live_project = live[review.PROJECT]
    candidate_project = read_json(candidate / review.PROJECT)
    objective_change_is_authorized(live_project, candidate_project, decisions)
    new_reports = review_research_edits(skill_root, candidate, decisions)
    from tool_assets import body_paths, review_edits, check_closure
    live_store = read_json(skill_root / "records/store.json")
    draft_store = read_json(candidate / "records/store.json")
    prior_uids = {r["id"]: r.get("task_uid") for r in live_store["records"] if r["kind"] == "task"}
    prior_tasks = frozenset(prior_uids)
    assignments = {r["id"]: r.get("assignment") for r in live_store["records"] if r["kind"] == "task"}
    for record in draft_store["records"]:
        if record.get("kind") == "task" and record.get("assignment") != assignments.get(record.get("id")):
            from research_work import delegation_context
            if (assignments.get(record.get("id")) or {}).get("package_id"):
                raise TransactionError("accepted assignment identity cannot be replaced")
            if isinstance(record.get("assignment"), dict) and record["assignment"].get("package_id"):
                delegation_context(skill_root, record)
        if record.get("kind") == "task" and record.get("id") in prior_uids:
            if record.get("task_uid") != prior_uids[record["id"]]:
                raise TransactionError(f"existing task_uid cannot change: {record['id']}")
    try:
        check_closure(skill_root, candidate, live_store, draft_store)
        new_reports += review_edits(skill_root, candidate, decisions, live_store, draft_store)
    except (ValueError, KeyError, TypeError, OSError) as error:
        raise TransactionError(str(error)) from error
    for relative in new_reports:
        target = skill_root / relative
        if target.exists() or target.is_symlink() or any(parent.is_symlink() for parent in target.parents if parent != skill_root):
            raise TransactionError(f"invalid report destination: {relative}")

    render_project_views(candidate)
    candidate_errors = validate_candidate(skill_root, candidate, prior_tasks)
    if candidate_errors:
        raise TransactionError(f"candidate is invalid: {'; '.join(candidate_errors)}")

    next_revision = base_revision + 1
    candidate_project["revision"] = next_revision
    generated_uids = {}
    write_atomic(candidate / "state" / "project.json", encoded(candidate_project))
    for relative in ("state/task-board.json", "records/store.json", "sources/registry.json"):
        value = read_json(candidate / relative)
        if relative == "records/store.json":
            for record in value["records"]:
                if record["kind"] == "task" and record["id"] not in prior_tasks and "task_uid" not in record:
                    record["task_uid"] = new_task_uid()
                    generated_uids[record["id"]] = record["task_uid"]
        value["project_revision"] = next_revision
        write_atomic(candidate / relative, encoded(value))
    write_atomic(candidate / "index" / "manifest.json", encoded(empty_index(live_project["project_id"], next_revision)))
    render_project_views(candidate)
    candidate_errors = validate_candidate(skill_root, candidate, prior_tasks)
    if candidate_errors:
        raise TransactionError(f"revisioned candidate is invalid: {'; '.join(candidate_errors)}")

    publish_files = tuple(new_reports) + AUTHORITATIVE_FILES + (
        "views/project-map.json",
        "views/project-map.md",
        "index/manifest.json",
    )
    new_bytes = {relative: (candidate / relative).read_bytes() for relative in publish_files}
    actual = {name: json.loads(new_bytes[name]) for name in AUTHORITATIVE_FILES}
    for name, document in actual.items():
        field = "revision" if name == review.PROJECT else "project_revision"
        if document[field] != next_revision:
            raise TransactionError("incorrect publication revision")
        document[field] = base_revision
    for record in actual[review.STORE]["records"]:
        if record["id"] in generated_uids and record.pop("task_uid") != generated_uids[record["id"]]:
            raise TransactionError("generated task identity changed")
    if review.digest_object(actual) != review.digest_object(selected):
        raise TransactionError("final changes differ from the approved selection")
    for name, digest in review.payloads(live[review.STORE], selected[review.STORE]):
        if sha256(new_bytes[name]) != digest:
            raise TransactionError(f"file differs from the approved selection: {name}")
    if review.digest_object(review.documents(skill_root)) != review.digest_object(live):
        raise TransactionError("live project changed during review")
    if review.digest_object(review.documents(root / "candidate")) != review.digest_object(draft):
        raise TransactionError("preview changed during commit")
    old_bytes = {
        relative: (skill_root / relative).read_bytes() if (skill_root / relative).exists() else None
        for relative in publish_files
    }
    receipt = {
        "schema": "ltpm-transaction-receipt/v1",
        "operation_id": operation_id,
        "project_id": live_project["project_id"],
        "base_revision": base_revision,
        "new_revision": next_revision,
        "committed_at": now(),
        "decisions": decisions,
        "preview_sha256": token,
        "review_file": audit.relative_to(skill_root).as_posix(),
        "files": [
            {"path": relative, "sha256": sha256(new_bytes[relative])}
            for relative in publish_files
        ],
        "validation": "passed",
    }
    original = root / "candidate"
    managed = set(CANDIDATE_FILES) | set(map(report_path, reports(draft_store))) | set(body_paths(draft_store))
    plan["retained_for_review"] = any(d["decision"] not in review.ACCEPT for d in decisions) or any(
        p.is_symlink() or (p.is_file() and p.relative_to(original).as_posix() not in managed)
        for p in original.rglob("*"))
    try:
        for relative in publish_files:
            write_atomic(skill_root / relative, new_bytes[relative])
        live_errors = validate_project(skill_root, existing_task_ids=prior_tasks)
        if live_errors:
            raise TransactionError(f"published project failed validation: {'; '.join(live_errors)}")
        write_atomic(receipt_path, encoded(receipt))
    except Exception:
        for relative in publish_files:
            if old_bytes[relative] is None:
                (skill_root / relative).unlink(missing_ok=True)
            else:
                write_atomic(skill_root / relative, old_bytes[relative])
        if receipt_path.exists():
            receipt_path.unlink()
        raise
    plan["status"] = "committed"
    plan["new_revision"] = next_revision
    plan["receipt"] = receipt_path.relative_to(skill_root).as_posix()
    write_atomic(root / "plan.json", encoded(plan))
    try:
        if plan["retained_for_review"]:
            candidate_cleanup = "retained-for-review"
        else:
            shutil.rmtree(root / "candidate")
            candidate_cleanup = "removed"
    except OSError:
        candidate_cleanup = "retained-nondiscoverable"
    from render_project_page import refresh_if_present
    project_page = refresh_if_present(skill_root)
    return {
        "committed": operation_id,
        "project_id": binding["project_id"],
        "old_revision": base_revision,
        "new_revision": next_revision,
        "receipt": str(receipt_path),
        "review_file": str(audit),
        "candidate_cleanup": candidate_cleanup,
        "project_page": project_page,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("--project-skill", required=True, type=Path)
    prepare_parser.add_argument("--operation-id", required=True)
    prepare_parser.add_argument("--revises", help="prior operation whose proposal is being revised")
    for name in ("preview", "history"):
        command = subparsers.add_parser(name)
        command.add_argument("--project-skill", required=True, type=Path)
        command.add_argument("--operation-id", required=True)
        if name == "preview":
            command.add_argument("--previous-decisions", type=Path, help="carry identical decisions from this operation")
    commit_parser = subparsers.add_parser("commit")
    commit_parser.add_argument("--project-skill", required=True, type=Path)
    commit_parser.add_argument("--operation-id", required=True)
    commit_parser.add_argument("--decisions", required=True, type=Path)
    cleanup_preview_parser = subparsers.add_parser("cleanup-preview")
    cleanup_preview_parser.add_argument("--project-skill", required=True, type=Path)
    cleanup_parser = subparsers.add_parser("cleanup-committed")
    cleanup_parser.add_argument("--project-skill", required=True, type=Path)
    cleanup_parser.add_argument("--approved-preview-sha256", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        skill_root = args.project_skill.expanduser().resolve()
        if args.command == "prepare":
            result = prepare(skill_root, args.operation_id, args.revises)
        elif args.command == "preview":
            result = preview(skill_root, args.operation_id, args.previous_decisions)
        elif args.command == "history":
            require_binding(skill_root, write=False)
            root = transaction_root(skill_root, args.operation_id)
            result = {**review.history(root), "revises": read_json(root / "plan.json").get("revises")}
        elif args.command == "commit":
            result = commit(skill_root, args.operation_id, args.decisions.expanduser().resolve())
        elif args.command == "cleanup-preview":
            result = cleanup_preview(skill_root)
        else:
            result = cleanup_committed(skill_root, args.approved_preview_sha256)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
