"""Version-triggered child notices and project-local update tracking."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
import re

from platform_support import exclusive_lock

NOTICES_PATH = "references/child-updates.json"
PENDING_REFRESH = "packages/archive/framework-upgrades/.pending.json"
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-(dev|alpha|beta|rc)\.(\d+))?")


def version_key(value):
    match = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"unsupported framework version: {value!r}")
    major, minor, patch, stage, number = match.groups()
    rank = {"dev": 0, "alpha": 1, "beta": 2, "rc": 3, None: 4}[stage]
    return (int(major), int(minor), int(patch), rank, int(number or 0))


def initial_status(version):
    version_key(version)
    return {"last_checked_version": version, "last_applied_version": version, "pending_updates": []}


@contextmanager
def update_lock(root):
    path = root.parent / f".{root.name}.framework-update.lock"
    if path.is_symlink():
        raise ValueError("framework update lock must be a regular file")
    with exclusive_lock(path):
        yield


def container(root):
    from project_binding import load_object
    path = root / "framework/instance.json"
    if not path.is_file():
        path = root / "framework/version.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("update tracking requires a regular instance file")
    return path, load_object(path)


def tracking(metadata):
    baseline = metadata.get("last_adapter_update_with", metadata.get("framework_version"))
    value = metadata.get("update_status")
    if value is None:
        return initial_status(baseline)
    if not isinstance(value, dict):
        raise ValueError("invalid child update status")
    for key in ("last_checked_version", "last_applied_version"):
        version_key(value.get(key))
    pending = value.get("pending_updates")
    if not isinstance(pending, list) or any(not isinstance(item, dict) for item in pending):
        raise ValueError("invalid pending update list")
    versions = set()
    for item in pending:
        version_key(item.get("version"))
        if item["version"] in versions or item.get("decision") not in {"pending", "deferred"}:
            raise ValueError("invalid pending update decision or duplicate version")
        versions.add(item["version"])
    return value


def load_notices(current, applied, pending_versions=()):
    from project_binding import framework_root, load_object
    document = load_object(framework_root() / NOTICES_PATH)
    if document.get("schema") != "ltpm-child-updates/v1":
        raise ValueError("unsupported child update notice format")
    entries = document.get("releases")
    if not isinstance(entries, list):
        raise ValueError("child update notices require a releases list")
    versions = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("child update notices must be objects")
        version = entry.get("version")
        version_key(version)
        if version in versions:
            raise ValueError("duplicate version in child update notices")
        versions.append(version)
        for key in ("summary", "audience", "impact", "instructions"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise ValueError(f"child notice {version} requires {key}")
        if entry.get("action") not in ("refresh-adapter", "review", "data-migration"):
            raise ValueError("unsupported child update action")
    if current not in versions:
        raise ValueError(f"child update notice for installed version {current} is missing")
    selected = [entry for entry in entries
                if version_key(applied) < version_key(entry["version"]) <= version_key(current)]
    if "-" not in current and "-" not in applied:
        # A direct stable upgrade needs one copy of an identical prerelease notice.
        by_version = {entry["version"]: entry for entry in selected}
        for version, entry in by_version.items():
            stable, suffix, _ = version.partition("-")
            if suffix and version not in pending_versions and by_version.get(stable) == dict(entry, version=stable):
                selected.remove(entry)
    return sorted(selected, key=lambda entry: version_key(entry["version"]))


def check_updates(root, *, read_only=False):
    from project_binding import framework_info, require_binding
    from render_project_views import encoded, write_atomic

    root = root.resolve()
    with nullcontext() if read_only else update_lock(root):
        if (root / PENDING_REFRESH).exists():
            raise ValueError("interrupted adapter update; run upgrade_project.py recover first")
        binding = require_binding(root, write=False)
        path, metadata = container(root)
        state = tracking(metadata)
        current = framework_info()["framework_version"]
        version_key(current)
        if state["last_checked_version"] == current:
            return {
                "version_changed": False, "installed_version": current,
                "action": "data-migration" if binding["status"] == "migration-required" else "continue",
                "pending_count": len(state["pending_updates"]),
                "binding_status": binding["status"], "binding_issues": binding["issues"],
            }
        # A shared-only release needs no approval. Revisit older notices only
        # while a prior refresh or migration is unresolved.
        start = state["last_applied_version"] if state["pending_updates"] else state["last_checked_version"]
        old = {item["version"]: item for item in state["pending_updates"]}
        notices = load_notices(current, start, old)
        pending = [{
            **entry, "decision": old.get(entry["version"], {}).get("decision", "pending"),
        } for entry in notices if entry["action"] != "review"]
        downgrade = version_key(current) < version_key(state["last_checked_version"])
        if downgrade:
            pending = list(old.values())
            action = "downgrade"
        elif binding["status"] == "migration-required" or any(n["action"] == "data-migration" for n in notices):
            action = "data-migration"
        elif binding["status"] == "upgrade-required":
            action = "refresh-adapter"
        else:
            action = "shared"
            if any(n["action"] == "refresh-adapter" for n in notices):
                from upgrade_project import entry_files
                from project_binding import load_object
                files = entry_files(root, load_object(root / "state/project.json"))
                if any((root / key).read_text(encoding="utf-8") != text for key, text in files.items()):
                    action = "refresh-adapter"
            if action == "shared":
                pending = []
        updated = {
            **state, "last_checked_version": current,
            "pending_updates": pending,
        }
        if not read_only:
            metadata["update_status"] = updated
            write_atomic(path, encoded(metadata))
        awaiting = {item["version"] for item in pending}
        return {
            "version_changed": state["last_checked_version"] != current,
            "installed_version": current,
            "project_id": binding["project_id"],
            "action": action,
            "notices": [n for n in notices if n["version"] not in awaiting
                        and version_key(n["version"]) > version_key(state["last_checked_version"])],
            "binding_status": binding["status"],
            "binding_issues": binding["issues"],
            "last_applied_version": state["last_applied_version"],
            "pending_updates": pending,
            "downgrade": downgrade,
        }


def show_updates(root, *, defer=False):
    from project_binding import framework_info, require_binding
    from render_project_views import encoded, write_atomic

    root = root.resolve()
    with update_lock(root) if defer else nullcontext():
        if defer and (root / PENDING_REFRESH).exists():
            raise ValueError("interrupted adapter update; run recover first")
        require_binding(root, write=False)
        path, metadata = container(root)
        state = tracking(metadata)
        if defer:
            state = {**state, "pending_updates": [{**item, "decision": "deferred"} for item in state["pending_updates"]]}
            metadata["update_status"] = state
            write_atomic(path, encoded(metadata))
        return {"installed_version": framework_info()["framework_version"], **state}
