#!/usr/bin/env python3
"""Local knowledge library bootstrap and conservative single-file ingestion.

All destinations are inside the explicit root. Never overwrite or remove files.
"""
import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

DIRS = ('00-收件箱', '01-原始资料', '02-知识卡片', '03-方法与流程', '04-项目与案例', '05-反馈与验证', '99-待核实')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def checked_root(raw):
    root = Path(raw).expanduser().absolute()
    for item in (root, *root.parents):
        if item.is_symlink():
            raise ValueError('库路径包含符号链接，请选择实际目录')
    return root


def subdir(root, name):
    p = root / name
    if p.is_symlink() or (p.exists() and not p.is_dir()):
        raise ValueError(f'目录不可安全使用: {p}')
    return p


def exclusive_text(path, text):
    with path.open('x', encoding='utf-8', newline='\n') as out:
        out.write(text)


def initialize(args):
    root = checked_root(args.root)
    if root.exists() and not root.is_dir():
        raise ValueError('目标不是目录')
    if root.exists() and any(p.name not in (*DIRS, '知识地图.md', '使用说明.md', '.无疆入档台账.jsonl') for p in root.iterdir()):
        raise ValueError('已有库请由宿主按现有结构映射；此脚本不向不明目录添加固定骨架')
    root.mkdir(parents=True, exist_ok=True)
    created, retained = [], []
    for name in DIRS:
        p = subdir(root, name)
        if p.exists():
            retained.append(str(p))
        else:
            p.mkdir()
            created.append(str(p))
    for name, content in {
        '知识地图.md': '# 知识地图\n\n按主题、典型问题、来源与待确认项维护。\n\n<!-- 无疆智库自动入档索引 -->\n',
        '使用说明.md': '# 使用说明\n\n新资料先保留原件；来源不明的材料留待核实。\n',
    }.items():
        p = root / name
        if p.is_symlink():
            raise ValueError(f'文件是符号链接: {p}')
        if p.exists(): retained.append(str(p))
        else: exclusive_text(p, content); created.append(str(p))
    return {'status': 'created', 'root': str(root), 'created': created, 'retained': retained}


def ingest(args):
    root = checked_root(args.root)
    raw = Path(args.file).expanduser().absolute()
    if raw.is_symlink() or not raw.is_file():
        raise ValueError('来源不是普通文件或是符号链接')
    originals, cards, pending = (subdir(root, x) for x in ('01-原始资料', '02-知识卡片', '99-待核实'))
    if not all(p.is_dir() for p in (originals, cards, pending)):
        raise ValueError('未找到必要目录；已有库请先由宿主映射，不要运行固定目录入档')
    sha = digest(raw)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', raw.name).strip(' .') or '资料'
    dest = originals / (sha[:16] + '-' + name)
    for p in originals.iterdir():
        if not p.is_symlink() and p.is_file() and digest(p) == sha and p != dest:
            return {'status': 'duplicate_candidate', 'source': str(raw), 'existing': str(p), 'sha256': sha,
                    'note': '内容相同不代表来源或用途相同；未删除、未覆盖，请人工核对来源。'}
    if dest.is_symlink(): raise ValueError('目标原件是符号链接')
    if dest.exists():
        if not dest.is_file() or digest(dest) != sha: raise ValueError('目标同名且内容不同；不覆盖')
    else:
        with raw.open('rb') as inp, dest.open('xb') as out:
            shutil.copyfileobj(inp, out)
    if digest(dest) != sha:
        raise ValueError(f'复制校验失败，保留目标供核查: {dest}')
    # The model supplies its summary and traceable source, not a guessed origin.
    source = (args.source or '').strip()
    summary = (args.summary or '').strip()
    owner = (getattr(args, 'owner', None) or '').strip()
    formal = bool(source and summary)
    prior_formal = cards / ('知识卡片-' + sha[:16] + '.md')
    if not formal and prior_formal.exists():
        return {'status': 'duplicate_candidate', 'source': str(raw), 'existing': str(prior_formal), 'sha256': sha,
                'note': '相同原件已有正式卡片，未新建待核实记录；请核对来源。'}
    card = (cards if formal else pending) / ('知识卡片-' + sha[:16] + '.md')
    title = raw.stem.replace('\n', ' ')
    content = (f'# {title}\n\n原件: [归档文件](../01-原始资料/{quote(dest.name)})\n\n'
               f'原件 SHA-256: {sha}\n\n来源: {source or "待确认"}\n\n'
               f'内容摘要（由整理者提供，需核对原文）: {summary or "待整理"}\n\n'
               f'来源日期: 待确认\n\n维护人: {owner or "待确认"}\n\n'
               f'信任状态: {"有来源，待核对" if formal else "待核实"}\n')
    card_status = 'created'
    try:
        exclusive_text(card, content)
    except FileExistsError:
        if card.is_symlink() or not card.is_file() or card.read_text(encoding='utf-8') != content:
            return {'status': 'conflict', 'original': str(dest), 'card': str(card), 'sha256': sha,
                    'note': '卡片已存在且内容不同，未覆盖，请人工核查。'}
        card_status = 'already_present'
    index = root / '知识地图.md'
    index_status = '未更新（缺少受管理标记）'
    if index.is_file() and not index.is_symlink():
        existing = index.read_text(encoding='utf-8')
        if '<!-- 无疆智库自动入档索引 -->' in existing:
            entry = f'[{title}]({quote(card.parent.name)}/{quote(card.name)})'
            if entry not in existing:
                with index.open('a', encoding='utf-8', newline='\n') as out:
                    out.write(f'\n- {entry} — {"有来源，待核对" if formal else "待核实"}\n')
                index_status = '已追加'
            else: index_status = '已存在'
    return {'status': ('already_present' if card_status == 'already_present' else ('archived' if formal else 'pending_verification')), 'original': str(dest),
            'card': str(card), 'sha256': sha, 'source': str(raw),
            'index_status': index_status,
            'note': '原件复制并校验；分类和摘要仍需宿主核对，未删除原文件。'}


