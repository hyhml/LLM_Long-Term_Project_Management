"""Prepare user-requested discussion reviews and stage accepted findings."""
from __future__ import annotations

import fcntl
import json
from pathlib import Path

from research_catalog import REVIEW_SCHEMA, build_catalog, digest_file, digest_object, load, tree_record
from research_work import safe_id, regular_file, write_new


def register_discussion(root, discussion_id, nodes=(), title=None):
    from render_project_views import encoded, write_atomic

    discussion_id = safe_id(discussion_id)
    project = load(root / "state/project.json")
    store = load(root / "records/store.json")
    tree = tree_record(store)
    node_ids = set(node["node_id"] for node in tree["content"]["nodes"]) if tree else set()
    if not set(nodes) <= node_ids:
        raise ValueError("discussion references unknown research nodes")
    path = regular_file(root, f"work/discussions/{discussion_id}.md")
    index_path = root / "work/discussions/index.json"
    with (path.parent / ".index.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        index = load(index_path) if index_path.exists() else {"project_id": project["project_id"], "entries": {}}
        if index.get("project_id") != project["project_id"] or not isinstance(index.get("entries"), dict):
            raise ValueError("invalid discussion index or project identity")
        index["entries"][discussion_id] = {
            "title": title or discussion_id, "nodes": sorted(set(nodes)), "sha256": digest_file(path),
        }
        write_atomic(index_path, encoded(index))
    return {"discussion": str(path), "metadata": index["entries"][discussion_id]}


def prepare_review(root, args):
    from render_project_views import encoded

    catalog = build_catalog(root)
    tree = catalog["tree"]
    if not tree:
        raise ValueError("confirm a research tree before a consolidated review")
    known_nodes = {node["node_id"] for node in tree["content"]["nodes"]}
    if not set(args.node) <= known_nodes:
        raise ValueError("unknown review nodes")
    selected = [item for item in catalog["discussions"] if (
        item["id"] in args.discussion if args.discussion else
        item["status"] != "reviewed" and (not args.node or set(item["nodes"]) & set(args.node))
    )]
    if set(args.discussion) - {item["id"] for item in selected}:
        raise ValueError("unknown discussion selection")
    if not selected:
        raise ValueError("no discussion records selected")
    report_items = [item for item in catalog["reports"] if (
        item["id"] in args.report if args.report else not args.node or set(item["nodes"]) & set(args.node)
    )]
    if set(args.report) - {item["id"] for item in report_items}:
        raise ValueError("unknown report selection")
    context = {
        "project_id": catalog["project_id"], "base_revision": catalog["revision"],
        "tree": tree, "tree_sha256": digest_object(tree),
        "discussions": selected, "reports": report_items,
    }
    folder = f"work/reviews/{safe_id(args.review_id)}"
    target = root / folder
    if target.exists() or target.is_symlink():
        raise ValueError("review destination already exists")
    context_path = write_new(root, folder + "/context.json", encoded(context).encode("utf-8"))
    try:
        proposal = write_new(root, folder + "/proposal.md", (
            "# 研究思路集中整理\n\n"
            "## 本轮整理目标\n\n"
            "## 用户想法、判断理由与未决问题\n\n"
            "## 跨分支联系及材料依据\n\n"
            "## 研究树修订建议\n\n"
            "逐项写明原节点、拟改内容、理由和引用的记录。\n\n"
            "## 本轮仍需讨论的内容\n"
        ).encode("utf-8"))
    except Exception:
        context_path.unlink()
        target.rmdir()
        raise
    return {"context": str(context_path), "proposal": str(proposal),
            "instruction": "Read the selected notes and reports, complete the proposal, and review each change with the user."}


def validate_context(root, context):
    """Recheck review inputs at staging and immediately before formal publication."""
    live = load(root / "state/project.json")
    live_store = load(root / "records/store.json")
    if (context["project_id"] != live["project_id"] or context["base_revision"] != live["revision"]
            or context["tree_sha256"] != digest_object(tree_record(live_store))):
        raise ValueError("research changed after review preparation; prepare a fresh review")
    current = {item["id"]: item for item in build_catalog(root)["discussions"]}
    for item in context["discussions"]:
        if current.get(item["id"], {}).get("sha256") != item["sha256"]:
            raise ValueError("a discussion changed after review preparation")
    for item in context["reports"]:
        if digest_file(regular_file(root, item["path"])) != item["sha256"]:
            raise ValueError("a report changed after review preparation")


def stage_review(root, args):
    from project_transaction import transaction_root
    from render_project_views import encoded, write_atomic

    context = load(regular_file(root, f"work/reviews/{safe_id(args.review_id)}/context.json"))
    validate_context(root, context)
    live = load(root / "state/project.json")
    accepted = set(args.discussion)
    if not accepted <= {item["id"] for item in context["discussions"]}:
        raise ValueError("accepted discussions must belong to the prepared review")
    operation = transaction_root(root, args.operation)
    plan = load(operation / "plan.json")
    if plan["project_id"] != live["project_id"] or plan["base_revision"] != live["revision"] or plan["status"] != "prepared":
        raise ValueError("prepare a current project transaction")
    store_path = operation / "candidate/records/store.json"
    store = load(store_path)
    review_id = safe_id(args.record_id)
    if any(record["id"] == review_id for record in store["records"]):
        raise ValueError("review record ID already exists")
    proposal = regular_file(root, f"work/reviews/{args.review_id}/proposal.md").read_text(encoding="utf-8")
    if not proposal.strip():
        raise ValueError("review proposal is empty")
    content = {
        "schema": REVIEW_SCHEMA, "review_id": args.review_id, "proposal": proposal,
        "context": context,
        "discussions": [{"id": item["id"], "sha256": item["sha256"]}
                        for item in context["discussions"] if item["id"] in accepted],
    }
    store["records"].append({
        "id": review_id, "kind": "review", "title": args.title,
        "confirmation_status": "accepted", "content": content,
    })
    write_atomic(store_path, encoded(store))
    return {"staged_review": review_id, "decision": {
        "operation": "record-review", "target": f"records/store.json#{review_id}", "sha256": digest_object(content),
    }}


def acknowledge_commentary(root):
    from render_project_views import encoded, write_atomic

    path = regular_file(root, "project-commentary.md")
    project = load(root / "state/project.json")
    state = {"project_revision": project["revision"], "sha256": digest_file(path),
             "framework_version": build_catalog(root)["framework_version"]}
    write_atomic(root / "work/commentary-review.json", encoded(state))
    return state
