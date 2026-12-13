#!/usr/bin/env python3
"""Read bounded AI context from existing project authority; never persist or accept content."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import sys

from project_binding import framework_root, require_binding
from render_project_views import load_inputs
from research_catalog import discussion_list, tree_record
from research_work import reports, report_path, regular_file, is_safe_id, delegation_context


def rules():
    data = json.loads((framework_root() / 'references/framework-map.json').read_text(encoding='utf-8'))
    return {
        'framework_version': data['framework_version'],
        'priority_semantics': data['priority_semantics'],
        'required': [{ 'id': item['id'], 'text': item.get('rule', item.get('purpose')) }
                     for group in ('roles', 'storage_invariants', 'governance_invariants')
                     for item in data[group] if item['load_priority'] == 'high'],
        'routes': [{key: item[key] for key in ('id', 'trigger', 'reference')}
                   for item in data['capabilities'] if item['load_priority'] == 'low'],
    }


def page(items, limit, offset):
    return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset,
            'next_offset': offset + limit if offset + limit < len(items) else None}


def project_working_note(text, contract):
    """Replace only the initializer's single identical contract block in the response."""
    note = {'text': text, 'contract_deduplicated': False}
    if not isinstance(contract, dict) or not contract:
        return note, None
    headers = re.findall(r'^Confirmed task contract[ \t]*\r?$', text, re.M)
    if not headers:
        return note, None
    blocks = list(re.finditer(
        r'^Confirmed task contract\r?\n\r?\n(?P<block>```json\r?\n(?P<body>.*?)\r?\n```)(?=\r?\n|\Z)',
        text, re.M | re.S))
    if len(headers) != 1 or len(blocks) != 1:
        return note, 'Task note contract section is ambiguous or unrecognized; original text retained for review.'
    block = blocks[0]
    def unique_keys(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate JSON key')
            value[key] = item
        return value
    try:
        parsed = json.loads(block['body'], object_pairs_hook=unique_keys)
    except ValueError:
        return note, 'Task note contract JSON is unreadable; original text retained for review.'
    canonical = lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    if canonical(parsed) != canonical(contract):
        return note, 'Task note contract differs from the current contract; original text retained for review.'
    note.update(text=text[:block.start('block')] + '[Same contract: see #/task/contract.]' + text[block.end('block'):],
                contract_deduplicated=True, contract_ref='#/task/contract')
    return note, None


def read_context(root, command='open', identifier=None, limit=10, offset=0):
    if limit < 1 or offset < 0:
        raise ValueError('limit must be positive and offset must be nonnegative')
    root = root.expanduser().resolve()
    binding = require_binding(root, write=False)
    project, board, store, registry = load_inputs(root)
    revision = project['revision']
    for value in (board, store, registry):
        if value['project_revision'] != revision:
            raise ValueError('project components have different revisions')
    if any(item.get('confirmation_status') != 'accepted' for item in store['records']):
        raise ValueError('formal store contains an unaccepted record')
    if any(item.get('confirmation_status') != 'accepted' for item in registry['sources']):
        raise ValueError('formal source registry contains an unaccepted item')
    by_id = {item['id']: item for item in store['records']}
    if len(by_id) != len(store['records']):
        raise ValueError('duplicate formal record ID')
    tree = tree_record(store)
    nodes = {item['node_id']: item for item in tree['content']['nodes']} if tree else {}
    if tree and len(nodes) != len(tree['content']['nodes']):
        raise ValueError('duplicate research node ID')
    archive = reports(store)
    tasks = []
    for priority, entries in board['tasks'].items():
        for entry in entries:
            record = by_id.get(entry['task_id'])
            if not record or record['kind'] != 'task':
                raise ValueError('task board references an unknown task')
            tasks.append({'id': record['id'], 'title': record['title'], 'priority': priority,
                          'status': entry['status']})
    result = {
        'project_id': project['project_id'], 'project_revision': revision,
        'project_name': project['project_name'],
        'binding': {key: binding.get(key) for key in ('status', 'read_allowed', 'write_allowed', 'issues', 'manager_framework_version')},
        'authority': 'read-only projection; accepted state/, records/, sources/ remain authoritative',
        'coverage': {'read': ['state/', 'records/store.json', 'sources/registry.json', 'binding metadata'],
                     'not_read': ['report bodies', 'original material bodies', 'other projects'],
                     'pagination': 'limit and offset apply independently to each returned index'},
        'issues': [],
    }
    def brief(node_id):
        node = nodes.get(node_id)
        if node is None:
            raise ValueError('unknown linked research node: ' + str(node_id))
        return {key: node.get(key) for key in ('node_id', 'title', 'parent_id')}

    def task_context(task_id):
        if not isinstance(task_id, str) or not task_id:
            raise ValueError('task ID must be a non-empty string')
        record = by_id.get(task_id)
        if not record or record['kind'] != 'task':
            raise ValueError('unknown task: ' + task_id)
        focus = project.get('current_focus') or {}
        contract = focus.get('task_contract') if focus.get('active_task_id') == task_id else None
        delegated = delegation_context(root, record, require_match=False)
        if delegated:
            if delegated['context_status'] != 'matched':
                result['issues'].append('Research context changed. Review with the sender before execution.')
            if contract and contract != delegated['contract']:
                result['issues'].append('Local and assigned contracts differ. Confirm scope before execution.')
            contract = contract or delegated['contract']
        folder = f'work/explorations/{task_id}' if is_safe_id(task_id) else None
        note = None
        if folder is None:
            result['issues'].append(f'Legacy task ID {task_id!r} cannot be used as a workspace path. '
                                    'Only formal data is shown. Preserve the original ID until a change is approved.')
            report = {'path': None, 'exists': None, 'status': 'workspace unavailable'}
        else:
            report = {'path': folder + '/report.md', 'exists': (root / folder / 'report.md').is_file(),
                      'status': 'pending work'}
        if folder and (root / folder / 'task.md').exists():
            projection, issue = project_working_note(
                regular_file(root, folder + '/task.md').read_text(encoding='utf-8'), contract)
            note = {'path': folder + '/task.md', 'status': 'working note; does not grant new authority',
                    **projection}
            if issue:
                result['issues'].append(issue)
        refs = record.get('content', {}).get('research_tree_refs', [])
        if not contract:
            result['issues'].append('No confirmed current task contract; do not infer scope from the task title or working note.')
        elif not isinstance(contract, dict) or any(key not in contract for key in ('expected_result', 'scope', 'non_goals', 'acceptance_evidence', 'allowed_side_effects', 'stop_condition')):
            result['issues'].append('Current task contract is incomplete; confirm missing constraints before execution.')
        return {'record': record, 'scheduling': next((t for t in tasks if t['id'] == task_id), None),
                'contract': contract, 'working_note': note, 'delegation': delegated,
                'report': report,
                'nodes': page([brief(ref['node_id']) for ref in refs], limit, offset)}

    if command == 'open':
        result['objective_contract'] = project['objective_contract']
        instructions = root / 'project-instructions.md'
        if instructions.exists():
            result['project_instructions'] = regular_file(root, 'project-instructions.md').read_text(encoding='utf-8')
        else:
            result['project_instructions'] = None
            result['issues'].append('project-instructions.md is missing; inspect legacy project instructions before work.')
        focus = project.get('current_focus')
        result['current_focus'] = focus
        active = (focus or {}).get('active_task_id')
        if active:
            result['task'] = task_context(active)
            result['current_focus'] = {key: value for key, value in focus.items() if key != 'task_contract'}
            result['current_focus']['task_contract_ref'] = '#/task/contract'
        else:
            result['task_choices'] = page(tasks, limit, offset)
        result['research_entry'] = {'tree_id': tree['id'] if tree else None,
                                    'roots': page([brief(key) for key, node in nodes.items() if not node.get('parent_id')], limit, offset)}
        result['discussion_work_files'] = sum(1 for _ in (root / 'work/discussions').glob('*.md'))
        result['discussion_work_files_meaning'] = 'saved working notes; processing status is available through the related node or review protocol'
        result['next_reads'] = {'node': 'read_context.py node --project-skill CHILD --id NODE',
                                'task': 'read_context.py task --project-skill CHILD --id TASK',
                                'search': 'search_project.py --project-skill CHILD --query TEXT --compact'}
    elif command == 'task':
        result['task'] = task_context(identifier)
        record = result['task']['record']
        if is_safe_id(identifier):
            ref = {'project_id': project['project_id'], 'task_id': identifier}
            if 'task_uid' in record:
                ref['task_uid'] = record['task_uid']
            result['assignment_ref'] = ref
    elif command == 'node':
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError('research node ID must be a non-empty string')
        if identifier not in nodes:
            raise ValueError('unknown research node: ' + identifier)
        node = nodes[identifier]
        result['node'] = node
        ancestors, seen, parent = [], {identifier}, node.get('parent_id')
        while parent:
            if parent in seen:
                raise ValueError('research parent cycle')
            seen.add(parent);ancestors.append(brief(parent));parent = nodes[parent].get('parent_id')
        result['ancestors'] = page(ancestors, limit, offset)
        result['dependencies'] = page([brief(key) for key in node.get('depends_on', [])], limit, offset)
        result['children'] = page([brief(key) for key, item in nodes.items() if item.get('parent_id') == identifier], limit, offset)
        linked_reports = [record for record in archive.values() if identifier in record['content']['nodes']]
        result['reports'] = page([{'id': record['id'], 'title': record['title'], 'path': report_path(record['id']),
                                   'previous': record['content'].get('previous'), 'origin': record['content'].get('origin')}
                                  for record in linked_reports], limit, offset)
        result['tasks'] = page([task for task in tasks if any(ref['node_id'] == identifier for ref in by_id[task['id']].get('content', {}).get('research_tree_refs', []))], limit, offset)
        source_ids = set(node.get('evidence_refs', []))
        for record in linked_reports:
            source_ids.update(record['content'].get('source_refs', []))
        result['materials'] = page([{'id': source['source_id'], 'title': source['title'], 'location': source.get('location')}
                                    for source in registry['sources'] if source['source_id'] in source_ids], limit, offset)
        result['discussions'] = page([{key: note[key] for key in ('id', 'title', 'path', 'status')}
                                      for note in discussion_list(root, store) if identifier in note['nodes']], limit, offset)
        result['coverage']['read'].append('discussion metadata and file digests, without note text')
    else:
        raise ValueError('unknown context command')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('rules')
    for name in ('open', 'node', 'task'):
        command = commands.add_parser(name)
        command.add_argument('--project-skill', type=Path, required=True)
        command.add_argument('--limit', type=int, default=10)
        command.add_argument('--offset', type=int, default=0)
        if name != 'open':
            command.add_argument('--id', required=True)
    args = parser.parse_args()
    try:
        result = rules() if args.command == 'rules' else read_context(args.project_skill, args.command, getattr(args, 'id', None), args.limit, args.offset)
        print(json.dumps({'ok': True, **result}, ensure_ascii=False, separators=(',', ':')))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
