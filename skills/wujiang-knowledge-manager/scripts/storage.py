"""Storage roles and read-only layout mapping; existing libraries are never migrated."""
import hashlib
import json
from pathlib import Path

import library

DEFAULTS = {'layout': 'separated', 'business_dir': '业务资料',
            'knowledge_dir': '知识沉淀', 'inbox_dir': '90-收件与待核实'}
ROLES = ('original', 'work_document', 'project_output', 'unclassified')
JOURNAL = '.无疆入档台账.jsonl'


def inside(root, value):
    value = str(value).replace('\\', '/')
    path = Path(value)
    if not value or path.is_absolute() or '..' in path.parts or ':' in value:
        raise ValueError('存储路径须为库内相对路径')
    result = library.checked_root(root / path)
    if result == root or not result.is_relative_to(root):
        raise ValueError('存储路径越界或指向库根')
    return result


def config(root, meta):
    value = meta.get('storage')
    if value is None:
        # Recognize the already adopted layout without modifying its marker or rules.
        if all((root / DEFAULTS[k]).is_dir() for k in ('business_dir', 'knowledge_dir')):
            value = dict(DEFAULTS, detected=True)
        else:
            return {'layout': 'legacy'}
    if not isinstance(value, dict) or value.get('layout') not in ('legacy', 'separated'):
        raise ValueError('无效存储配置；先只读盘点和映射')
    if value['layout'] == 'legacy': return {'layout': 'legacy'}
    result = dict(DEFAULTS, **value)
    paths = [inside(root, result[k]) for k in ('business_dir', 'knowledge_dir', 'inbox_dir')]
    for i, path in enumerate(paths):
        if path.parts[len(root.parts)] in ('98-维护与验证', '99-历史归档', '.obsidian'):
            raise ValueError('业务、知识和收件路径不能占用维护或历史目录')
        if any(path.is_relative_to(other) or other.is_relative_to(path) for other in paths[i+1:]):
            raise ValueError('业务、知识和收件路径不能重叠')
    return result


def area(root, meta, name):
    cfg = config(root, meta)
    return inside(root, cfg[name + '_dir']) if cfg['layout'] == 'separated' else root


def role_events(root):
    path = root / JOURNAL
    if path.is_symlink(): raise ValueError('入档台账是符号链接')
    if not path.exists(): return []
    records = []
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip(): continue
        try: event = json.loads(line)
        except ValueError as exc: raise ValueError(f'入档台账第 {number} 行损坏') from exc
        if not isinstance(event, dict): raise ValueError('入档台账事件不是对象')
        if event.get('operation') == 'document-role-v1': records.append(event)
    return records


def register_role(root, path, digest, role, origin, source):
    if role not in ROLES: raise ValueError('无效资料角色')
    if origin == 'model' and role == 'original':
        raise ValueError('模型任务产出不能声明为原始材料')
    event = {'operation': 'document-role-v1', 'path': path.relative_to(root).as_posix(),
             'sha256': digest, 'document_role': role, 'content_origin': origin,
             'source': source}
    event['event_id'] = hashlib.sha256(json.dumps(event, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    previous = role_events(root)
    latest = next((e for e in reversed(previous) if e.get('path') == event['path']), None)
    if latest and latest.get('event_id') == event['event_id']: return False
    with (root / JOURNAL).open('a', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + '\n')
    return True


def roles(root):
    return {e['path']: e for e in role_events(root)}