def plan(args):
    root = checked_root(args.root)
    items = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    if not isinstance(items, list): raise ValueError('清单必须是 JSON 数组')
    result = []
    for item in items:
        try:
            if not isinstance(item, dict): raise ValueError('条目必须是对象')
            p = Path(item['file']).expanduser().absolute()
            if p.is_symlink() or not p.is_file(): raise ValueError('来源不是普通文件')
            sha = digest(p)
            matches = []
            directory = subdir(root, '01-原始资料')
            same_names = []
            if directory.is_dir():
                matches = [str(q) for q in directory.iterdir() if not q.is_symlink() and q.is_file() and digest(q) == sha]
                same_names = [str(q) for q in directory.iterdir() if not q.is_symlink() and q.is_file() and q.name.endswith('-' + p.name)]
            result.append({'file': str(p), 'sha256': sha, 'source': str(item.get('source') or ''),
                           'summary': str(item.get('summary') or ''), 'owner': str(item.get('owner') or ''), 'duplicate_candidates': matches, 'same_name_candidates': same_names,
                           'destination': str(directory / (sha[:16] + '-' + (re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', p.name).strip(' .') or '资料'))),
                           'classification': '有来源待核对' if item.get('source') and item.get('summary') else '待核实'})
        except (OSError, KeyError, ValueError) as exc:
            result.append({'file': str(item.get('file', '')) if isinstance(item, dict) else '', 'error': str(exc)})
    return {'status': 'preview', 'root': str(root), 'items': result, 'writes': False}


def apply_plan(args):
    document = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    if document.get('status') != 'preview' or document.get('writes') is not False or not isinstance(document.get('items'), list):
        raise ValueError('需要有效的预览清单')
    root = checked_root(document['root'])
    journal = root / '.无疆入档台账.jsonl'
    if journal.is_symlink(): raise ValueError('台账是符号链接')
    results = []
    for item in document['items']:
        try:
            if item.get('error'): raise ValueError(item['error'])
            path = Path(item['file'])
            if path.is_symlink() or not path.is_file() or digest(path) != item['sha256']:
                raise ValueError('源文件已变化或不可读取，请重新预览')
            obj = argparse.Namespace(root=str(root), file=str(path), source=item.get('source'), summary=item.get('summary'), owner=item.get('owner'))
            record = ingest(obj)
        except (OSError, ValueError, KeyError) as exc:
            record = {'status': 'error', 'source': item.get('file', ''), 'message': str(exc)}
        record['recorded_at'] = datetime.now(timezone.utc).isoformat()
        with journal.open('a', encoding='utf-8', newline='\n') as out:
            out.write(json.dumps(record, ensure_ascii=False) + '\n')
        results.append(record)
    return {'status': 'completed' if all(x['status'] not in ('error', 'conflict') for x in results) else 'partial',
            'journal': str(journal), 'items': results}


def main():
    parser = argparse.ArgumentParser(description='无疆典藏本地建库与单文件入档')
    sub = parser.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init'); init.add_argument('root')
    put = sub.add_parser('ingest'); put.add_argument('root'); put.add_argument('file')
    put.add_argument('--source', help='用户提供的可回查来源与定位'); put.add_argument('--summary', help='宿主读取原文后给出的摘要')
    put.add_argument('--owner', help='已明确的维护人，未知时留空')
    preview = sub.add_parser('plan'); preview.add_argument('root'); preview.add_argument('manifest')
    run = sub.add_parser('apply'); run.add_argument('plan')
    args = parser.parse_args()
    try:
        result = {'init': initialize, 'ingest': ingest, 'plan': plan, 'apply': apply_plan}[args.command](args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == '__main__': main()
