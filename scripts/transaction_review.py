"""Compute and replay itemized differences between the four authoritative JSON documents."""
from __future__ import annotations

from difflib import SequenceMatcher
import json
from os.path import commonprefix
import re

from research_catalog import REVIEW_SCHEMA, digest_file, digest_object
from research_work import REPORT_SCHEMA, TREE_SCHEMA, content_is, regular_file, report_path, reports, write_new
from tool_assets import TOOL_SCHEMA, artifacts, prefix, relative_path

PROJECT, BOARD, STORE, SOURCES = (
    "state/project.json", "state/task-board.json", "records/store.json", "sources/registry.json",
)
FILES = (PROJECT, BOARD, STORE, SOURCES)
KEYS = {(STORE, "records"): "id", (STORE, "relations"): "id", (SOURCES, "sources"): "source_id"}
MISSING = object()
ACCEPT = {"accepted", "accepted-with-modification"}
CHOICES = ACCEPT | {"returned", "rejected", "deferred"}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return data


def documents(root):
    return {name: load(regular_file(root, name)) for name in FILES}


def _keyed(items, field):
    result = {}
    for item in items:
        key = item.get(field) if isinstance(item, dict) else None
        if not isinstance(key, str) or not key or key in result:
            raise ValueError(f"missing or duplicate {field}: {key!r}")
        result[key] = item
    return result


def _board(groups):
    if set(groups) != {"high", "low"}:
        raise ValueError("task board requires high and low groups")
    return [{"task_id": entry["task_id"], "priority": group, "entry": entry}
            for group in ("high", "low") for entry in groups[group]]


def _action(path, old, new):
    file, field = path[:2]
    verb = "add" if old is MISSING else "remove" if new is MISSING else "update"
    if (file, field) == (PROJECT, "objective_contract"):
        return "revise-objective", PROJECT + "#objective_contract", None
    if len(path) >= 3:
        target = file + "#" + str(path[2])
        if (file, field) == (STORE, "records"):
            if len(path) == 6 and path[3:5] == ("content", "nodes") and isinstance(path[5], int):
                return "link-report", target, None
            if len(path) == 3 and old is MISSING:
                data = new["content"]
                if content_is(new, REPORT_SCHEMA):
                    return "archive-report", target, data["sha256"]
                if data.get("schema") in (REVIEW_SCHEMA, TOOL_SCHEMA):
                    return ("record-review" if data["schema"] == REVIEW_SCHEMA else "archive-tool",
                            target, digest_object(data))
            return ("update" if len(path) > 3 else verb) + "-record", target, None
        if (file, field) == (BOARD, "tasks"):
            return "update-task", target, None
        if (file, field) in KEYS:
            kind = "source" if file == SOURCES else "relation"
            return ("update" if len(path) > 3 else verb) + "-" + kind, target, None
    return "update-field", file + "#" + field, None


