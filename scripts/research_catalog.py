"""Relationships and bounded text for object-centered research."""
from __future__ import annotations

import codecs
import hashlib
import json
from pathlib import Path
import unicodedata

from research_work import TREE_SCHEMA, content_is, is_safe_id, report_path, reports, safe_id, regular_file

REVIEW_SCHEMA = "ltpm-research-review/v1"
TEXT_LIMIT = 1024 * 1024
TEXT_BUDGET = 4 * TEXT_LIMIT


def load(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected an object in {path}")
    return value


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def digest_object(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def normalize(text):
    return unicodedata.normalize("NFC", text).lower()


def tree_record(store):
    return next((record for record in store["records"] if content_is(record, TREE_SCHEMA)), None)


def discussion_list(root, store):
    index_path = root / "work/discussions/index.json"
    index = load(index_path) if index_path.exists() else {"entries": {}}
    if not isinstance(index.get("entries"), dict):
        raise ValueError("discussion index requires an entries object")
    reviewed = {}
    for record in store["records"]:
        if (record.get("kind") == "review" and isinstance(record.get("content"), dict)
                and record["content"].get("schema") == REVIEW_SCHEMA):
            for item in record["content"]["discussions"]:
                reviewed.setdefault((item["id"], item["sha256"]), []).append(record["id"])
    items = []
    for path in sorted((root / "work/discussions").glob("*.md")):
        discussion_id = safe_id(path.stem)
        relative = path.relative_to(root).as_posix()
        path = regular_file(root, relative)
        metadata = index["entries"].get(discussion_id, {})
        digest = digest_file(path)
        current = reviewed.get((discussion_id, digest), [])
        earlier = [key for key in reviewed if key[0] == discussion_id]
        items.append({
            "id": discussion_id, "path": relative, "title": metadata.get("title", discussion_id),
            "nodes": metadata.get("nodes", []), "sha256": digest,
            "review_refs": current,
            "status": "reviewed" if current else ("changed-after-review" if earlier else "pending"),
        })
    return items


def build_catalog(root, *, include_text=False, include_project_text=True, materials_only=False, summary_only=False):
    version = load(Path(__file__).resolve().parents[1] / "references/framework-map.json")["framework_version"]
    project = load(root / "state/project.json")
    store = load(root / "records/store.json")
    registry = load(root / "sources/registry.json")
    tree = tree_record(store)
    archive = reports(store)
    report_items = [{
        "id": key, "title": record["title"], "path": report_path(key),
        "nodes": record["content"]["nodes"], "source_refs": record["content"].get("source_refs", []),
        "sha256": record["content"]["sha256"],
        "returned_task": (record["content"]["origin"].get("returned_task")
                          if isinstance(record["content"].get("origin"), dict) else None),
    } for key, record in archive.items()]
    source_items = []
    coverage = {"searched": [], "not_searched": []}
    budget = TEXT_BUDGET

    def read_text(path, label):
        nonlocal budget
        if budget <= 0:
            coverage["not_searched"].append({"scope": label, "reason": "text budget exhausted"})
            return ""
        try:
            cap = min(TEXT_LIMIT, budget)
            with path.open("rb") as stream:
                raw = stream.read(cap + 1)
            truncated = len(raw) > cap
            body = codecs.getincrementaldecoder("utf-8")().decode(raw[:cap], final=not truncated)
            if "\0" in body:
                raise ValueError("binary content")
            budget -= min(len(raw), cap)
            coverage["searched"].append({"scope": label, "bytes": min(len(raw), cap)})
            if truncated:
                coverage["not_searched"].append({"scope": label, "reason": f"remaining text after {cap} bytes"})
            return body
        except (OSError, ValueError) as error:
            coverage["not_searched"].append({"scope": label, "reason": str(error)})
            return ""

    for source in registry["sources"]:
        linked = [report for report in report_items if source["source_id"] in report["source_refs"]]
        node_ids = {node for report in linked for node in report["nodes"]}
        if tree:
            node_ids.update(node["node_id"] for node in tree["content"]["nodes"]
                            if source["source_id"] in node["evidence_refs"])
        item = {
            "id": source["source_id"], "title": source["title"], "metadata": source,
            "storage": {"project_id": project["project_id"], "location": source.get("location"),
                        "search_text_paths": source.get("search_text_paths", [])},
            "reports": [report["id"] for report in linked], "nodes": sorted(node_ids), "texts": [],
        }
        paths = source.get("search_text_paths", [])
        if include_text:
            if not paths:
                coverage["not_searched"].append({"scope": source["source_id"], "reason": "no registered text body"})
            for relative in paths:
                path = Path(relative).expanduser()
                if not path.is_absolute():
                    path = root / path
                body = read_text(path, f"{source['source_id']} · {relative}")
                item["texts"].append({"path": relative, "text": body, "file_url": path.resolve().as_uri()})
        item["searchable"] = normalize(json.dumps(source, ensure_ascii=False) + "\n" +
                                       "\n".join(text["text"] for text in item["texts"]))
        source_items.append(item)
    material_coverage = coverage
    if materials_only:
        return {"project_id": project["project_id"], "project_name": project["project_name"],
                "revision": project["revision"], "sources": source_items, "coverage": material_coverage}
    coverage = {"searched": [], "not_searched": []}
    discussions = discussion_list(root, store)
    if include_text and include_project_text:
        for report in report_items:
            report["text"] = read_text(regular_file(root, report["path"]), report["path"])
        for discussion in discussions:
            discussion["text"] = read_text(regular_file(root, discussion["path"]), discussion["path"])
    elif summary_only:
        for discussion in discussions:
            with regular_file(root, discussion["path"]).open("rb") as stream:
                body = stream.read(2049)
            discussion["text"] = codecs.getincrementaldecoder("utf-8")().decode(body[:2048], final=len(body) <= 2048)
            discussion["excerpt_only"] = len(body) > 2048
    commentary = root / "project-commentary.md"
    explanations = {"text": "", "needs_review": False}
    if commentary.is_file():
        review_path = root / "work/commentary-review.json"
        acknowledgement = load(review_path) if review_path.exists() else {}
        explanations = {
            "text": read_text(commentary, "project-commentary.md") if (include_text and include_project_text) or summary_only else "",
            "path": "project-commentary.md",
            "needs_review": acknowledgement.get("project_revision") != project["revision"]
            or acknowledgement.get("sha256") != digest_file(commentary)
            or acknowledgement.get("framework_version") != version,
        }
    from tool_reuse import project_summary
    return {
        "tools": project_summary(root, store),
        "project_id": project["project_id"], "project_name": project["project_name"],
        "revision": project["revision"], "objective": project["objective_contract"],
        "framework_version": version,
        "tree": tree, "reports": report_items, "sources": source_items,
        "discussions": discussions, "commentary": explanations,
        "tasks": load(root / "state/task-board.json")["tasks"],
        "task_records": [record for record in store["records"] if record.get("kind") == "task"],
        "task_files": {record["id"]: [name for name in ("task.md", "report.md")
                         if (root / "work/explorations" / record["id"] / name).is_file()]
                       if is_safe_id(record["id"]) else None
                       for record in store["records"] if record.get("kind") == "task"},
        "reviews": [record for record in store["records"]
                    if record.get("kind") == "review" and record.get("content", {}).get("schema") == REVIEW_SCHEMA],
        "coverage": material_coverage, "display_coverage": coverage,
    }


def search_materials(root, query):
    catalog = build_catalog(root, include_text=True, materials_only=True)
    index = load(root / "index/manifest.json")
    needle = normalize(query)
    hits = []
    for source in catalog["sources"]:
        if needle not in source["searchable"]:
            continue
        matches = []
        for entry in source["texts"]:
            position = normalize(entry["text"]).find(needle)
            if position >= 0:
                matches.append({"path": entry["path"], "excerpt": entry["text"][max(0, position - 60):position + 180]})
        hits.append({
            "kind": "research-material", "id": source["id"], "title": source["title"],
            "report_ids": source["reports"], "node_ids": source["nodes"], "matches": matches,
            "storage": source["storage"],
        })
    return {
        "project_id": catalog["project_id"], "project_revision": catalog["revision"],
        "query": query, "results": hits, "coverage": {
            **catalog["coverage"], "metadata_source_ids": [item["id"] for item in catalog["sources"]],
            "index_status": index.get("status"),
            "index_generated_from_revision": index.get("generated_from_revision"),
            "mode": "direct-scan",
            "statement": "Results cover registered metadata and the explicitly listed UTF-8 text paths.",
        },
    }


def material_directory(root, query=None):
    """List locators in one project; leave original files in their vertical storage."""
    catalog = build_catalog(root, materials_only=True)
    needle = normalize(query) if query is not None else None
    return {
        "project_id": catalog["project_id"], "project_name": catalog["project_name"],
        "project_revision": catalog["revision"], "project_skill_root": str(root),
        "entries": [{
            "source_id": source["id"], "title": source["title"], "storage": source["storage"],
            "report_ids": source["reports"], "node_ids": source["nodes"],
            "access_scope": source["metadata"]["access_scope"],
        } for source in catalog["sources"] if needle is None or needle in source["searchable"]],
        "coverage": {"searched": ["sources/registry.json", "records/store.json citation metadata"],
                     "metadata_source_ids": [source["id"] for source in catalog["sources"]],
                     "not_searched": ["original material bodies", "registered searchable text bodies",
                                      "task and discussion working files"]},
    }
