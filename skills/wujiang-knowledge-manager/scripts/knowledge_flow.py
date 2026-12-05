"""Local compilation receipts and read-only dependency review; no automatic rewrites."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import knowledge150 as k

JOURNAL = '.无疆入档台账.jsonl'  # Reuse the existing ingestion journal, not another knowledge authority.
OPERATION = 'knowledge-compile-v1'
STAGES = ('ingested', 'compiled', 'checked')


def fingerprint(path):
    return k.library.digest(path)


def events(root):
    journal = k.within(root, JOURNAL)
    if not journal.exists(): return []
    result = []
    with journal.open(encoding='utf-8-sig') as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip(): continue
            try: event = json.loads(line)
            except (ValueError, TypeError) as exc:
                raise ValueError(f'入档台账第 {number} 行损坏，不能将依赖检查视为通过') from exc
            if not isinstance(event, dict): raise ValueError(f'入档台账第 {number} 行不是对象')
            if event.get('operation') == OPERATION:
                if event.get('stage') not in STAGES or not isinstance(event.get('sources'), list) or not isinstance(event.get('pages'), list):
                    raise ValueError(f'编译台账第 {number} 行结构无效')
                result.append(event)
    return result


def file_refs(root, values):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError('来源及页面须为库内相对路径数组')
    result = []
    for name in values:
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('来源或页面路径越界')
        path = k.within(root, name)
        if not path.is_file(): raise ValueError('来源或页面不存在：' + name)
        rel = path.relative_to(root).as_posix()
        if any(x['path'] == rel for x in result): continue
        result.append({'path': rel, 'sha256': fingerprint(path)})
    return result


def preserve_dependencies(previous, pages, sources, data):
    """Partial updates retain prior dependencies and their recorded versions."""
    replace = data.get('replace_sources', False)
    if not isinstance(replace, bool): raise ValueError('replace_sources 须为布尔值')
    acknowledgements = data.get('acknowledged_source_removals', [])
    if not isinstance(acknowledgements, list) or any(not isinstance(x, str) for x in acknowledgements):
        raise ValueError('acknowledged_source_removals 须为已复核移除的来源路径数组')
    if acknowledgements and not replace: raise ValueError('移除依赖须显式 replace_sources 并说明复核依据')
    latest = {}
    for event in previous:
        if event['stage'] == 'ingested': continue
        for page in event['pages']: latest[page['path']] = event['sources']
    provided = {s['path'] for s in sources}
    missing = {}
    for page in pages:
        for source in latest.get(page['path'], []):
            if source['path'] not in provided:
                missing.setdefault(source['path'], set()).add(source['sha256'])
    if replace:
        if not str(data.get('review_notes') or '').strip() or not set(missing) <= set(acknowledgements):
            raise ValueError('替换完整依赖须逐项确认移除的历史来源并记录实际复核说明')
        return sources, [], sorted(set(acknowledgements))
    inherited = []
    for name, versions in sorted(missing.items()):
        if len(versions) != 1:
            raise ValueError('多页面的历史来源版本不同，须分开登记或实际重读后明确完整来源：' + name)
        # Do not re-hash an unlisted source: that would silently accept an unread revision.
        sources.append({'path': name, 'sha256': next(iter(versions))})
        inherited.append(name)
    return sources, inherited, []


def progress(args):
    root, _ = k.info(args.root)
    data = json.loads(Path(args.input).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('task_id'), str) or not data['task_id'].strip():
        raise ValueError('须沿用本次任务的 task_id')
    stage = data.get('stage')
    if stage not in STAGES: raise ValueError('处理阶段须为 ingested、compiled 或 checked')
    sources, pages = file_refs(root, data.get('sources')), file_refs(root, data.get('pages', []))
    if not sources: raise ValueError('须有实际存在的来源')
    if stage != 'ingested' and not pages: raise ValueError('编译或检查阶段须有实际知识页面')
    if {x['path'] for x in sources} & {x['path'] for x in pages}:
        raise ValueError('原件不能同时作为派生知识页')
    if any(Path(x['path']).suffix.lower() != '.md' for x in pages):
        raise ValueError('本地编译回执仅支持 Markdown 知识页')
    if stage == 'checked' and not str(data.get('review_notes') or '').strip():
        raise ValueError('检查阶段须说明实际检查和未覆盖范围')
    semantic = data.get('semantic_review', 'pending')
    if semantic not in ('pending', 'reviewed'): raise ValueError('语义复核须明确 pending 或 reviewed')
    if semantic == 'reviewed' and not data.get('review_notes'): raise ValueError('语义复核须有实际复核说明')
    acknowledged = data.get('acknowledged_changes', [])
    if not isinstance(acknowledged, list) or any(not isinstance(x, str) for x in acknowledged):
        raise ValueError('acknowledged_changes 须为已核对页面的路径数组')
    previous = events(root)
    sources, inherited, removals = preserve_dependencies(previous, pages, sources, data)
    if {x['path'] for x in sources} & {x['path'] for x in pages}:
        raise ValueError('继承后来源与派生页重叠，请按页面拆分登记，不能产生自依赖')
    event = {'operation': OPERATION, 'task_id': data['task_id'], 'stage': stage,
             'sources': sources, 'pages': pages, 'semantic_review': semantic,
             'review_notes': str(data.get('review_notes') or ''), 'remaining': data.get('remaining', [])}
    if not isinstance(event['remaining'], list): raise ValueError('remaining 须为未完成项数组')
    if inherited: event['inherited_sources'] = inherited
    if data.get('replace_sources'):
        event.update(replace_sources=True, acknowledged_source_removals=removals)
    identity = hashlib.sha256(json.dumps(event, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    same_task = [x for x in previous if x.get('task_id') == event['task_id']]
    last_sources = {x['path']: x['sha256'] for e in same_task for x in e['sources']}
    if any(s['path'] in last_sources and s['sha256'] != last_sources[s['path']] for s in sources):
        raise ValueError('同一任务的来源版本已经变化；保留旧回执，重新读取并开启新的处理轮次')
    # A re-run must not silently adopt pages changed since the task's last receipt.
    last_pages = {x['path']: x['sha256'] for e in same_task for x in e['pages']}
    protected = [x['path'] for x in pages if x['path'] in last_pages and last_pages[x['path']] != x['sha256']]
    if protected and not data.get('acknowledged_changes'):
        raise ValueError('已登记页面出现外部修改；先核对差异，不能静默接纳为重建结果：' + '、'.join(protected))
    if protected and not (set(protected) <= set(acknowledged) and data.get('review_notes')):
        raise ValueError('须逐页说明已核对的外部修改及复核依据')
    # A reviewed return to an older page version is a new event, not an old retry.
    duplicate = bool(same_task and same_task[-1].get('event_id') == identity)
    if args.apply and not duplicate:
        event.update(event_id=identity, recorded_at=datetime.now(timezone.utc).isoformat())
        journal = k.within(root, JOURNAL)
        with journal.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + '\n')
    return {'status': 'already_present' if duplicate else 'recorded' if args.apply else 'preview',
            'event_id': identity, 'stage': stage, 'semantic_review': semantic,
            'written': bool(args.apply and not duplicate), 'remaining': event['remaining'],
            'sources': sources, 'inherited_sources': inherited,
            'note': '继承项保留历史哈希，未自动重读或接受新版本；实际文件与调用方声明不证明业务正确，不改原件和知识页'}


def impact(args):
    root, _ = k.info(args.root)
    history = events(root)
    # Latest successful recipe for each output page; retain all source versions in history.
    latest = {}
    for event in history:
        if event['stage'] == 'ingested': continue
        for page in event['pages']:
            latest[page['path']] = {'page': page, 'sources': event['sources'], 'event_id': event.get('event_id')}
    changed = {}
    cache = {}
    def actual(name):
        if name not in cache:
            path = k.within(root, name)
            cache[name] = fingerprint(path) if path.is_file() else None
        return cache[name]
    for record in latest.values():
        for source in record['sources']:
            value = actual(source['path'])
            if value != source['sha256']:
                changed[source['path']] = 'missing' if value is None else 'content_changed'
    affected = {}
    # Propagate a dirty upstream page even while its on-disk bytes are still unchanged.
    for _ in range(len(latest) + 1):
        found = False
        for name, record in latest.items():
            causes = [s['path'] for s in record['sources'] if s['path'] in changed or s['path'] in affected]
            page_changed = actual(name) != record['page']['sha256']
            if causes or page_changed:
                item = {'path': name, 'status': 'needs_review', 'causes': causes,
                        'protected': page_changed, 'reason': '人工或外部修改待核对' if page_changed else '上游来源变化待复核',
                        'last_receipt': record['event_id']}
                if affected.get(name) != item: affected[name] = item; found = True
        if not found: break
    return {'changed_sources': [{'path': p, 'reason': r} for p, r in sorted(changed.items())],
            'affected': [v for _, v in sorted(affected.items())], 'tracked_pages': len(latest),
            'written': False, 'coverage': '仅覆盖本台账已登记的派生依赖；未登记不等于没有影响',
            'note': '只生成复核清单，不自动作废、删改、重跑或降权；人工编辑与外部修改无法仅凭哈希区分'}


def main():
    parser = argparse.ArgumentParser(description='无疆典藏：编译进度回执与来源变更检查')
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('progress'); p.add_argument('root'); p.add_argument('input'); p.add_argument('--apply', action='store_true')
    p = sub.add_parser('impact'); p.add_argument('root')
    args = parser.parse_args()
    try:
        print(json.dumps(globals()[args.action](args), ensure_ascii=False, indent=2)); return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False)); return 1


if __name__ == '__main__': raise SystemExit(main())