def differences(live, draft, accepted=None):
    """Emit each structural edit once. Replay only selected edits against the original."""
    rows = []

    def choose(path, old, new, *, order=False, parent=None):
        op, target, digest = _action(path, old, new)
        row = {"operation": op, "target": target, "path": list(path),
               "kind": "order" if order else "add" if old is MISSING else "remove" if new is MISSING else "replace"}
        if digest:
            row["sha256"] = digest
        if parent:
            row["requires"] = parent
        if old is not MISSING:
            row["before"] = old
        if new is not MISSING:
            row["after"] = new
        row["change_id"] = digest_object(row)
        rows.append(row)
        return new if accepted is None or row["change_id"] in accepted else old

    def keyed(path, old, new, field):
        a, b = _keyed(old, field), _keyed(new, field)
        result = {}
        for key in dict.fromkeys([*a, *b]):
            value = visit(path + (key,), a.get(key, MISSING), b.get(key, MISSING))
            if value is not MISSING:
                result[key] = value
        # Preserve placement of inserted items. Never silently reorder retained IDs.
        common_a, common_b = [k for k in a if k in b], [k for k in b if k in a]
        reorder = common_a != common_b
        use_new = not reorder or choose(path, common_a, common_b, order=True) is common_b
        primary, extra = (b, a) if use_new else (a, b)
        order = [k for k in primary if k in result]
        for i, key in enumerate(extra):
            if key in result and key not in primary:
                order.insert(i, key)
        return [result[k] for k in order]

    def sequence(path, old, new):
        # Unkeyed judgments are separate values, never split a sentence by punctuation.
        if len(old) == len(new):
            spans = [("replace", 0, len(old), 0, len(new))]
        else:
            spans = SequenceMatcher(None, list(map(digest_object, old)), list(map(digest_object, new)),
                                    autojunk=False).get_opcodes()
        result = []
        for tag, i, end, j, stop in spans:
            if tag == "equal":
                result.extend(old[i:end])
                continue
            for offset in range(max(end - i, stop - j)):
                left = old[i + offset] if i + offset < end else MISSING
                right = new[j + offset] if j + offset < stop else MISSING
                if left is not MISSING and right is not MISSING and digest_object(left) == digest_object(right):
                    result.append(left)
                    continue
                index = j + offset if right is not MISSING else i + offset
                selected = choose(path + (index,), left, right)
                if selected is not MISSING:
                    result.append(selected)
        return result

    def visit(path, old, new):
        if old is not MISSING and new is not MISSING and digest_object(old) == digest_object(new):
            return old
        if len(path) == 2 and path[1] in {"schema", "project_id", "project_revision", "revision"}:
            raise ValueError("transaction identity, schema and revision are managed by the framework")
        if path == (PROJECT, "objective_contract"):
            return choose(path, old, new)
        if path == (BOARD, "tasks"):
            tasks = keyed(path, _board(old), _board(new), "task_id")
            return {k: [t["entry"] for t in tasks if t["priority"] == k] for k in ("high", "low")}
        if path in KEYS:
            return keyed(path, old, new, KEYS[path])
        if (len(path) == 3 and path[:2] == (STORE, "records") and old is MISSING
                and content_is(new, REPORT_SCHEMA) and new["content"].get("nodes")):
            body = {**new, "content": {**new["content"], "nodes": []}}
            report = choose(path, old, body)
            parent = rows[-1]["change_id"]
            links = [node for i, node in enumerate(new["content"]["nodes"])
                     if choose(path + ("content", "nodes", i), MISSING, node, parent=parent) is not MISSING]
            if report is MISSING:
                if links:
                    raise ValueError("linking a report requires approval of the report itself")
                return MISSING
            return {**report, "content": {**report["content"], "nodes": links}}
        if len(path) == 5 and path[:2] == (STORE, "records") and path[-2:] == ("content", "nodes"):
            tree = next((r for r in draft[STORE]["records"] if r["id"] == path[2]), None)
            if tree and content_is(tree, TREE_SCHEMA) and isinstance(old, list) and isinstance(new, list):
                return keyed(path, old, new, "node_id")
        if isinstance(old, dict) and isinstance(new, dict):
            output = {}
            for key in sorted(old.keys() | new.keys()):
                value = visit(path + (key,), old.get(key, MISSING), new.get(key, MISSING))
                if value is not MISSING:
                    output[key] = value
            return output
        if isinstance(new, list) and new and old is MISSING:
            return sequence(path, [], new) or MISSING
        if isinstance(old, list) and old and new is MISSING:
            return sequence(path, old, []) or MISSING
        if isinstance(old, list) and isinstance(new, list):
            return sequence(path, old, new)
        return choose(path, old, new)

    output = {name: visit((name,), live[name], draft[name]) for name in FILES}
    return rows, output


def payloads(live, draft):
    old_reports = reports(live)
    for key, report in reports(draft).items():
        if key not in old_reports:
            yield report_path(key), report["content"]["sha256"]
    old_tools = artifacts(live)
    for key, tool in artifacts(draft).items():
        if key not in old_tools:
            manifest = tool["content"]
            for item in manifest["files"]:
                yield prefix(manifest) + "/" + relative_path(item["path"]), item["sha256"]


