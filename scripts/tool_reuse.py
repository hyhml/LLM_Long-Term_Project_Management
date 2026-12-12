#!/usr/bin/env python3
"""Discover, retain, review and archive tools; execution stays with existing runners."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import shutil
import tempfile

from project_binding import load_object as load, sha256_file, require_binding
from render_project_views import encoded, write_atomic
from research_catalog import digest_object, normalize
from research_work import assignment_status, reports, safe_id, regular_file, write_new
from tool_assets import TOOL_SCHEMA, artifacts, inventory, prefix, relative_path, validate_manifest


def library_default():
    return Path.home() / '.local/share/ltpm/reusable-tools'


def checked(root, relative):
    relative_path(relative)
    if root.is_symlink():
        raise ValueError('tool storage root must not be a symlink')
    path = root / relative
    for part in (path, *path.parents):
        if part == root:
            break
        if part.is_symlink():
            raise ValueError('symlink in tool storage path')
    return path


@contextmanager
def locked(root):
    root.mkdir(parents=True, exist_ok=True)
    path = checked(root, '.lock')
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def context(root, workspace=False, write=False):
    root = root.expanduser().resolve()
    if workspace:
        if not (root / 'AGENTS.md').is_file() or not (root / 'development/product-map.md').is_file():
            raise ValueError('--workspace requires an LTPM framework development checkout')
        return root, 'development:' + str(root)
    binding = require_binding(root, write=write)
    return root, binding['project_id']


def task_dir(root, task):
    return checked(root, 'work/candidate-tools/' + safe_id(task))


def catalog(root, task, identity):
    path = checked(task_dir(root, task), 'catalog.json')
    value = load(path) if path.exists() else {'schema': 'ltpm-candidate-tools/v1', 'owner': identity, 'task_id': task, 'entries': {}}
    if value.get('owner') != identity or value.get('task_id') != task:
        raise ValueError('candidate catalog identity mismatch')
    return value


def save_catalog(root, task, value):
    write_atomic(checked(task_dir(root, task), 'catalog.json'), encoded(value))


def register(root, task, identity, metadata, sources):
    if metadata.get('kind') != 'tool':
        raise ValueError('research materials belong in the source registry, not the tool catalog')
    tool_id = safe_id(metadata['tool_id'])
    for field in ('title', 'purpose', 'background', 'inputs', 'outputs', 'dependencies'):
        if not isinstance(metadata.get(field), str) or not metadata[field].strip():
            raise ValueError('candidate requires ' + field)
    folder = task_dir(root, task)
    with locked(folder):
        value = catalog(root, task, identity)
        if tool_id in value['entries']:
            raise ValueError('candidate already registered')
        target = checked(folder, 'tmp/' + tool_id)
        if target.exists():
            raise ValueError('candidate destination occupied')
        copied, originals = [], []
        try:
            for source, relative in sources:
                relative = relative_path(relative)
                if source.is_symlink() or not source.is_file() or source.stat().st_size > 64 * 1024 * 1024:
                    raise ValueError('candidate source must be a regular file')
                write_new(target, relative, source.read_bytes())
                originals.append({'path': str(source.resolve()), 'sha256': sha256_file(source)})
            copied = inventory(target)
            item = {**metadata, 'status': 'candidate', 'source_files': originals, 'files': copied,
                    'uses': [], 'entry': metadata.get('entry', []),
                    'validation': metadata.get('validation', {'status': 'untested', 'summary': 'Not yet verified'})}
            value['entries'][tool_id] = item
            save_catalog(root, task, value)
        except Exception:
            if target.exists():
                shutil.rmtree(target)
            raise
    return item


def review_preview(root, task, identity):
    value = catalog(root, task, identity)
    items = []
    for key, item in value['entries'].items():
        if item['status'] in ('archived', 'discarded'):
            continue
        if item['status'] == 'staged' and not identity.startswith('development:'):
            key = item['archive']['decision']['target'].split('#', 1)[1]
            if key in artifacts(load(root / 'records/store.json')):
                continue
        body = checked(task_dir(root, task), 'tmp/' + key)
        items.append({**item, 'files': inventory(body)})
    result = {'owner': identity, 'task_id': task, 'items': items,
              'decisions': 'Choose keep/defer/discard; for keep choose reusable/reference and total/child.'}
    result['preview_sha256'] = digest_object(result)
    return result


def screen(root, task, identity, decisions):
    folder = task_dir(root, task)
    with locked(folder):
        preview = review_preview(root, task, identity)
        if decisions.get('preview_sha256') != preview['preview_sha256']:
            raise ValueError('screening preview changed; review current candidates')
        value = catalog(root, task, identity)
        seen = set()
        for choice in decisions['items']:
            key = choice['tool_id']
            if key in seen or key not in {item['tool_id'] for item in preview['items']}:
                raise ValueError('unknown or duplicate screening choice')
            seen.add(key)
            item = value['entries'][key]
            action = choice['decision']
            if action == 'keep':
                if choice.get('value') not in ('reusable', 'reference') or choice.get('destination') not in ('total', 'child'):
                    raise ValueError('user must select tool value and total/child destination')
                item.update(status='selected', selection=choice)
            elif action in ('defer', 'discard'):
                item['status'] = 'deferred' if action == 'defer' else 'discarded'
            else:
                raise ValueError('invalid screening decision')
        receipt = {'preview': preview, 'decisions': decisions}
        receipt_name = digest_object(receipt) + '.json'
        write_atomic(folder / 'evidence/screening' / receipt_name, encoded(receipt))
        save_catalog(root, task, value)
        # Discard deletes the snapshot only; the original task script remains intact.
        for choice in decisions['items']:
            if choice['decision'] == 'discard':
                shutil.rmtree(checked(folder, 'tmp/' + choice['tool_id']))
    return {'screened': list(seen), 'receipt': str(folder / 'evidence/screening' / receipt_name)}


def prepare(root, task, identity, tool_id, version):
    folder = task_dir(root, task)
    with locked(folder):
        value = catalog(root, task, identity)
        item = value['entries'][tool_id]
        if type(version) is not int or version < 1:
            raise ValueError('version must be a positive integer')
        if item['status'] != 'selected':
            raise ValueError('user screening must select this tool before preparation')
        target = checked(folder, f'organized/{safe_id(tool_id)}/v{version}')
        if target.exists():
            raise ValueError('organized version already exists')
        shutil.copytree(checked(folder, 'tmp/' + tool_id), target / 'bundle')
        manifest = {key: item[key] for key in ('title', 'purpose', 'background', 'inputs', 'outputs', 'dependencies', 'entry', 'validation')}
        manifest.update(schema=TOOL_SCHEMA, tool_id=tool_id, version=version,
                        value=item['selection']['value'], destination=item['selection']['destination'],
                        files=inventory(target / 'bundle'), origin={'owner': identity, 'task_id': task})
        write_atomic(target / 'proposal.json', encoded(manifest))
        item.update(status='organizing', organized=target.relative_to(folder).as_posix())
        save_catalog(root, task, value)
    return {'proposal': str(target / 'proposal.json'), 'bundle': str(target / 'bundle')}


def archive_preview(root, task, identity, tool_id, library):
    value = catalog(root, task, identity)
    item = value['entries'][tool_id]
    if item['status'] != 'organizing':
        raise ValueError('prepare and organize this tool first')
    organized = checked(task_dir(root, task), item['organized'])
    manifest = load(checked(organized, 'proposal.json'))
    manifest['files'] = inventory(organized / 'bundle')
    validate_manifest(manifest)
    if (manifest['tool_id'] != tool_id or manifest['destination'] != item['selection']['destination']
            or manifest['value'] != item['selection']['value'] or manifest['origin'] != {'owner': identity, 'task_id': task}):
        raise ValueError('organized tool differs from the user-selected identity, value or destination')
    workspace = identity.startswith('development:')
    destination = ((library / tool_id / f"v{manifest['version']}") if manifest['destination'] == 'total' else
                   (root / 'development/tools' / tool_id / f"v{manifest['version']}" if workspace else root / prefix(manifest)))
    result = {'manifest': manifest, 'destination': str(destination), 'source': str(organized / 'bundle')}
    result['preview_sha256'] = digest_object(result)
    return result


def local_publish(preview, approval, library):
    if preview['preview_sha256'] != approval:
        raise ValueError('final approval does not match organized files and metadata')
    manifest, target = preview['manifest'], Path(preview['destination'])
    with locked(library):
        checked(library, target.relative_to(library).as_posix())
        existing = sorted(target.parent.glob('v*/manifest.json')) if target.parent.exists() else []
        if any(load(path)['origin']['owner'] != manifest['origin']['owner'] for path in existing):
            raise ValueError('tool ID belongs to another origin; choose a distinct ID')
        index = library / 'catalog.json'
        old = load(index) if index.exists() else {'schema': 'ltpm-tool-library/v1', 'entries': {}}
        current = old['entries'].get(manifest['tool_id'])
        already = target.exists()
        if already:
            if load(target / 'manifest.json') != manifest or inventory(target / 'bundle') != manifest['files']:
                raise ValueError('tool version exists; use a new version')
            if current and current['version'] >= manifest['version']:
                return {'status': 'already-archived', 'destination': str(target)}
        elif current and current['version'] >= manifest['version']:
            raise ValueError('tool version must advance')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.tool-publish-', dir=target.parent) as temporary:
                staging = Path(temporary) / 'version'
                shutil.copytree(preview['source'], staging / 'bundle')
                if inventory(staging / 'bundle') != manifest['files']:
                    raise ValueError('tool files changed after final review')
                write_atomic(staging / 'manifest.json', encoded(manifest))
                write_atomic(staging / 'receipt.json', encoded({'preview_sha256': approval, 'manifest_sha256': digest_object(manifest)}))
                staging.rename(target)
        old['entries'][manifest['tool_id']] = {'tool_id': manifest['tool_id'], 'version': manifest['version'],
                                              'manifest': str((target / 'manifest.json').relative_to(library))}
        try:
            write_atomic(index, encoded(old))
        except Exception:
            if not already:
                shutil.rmtree(target)
            raise
    return {'status': 'archived', 'destination': str(target), 'receipt': str(target / 'receipt.json')}


def archive(root, task, identity, tool_id, library, approval, operation=None):
    preview = archive_preview(root, task, identity, tool_id, library)
    if approval != preview['preview_sha256']:
        raise ValueError('final approval does not match organized files and metadata')
    manifest = preview['manifest']
    if manifest['destination'] == 'total' or identity.startswith('development:'):
        destination_library = library if manifest['destination'] == 'total' else root / 'development/tools'
        result = local_publish(preview, approval, destination_library)
        final_status = 'archived'
    else:
        from project_transaction import transaction_root, read_json, encoded as bytes_json, write_atomic as write_bytes
        if not operation:
            raise ValueError('child tool archival requires a prepared project transaction')
        transaction = transaction_root(root, operation)
        plan, state = read_json(transaction / 'plan.json'), read_json(root / 'state/project.json')
        if plan['status'] != 'prepared' or plan['project_id'] != identity or plan['base_revision'] != state['revision']:
            raise ValueError('prepare a current project transaction')
        candidate = transaction / 'candidate'
        store_path = candidate / 'records/store.json'
        store = read_json(store_path)
        key = f"tool-{tool_id}-v{manifest['version']}"
        existing = next((item for item in store['records'] if item['id'] == key), None)
        if existing:
            if existing.get('content') != manifest or inventory(candidate / prefix(manifest)) != manifest['files']:
                raise ValueError('a different tool version already occupies the candidate')
        else:
            shutil.copytree(preview['source'], checked(candidate, prefix(manifest)))
            if inventory(candidate / prefix(manifest)) != manifest['files']:
                shutil.rmtree(candidate / prefix(manifest))
                raise ValueError('organized tool changed after final review')
            store['records'].append({'id': key, 'kind': 'artifact', 'title': manifest['title'],
                                     'confirmation_status': 'accepted', 'content': manifest})
            try:
                write_bytes(store_path, bytes_json(store))
            except Exception:
                shutil.rmtree(candidate / prefix(manifest))
                raise
        result = {'status': 'staged', 'operation': operation, 'decision': {
            'operation': 'archive-tool', 'target': 'records/store.json#' + key, 'sha256': digest_object(manifest)}}
        final_status = 'staged'
    try:
        with locked(task_dir(root, task)):
            value = catalog(root, task, identity)
            value['entries'][tool_id].update(status=final_status, archive=result)
            save_catalog(root, task, value)
    except OSError as error:
        result['catalog_sync_error'] = str(error)
        result['recovery'] = 'Retry the same approved archival; published versions and staged artifacts are idempotent.'
    return result


def library_entries(library):
    if not library.exists():
        return []
    index_path = checked(library, 'catalog.json')
    if not index_path.exists():
        return []
    result = []
    for item in load(index_path)['entries'].values():
        path = checked(library, relative_path(item['manifest']))
        manifest = load(path)
        validate_manifest(manifest)
        result.append({**manifest, 'status': 'archived', 'tool_root': str(path.parent / 'bundle')})
    return result


def find(root, identity, task=None, query='', library=None):
    framework = Path(__file__).resolve().parents[1]
    results = [{**item, 'scope': 'total', 'ownership': 'framework', 'status': 'built-in',
                'tool_root': str(framework), 'validation': {'status': 'limited', 'summary': 'Use the command help and task-specific validation.'}}
               for item in load(framework / 'references/tool-catalog.json')['entries']
               if item['audience'] == 'runtime' or identity.startswith('development:')]
    results += [{**item, 'scope': 'total', 'ownership': 'personal'} for item in library_entries(library or library_default())]
    if identity.startswith('development:'):
        results.extend({**item, 'scope': 'child'} for item in library_entries(root / 'development/tools'))
    else:
        latest = {}
        for record in artifacts(load(root / 'records/store.json')).values():
            item = record['content']
            if item['tool_id'] not in latest or item['version'] > latest[item['tool_id']]['version']:
                latest[item['tool_id']] = item
        results.extend({**item, 'scope': 'child', 'status': 'archived', 'tool_root': str(root / prefix(item))} for item in latest.values())
    if task:
        for item in catalog(root, task, identity)['entries'].values():
            status = item['status']
            if status in ('discarded', 'archived'):
                continue
            pending = item
            body = task_dir(root, task) / 'tmp' / item['tool_id']
            if status in ('organizing', 'staged'):
                organized = checked(task_dir(root, task), item['organized'])
                pending = {**item, **load(organized / 'proposal.json')}
                body = organized / 'bundle'
            if status == 'staged' and not identity.startswith('development:'):
                saved = artifacts(load(root / 'records/store.json'))
                key = f"tool-{item['tool_id']}-v{pending['version']}"
                if key in saved:
                    continue
            if 'selection' in item:
                pending = {**pending, 'value': item['selection']['value'], 'destination': item['selection']['destination']}
            results.append({**pending, 'status': status, 'scope': 'task', 'tool_root': str(body)})
    needle = normalize(query)
    matches = []
    for item in results:
        if needle not in normalize(' '.join(str(item.get(key, '')) for key in ('tool_id', 'title', 'purpose', 'background', 'dependencies'))):
            continue
        item['callable'] = item.get('value', 'reusable') != 'reference' and bool(item.get('entry'))
        item['usage_note'] = 'Use an existing execution tool within the task scope. Status and validation are not execution approval.'
        matches.append(item)
    return {'results': matches, 'coverage': {'scopes': ['total', 'child'] + (['current-task'] if task else []),
                                            'other_projects_scanned': False, 'bodies_read': False}}


def record_use(root, task, identity, tool_id, evidence):
    if evidence.get('result') not in ('passed', 'failed', 'not-run') or not evidence.get('summary'):
        raise ValueError('record actual result and verification scope')
    if not isinstance(evidence.get('command'), list):
        raise ValueError('record the actual command argv')
    for field in ('environment', 'inputs', 'tool_version'):
        if field not in evidence:
            raise ValueError('usage evidence requires ' + field)
    if not isinstance(evidence['inputs'], list):
        raise ValueError('usage inputs must be a list of identifiers or digests')
    for item in evidence['inputs']:
        if isinstance(item, dict) and 'sha256' in item and (not isinstance(item['sha256'], str) or len(item['sha256']) != 64 or any(char not in '0123456789abcdef' for char in item['sha256'])):
            raise ValueError('input sha256 must be an actual hexadecimal digest; otherwise record an identifier')
    folder = task_dir(root, task)
    with locked(folder):
        value = catalog(root, task, identity)
        item = value['entries'][tool_id]
        body = checked(folder, ('tmp/' + tool_id) if item['status'] != 'organizing' else item['organized'] + '/bundle')
        observation = {**evidence, 'files': inventory(body)}
        token = digest_object(observation)
        if evidence.get('supersedes') and evidence['supersedes'] not in item['uses'] and token not in item['uses']:
            raise ValueError('superseded observation must belong to this candidate')
        write_atomic(folder / 'evidence/uses' / (token + '.json'), encoded(observation))
        if evidence.get('supersedes') in item['uses']:
            item['uses'].remove(evidence['supersedes'])
        if token not in item['uses']:
            item['uses'].append(token)
        save_catalog(root, task, value)
    return {'evidence_id': token, 'executed_by_this_command': False}


def save_review(root, task, preview):
    folder = checked(task_dir(root, task), 'reviews/' + preview['preview_sha256'])
    write_atomic(folder / 'review.json', encoded(preview))
    lines = ['# 工具首次提报', '', '请分别选择保留价值、总 Skill／子 Skill 归属，或暂缓、删除。', '']
    for item in preview['items']:
        lines += ['## ' + item['title'], '', '工具 ID：' + item['tool_id'], '',
                  '用途：' + item['purpose'], '', '背景与限制：' + item['background'], '',
                  '当前验证：' + item['validation']['status'] + ' · ' + item['validation']['summary'], '',
                  '调用入口：' + json.dumps(item.get('entry', []), ensure_ascii=False), '',
                  '文件：' + ', '.join(file['path'] for file in item['files']), '',
                  '原始位置：' + ', '.join(file['path'] for file in item['source_files']), '',
                  '候选位置：' + str(task_dir(root, task) / 'tmp' / item['tool_id']), '',
                  '已登记使用证据：' + str(len(item.get('uses', []))) + ' 项', '']
    write_atomic(folder / 'review.md', '\n'.join(lines))
    return {**preview, 'review_file': str(folder / 'review.md')}


def project_summary(root, store):
    identity = load(root / 'state/project.json')['project_id']
    latest, pending, errors = {}, [], []
    for record in artifacts(store).values():
        item = record['content']
        if item['tool_id'] not in latest or item['version'] > latest[item['tool_id']]['version']:
            latest[item['tool_id']] = {**item, 'status': 'archived', 'scope': 'child', 'path': 'records/store.json'}
    parent = root / 'work/candidate-tools'
    if parent.exists():
        for folder in sorted(parent.iterdir()):
            if folder.is_symlink() or not folder.is_dir() or not (folder / 'catalog.json').exists():
                continue
            try:
                value = catalog(root, safe_id(folder.name), identity)
                for item in value['entries'].values():
                    if item['status'] in ('archived', 'discarded'):
                        continue
                    if item['status'] == 'staged' and item['archive']['decision']['target'].split('#', 1)[1] in artifacts(store):
                        continue
                    pending.append({**{key: item[key] for key in ('tool_id', 'title', 'purpose', 'status', 'validation')},
                        'task_id': folder.name, 'selection': item.get('selection', {}), 'scope': 'task',
                        'path': str((folder / 'catalog.json').relative_to(root))})
            except (OSError, ValueError, KeyError, TypeError) as error:
                errors.append({'task_id': folder.name, 'error': str(error)})
    return {'archived': list(latest.values()), 'pending': pending, 'unreadable': errors}


def check_task_reviews(live, draft):
    """Require an explicit disposition before closing tasks or archiving their results."""
    tasks = set()
    old_reports = reports(live)
    for key, record in reports(draft).items():
        if key in old_reports:
            continue
        origin = record['content'].get('origin', {})
        if 'returned_task' in origin or 'assignment_status' in origin:
            status = assignment_status(origin, live)
            if status == 'mismatch' or status != origin.get('assignment_status', status):
                raise ValueError('returned task assignment requires review')
            if status == 'matched':
                tasks.add(origin['assigned_from'])
        elif 'task_id' in origin:
            tasks.add(origin['task_id'])
    return tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    roots = parser.add_mutually_exclusive_group(required=True)
    roots.add_argument('--project-skill', type=Path)
    roots.add_argument('--workspace', type=Path)
    parser.add_argument('--task')
    parser.add_argument('--library-root', type=Path, default=library_default())
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('register')
    command.add_argument('--metadata', type=Path, required=True)
    command.add_argument('--source', action='append', required=True, help='SOURCE=RELATIVE_NAME')
    command = commands.add_parser('review'); command.add_argument('--save', action='store_true')
    command = commands.add_parser('screen'); command.add_argument('--decisions', type=Path, required=True)
    command = commands.add_parser('prepare'); command.add_argument('--id', required=True); command.add_argument('--version', type=int, default=1)
    command = commands.add_parser('archive-preview'); command.add_argument('--id', required=True)
    command = commands.add_parser('archive'); command.add_argument('--id', required=True); command.add_argument('--approved-preview-sha256', required=True); command.add_argument('--operation')
    command = commands.add_parser('find'); command.add_argument('--query', default='')
    command = commands.add_parser('record-use'); command.add_argument('--id', required=True); command.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    try:
        root, identity = context(args.project_skill or args.workspace, bool(args.workspace), args.command != 'find')
        library = args.library_root.expanduser().absolute()
        if args.command != 'find' and not args.task:
            raise ValueError('--task identifies the user-confirmed long task')
        if args.command == 'register':
            pairs = []
            for value in args.source:
                source, relative = value.rsplit('=', 1)
                pairs.append((Path(source).expanduser(), relative))
            result = register(root, args.task, identity, load(args.metadata), pairs)
        elif args.command == 'review':
            result = review_preview(root, args.task, identity)
            if args.save: result = save_review(root, args.task, result)
        elif args.command == 'screen': result = screen(root, args.task, identity, load(args.decisions))
        elif args.command == 'prepare': result = prepare(root, args.task, identity, args.id, args.version)
        elif args.command == 'archive-preview': result = archive_preview(root, args.task, identity, args.id, library)
        elif args.command == 'archive': result = archive(root, args.task, identity, args.id, library, args.approved_preview_sha256, args.operation)
        elif args.command == 'record-use': result = record_use(root, args.task, identity, args.id, load(args.evidence))
        else: result = find(root, identity, args.task, args.query, library)
        if args.project_skill and args.command in ('register', 'screen', 'prepare', 'archive'):
            from render_project_page import refresh_if_present
            result['project_page'] = refresh_if_present(root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
