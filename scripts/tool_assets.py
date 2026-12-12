"""Versioned tool artifacts published by the existing project transaction."""
from pathlib import Path, PurePosixPath

from project_binding import sha256_file
from research_catalog import digest_object
from research_work import safe_id, regular_file

TOOL_SCHEMA = 'ltpm-reusable-tool/v1'


def relative_path(value):
    if not isinstance(value, str) or '\\' in value:
        raise ValueError('tool paths must be relative POSIX paths')
    path = PurePosixPath(value)
    if not value or path.is_absolute() or any(part in ('', '.', '..') for part in value.split('/')):
        raise ValueError('unsafe tool path')
    return path.as_posix()


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError('tool bundle must be a regular directory')
    files = []
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('tool bundles cannot include symlinks')
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError('invalid or oversized tool file')
        files.append({'path': path.relative_to(root).as_posix(), 'sha256': sha256_file(path)})
    if not files or len(files) > 1000:
        raise ValueError('tool bundle needs 1 to 1000 files')
    return files


def validate_manifest(value):
    if value.get('schema') != TOOL_SCHEMA:
        raise ValueError('unsupported tool manifest schema')
    safe_id(value['tool_id'])
    if type(value['version']) is not int or value['version'] < 1:
        raise ValueError('invalid tool version')
    for field in ('title', 'purpose', 'background', 'inputs', 'outputs', 'dependencies'):
        if not isinstance(value.get(field), str) or not value[field].strip():
            raise ValueError('tool requires ' + field)
    if value['value'] not in ('reusable', 'reference') or value['destination'] not in ('total', 'child'):
        raise ValueError('invalid tool value or destination')
    if (not isinstance(value.get('entry'), list) or any(not isinstance(arg, str) for arg in value['entry'])
            or (value['value'] == 'reusable' and not value['entry'])):
        raise ValueError('reusable tools require an argv entry')
    validation = value['validation']
    if validation['status'] not in ('untested', 'limited', 'verified', 'failed') or not validation.get('summary'):
        raise ValueError('tool requires explicit validation scope')
    files = value['files']
    if not isinstance(files, list) or not files:
        raise ValueError('tool requires files')
    names = set()
    for item in files:
        path = relative_path(item['path'])
        if path in names or not isinstance(item['sha256'], str) or len(item['sha256']) != 64:
            raise ValueError('invalid or duplicate tool file')
        names.add(path)


def artifacts(store):
    return {item['id']: item for item in store['records'] if item.get('kind') == 'artifact'
            and isinstance(item.get('content'), dict) and item['content'].get('schema') == TOOL_SCHEMA}


def prefix(manifest):
    return f"records/materials/tools/{safe_id(manifest['tool_id'])}/v{manifest['version']}"


def body_paths(store):
    return tuple(prefix(record['content']) + '/' + relative_path(file['path'])
                 for record in artifacts(store).values() for file in record['content']['files'])


def validate_artifacts(root, store):
    errors, versions = [], set()
    for record in artifacts(store).values():
        try:
            manifest = record['content']
            validate_manifest(manifest)
            key = (manifest['tool_id'], manifest['version'])
            if manifest['destination'] != 'child' or key in versions:
                raise ValueError('invalid destination or duplicate tool version')
            versions.add(key)
            for item in manifest['files']:
                path = regular_file(root, prefix(manifest) + '/' + relative_path(item['path']))
                if sha256_file(path) != item['sha256']:
                    raise ValueError('tool file checksum mismatch')
        except (KeyError, TypeError, ValueError, OSError) as error:
            errors.append(f"tool {record.get('id')}: {error}")
    return errors


def review_edits(root, candidate, decisions, live, draft):
    before, after = artifacts(live), artifacts(draft)
    if any(after.get(key) != item for key, item in before.items()):
        raise ValueError('archived tools are immutable; archive a new version')
    for name in body_paths(live):
        if sha256_file(regular_file(root, name)) != sha256_file(regular_file(candidate, name)):
            raise ValueError('archived tool body changed')
    result = []
    for key in after.keys() - before.keys():
        item = after[key]['content']
        older = [entry['content']['version'] for entry in before.values() if entry['content']['tool_id'] == item['tool_id']]
        if older and item['version'] <= max(older):
            raise ValueError('tool version must advance')
        manifest = after[key]['content']
        if not any(item['operation'] == 'archive-tool' and item['target'] == 'records/store.json#' + key
                   and item['decision'] in ('accepted', 'accepted-with-modification')
                   and item.get('sha256') == digest_object(manifest) for item in decisions):
            raise ValueError('tool requires an accepted archive decision matching its digest')
        result.extend(prefix(manifest) + '/' + relative_path(item['path']) for item in manifest['files'])
    return result


def check_closure(root, candidate, live, draft):
    from tool_reuse import catalog, check_task_reviews
    from project_binding import load_object
    old = load_object(root / 'state/task-board.json')['tasks']
    board = load_object(candidate / 'state/task-board.json')['tasks']
    previous = {item['task_id']: item['status'] for group in old.values() for item in group}
    tasks = check_task_reviews(live, draft)
    tasks.update(item['task_id'] for group in board.values() for item in group
                 if item['status'] == 'done' and previous.get(item['task_id']) != 'done')
    accepted = artifacts(draft)
    identity = load_object(root / 'state/project.json')['project_id']
    for task in tasks:
        if not (root / 'work/candidate-tools' / safe_id(task) / 'catalog.json').exists():
            continue
        for item in catalog(root, task, identity)['entries'].values():
            if item['status'] in ('deferred', 'discarded', 'archived'):
                continue
            if item['status'] == 'staged' and item['archive']['decision']['target'].split('#', 1)[1] in accepted:
                continue
            raise ValueError('review candidate tools before task archival; explicitly defer pending items: ' + item['tool_id'])