def _save(root, name, value):
    path = root / name
    if path.exists():
        if digest_object(load(regular_file(root, name))) != digest_object(value):
            raise ValueError("review history changed; preserve it for inspection")
        return path
    return write_new(root, name, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def proposal(root, plan, live, draft, *, save=False):
    rows, replay = differences(live, draft)
    if digest_object(replay) != digest_object(draft):
        raise ValueError("proposal cannot be reconstructed from its changes")
    if not rows:
        raise ValueError("nothing to review")
    data = {"project_id": plan["project_id"], "operation_id": plan["operation_id"],
            "base_revision": plan["base_revision"], "base_sha256": digest_object(live),
            "candidate_sha256": digest_object(draft), "changes": rows}
    files = {}
    for relative, digest in payloads(live[STORE], draft[STORE]):
        path = regular_file(root, "candidate/" + relative)
        if digest_file(path) != digest:
            raise ValueError(f"preview file checksum mismatch: {relative}")
        dest = "reviews/files/" + digest
        if save and not (root / dest).exists():
            write_new(root, dest, path.read_bytes())
        if digest_file(regular_file(root, dest)) != digest:
            raise ValueError("saved proposal file changed")
        files[relative] = dest
    data["files"] = files
    token = digest_object(data)
    name = f"reviews/{token}/proposal.json"
    if save:
        _save(root, name, data)
    elif not (root / name).is_file() or digest_object(load(regular_file(root, name))) != token:
        raise ValueError("missing or changed preview; review the new proposal")
    return token, data


def _summary(number, row):
    """Show the first difference even if two long passages begin identically."""
    result = {"number": number, **row}
    texts = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
             for k, v in row.items() if k in ("before", "after")}
    offset = len(commonprefix(list(texts.values()))) if len(texts) == 2 else 0
    for key, text in texts.items():
        if len(text) > 320:
            start = max(0, min(offset - 80, len(text) - 320))
            result[key] = {"excerpt": text[start:start + 320], "offset": start, "truncated": True}
    return result


def preview(root, plan, live, draft, previous=None):
    token, data = proposal(root, plan, live, draft, save=True)
    folder = f"reviews/{token}"
    prior = {}
    if previous:
        old = previous.get("preview_sha256", "")
        if not re.fullmatch("[0-9a-f]{64}", old):
            raise ValueError("invalid previous preview")
        saved = load(regular_file(root, f"reviews/{old}/proposal.json"))
        if digest_object(saved) != old or any(saved[k] != data[k] for k in
                ("project_id", "operation_id", "base_revision", "base_sha256")):
            raise ValueError("previous decisions require the same operation and base")
        prior = {d["change_id"]: d for d in record_decisions(root, old, saved, previous)[0]}
    decisions, carried = [], []
    for number, row in enumerate(data["changes"], 1):
        item = prior.get(row["change_id"], {})
        if item:
            carried.append(number)
        decisions.append({"change_id": row["change_id"], "decision": item.get("decision"),
                          "reason": item.get("reason", "")})
    value = {"preview_sha256": token, "decisions": decisions}
    filename = f"template-{digest_object(value)}.json" if carried else "template.json"
    template = _save(root, folder + "/" + filename, value)
    return {"operation_id": plan["operation_id"], "base_revision": plan["base_revision"],
            "preview_sha256": token, "proposal_file": str(root / folder / "proposal.json"),
            "decision_template": str(template), "carried_forward": carried,
            "changes": [_summary(n, row) for n, row in enumerate(data["changes"], 1)]}


def record_decisions(root, token, data, ledger):
    if ledger.get("preview_sha256") != token:
        raise ValueError("stale preview: review the changed proposal")
    by_id = {item["change_id"]: item for item in ledger["decisions"]}
    if set(by_id) != {row["change_id"] for row in data["changes"]}:
        raise ValueError("every preview change needs its own decision")
    decisions = []
    for row in data["changes"]:
        item = by_id[row["change_id"]]
        for key in ("operation", "target", "sha256"):
            if item.get(key, row.get(key)) != row.get(key):
                if row["operation"] in {"record-review", "archive-report", "archive-tool"}:
                    raise ValueError("artifact requires an accepted decision matching its digest")
                raise ValueError("decision does not match the preview: " + key)
        decisions.append({**item, **{k: row[k] for k in ("operation", "target", "sha256") if k in row}})
    audit = {"preview_sha256": token, "decisions": decisions}
    audit_path = _save(root, f"reviews/{token}/decisions-{digest_object(audit)}.json", audit)
    return decisions, audit_path


def reviewed(root, plan, live, draft, ledger):
    token, data = proposal(root, plan, live, draft)
    decisions, audit_path = record_decisions(root, token, data, ledger)
    selected = {item["change_id"] for item in decisions if item["decision"] in ACCEPT}
    _, output = differences(live, draft, selected)
    return decisions, output, audit_path


def history(root):
    rounds = []
    for path in sorted((root / "reviews").glob("*/proposal.json"), key=lambda p: p.stat().st_mtime_ns):
        rounds.append({"preview_sha256": path.parent.name, "proposal_file": str(path),
                       "reviews": [str(p) for p in sorted(path.parent.glob("decisions-*.json"))]})
    return {"rounds": rounds}
