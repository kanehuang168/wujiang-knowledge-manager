#!/usr/bin/env python3
"""Read-only search and review, plus explicitly requested reversible local operations."""
import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote

import knowledge150 as k
import storage

MARK = '<!-- 无疆智库自动目录 v1 -->'
CARD_DIRS = {'02-知识卡片', '03-经验规律', '知识卡片', '经验规律', '知识卡', 'cards', 'experiences'}
SOURCE_DIRS = {'原始资料', '项目资料', '项目与案例', 'raw', 'projects', 'outputs', '业务资料'}
SKIP_DIRS = {'99-历史归档', '98-维护与验证', '90-收件与待核实', '00-收件箱', '.obsidian', 'node_modules'}


def scoped(root, name):
    p = k.within(root, name) if name else root
    if not p.is_dir(): raise ValueError('范围不存在')
    return p


def cards(root, scope):
    result = []
    _, meta = k.info(root)
    cfg = storage.config(root, meta)
    knowledge = storage.area(root, meta, 'knowledge')
    inbox = storage.area(root, meta, 'inbox') if cfg['layout'] == 'separated' else None
    for base, dirs, files in os.walk(scope, followlinks=False):
        p = Path(base)
        dirs[:] = [d for d in dirs if not (p / d).is_symlink() and d not in ('99-历史归档', '98-维护与验证', '90-收件与待核实', '00-收件箱', '.obsidian')]
        if p.name not in CARD_DIRS: continue
        if cfg['layout'] == 'separated' and (not p.is_relative_to(knowledge) or p.is_relative_to(inbox)): continue
        for name in sorted(files):
            f = p / name
            if f.suffix.lower() == '.md' and not f.is_symlink() and f.stat().st_size <= 5 * 1024 * 1024:
                try: text = f.read_text(encoding='utf-8')
                except UnicodeError: continue
                fields = dict(re.findall(r'(?m)^([^\n:：]{1,20})[：:]\s*(.+)$', text))
                if fields.get('沉淀身份') == 'candidate' or fields.get('知识角色') in ('经验候选', '任务产出', 'candidate', 'project_output'): continue
                changes = re.findall(r'(?m)^- 当前验证状态:\s*([^；\n]+)', text)
                if changes: fields['验证状态'] = changes[-1]
                title = next((x[2:].strip() for x in text.splitlines() if x.startswith('# ')), f.stem)
                result.append({'path': f.relative_to(root).as_posix(), 'title': title, 'summary': fields.get('一句话结论', fields.get('摘要', '待确认')), 'keywords': fields.get('关键词', '待确认'), 'state': fields.get('验证状态', '待确认'), 'source': fields.get('来源', '待确认'), 'publication_status': fields.get('沉淀身份', 'unclassified'), 'text': text})
    return sorted(result, key=lambda x: x['path'])


def index_text(root, scope):
    entries = cards(root, scope)
    lines = [MARK, '# 知识卡片目录', '', '此目录由无疆典藏生成；修改卡片后可重建。来源和状态须打开正文核对。', '']
    for c in entries:
        link = quote(Path(os.path.relpath(root / c['path'], scope)).as_posix(), safe='/')
        clean = lambda s: str(s).replace('\n', ' ').replace('|', '｜')
        lines += [f"- [{clean(c['title'])}]({link})｜{clean(c['summary'])}｜关键词：{clean(c['keywords'])}｜状态：{clean(c['state'])}｜来源：{clean(c['source'])}"]
    return '\n'.join(lines) + '\n', len(entries)


def index(args):
    root, meta = k.info(args.root); scope = scoped(root, args.scope)
    cfg = storage.config(root, meta)
    if cfg['layout'] == 'separated' and scope.is_relative_to(storage.area(root, meta, 'business')):
        return {'scope':str(scope),'cards':0,'changed':False,'written':False,
                'note':'业务区不生成知识卡片目录；请在已授权的知识区刷新索引，已有文件未改。'}
    target = scope / '知识卡片目录.md'
    if target.is_symlink(): raise ValueError('目录文件是符号链接')
    new, count = index_text(root, scope)
    old = target.read_text(encoding='utf-8') if target.exists() else None
    if old is not None and not old.startswith(MARK): raise ValueError('已有同名非自动目录，不能覆盖')
    changed = old != new
    if args.apply and changed:
        fd, temp = tempfile.mkstemp(prefix='.curate-index-', dir=scope)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f: f.write(new)
            os.replace(temp, target)
        finally:
            if os.path.exists(temp): os.unlink(temp)
    return {'scope': str(scope), 'index': str(target), 'cards': count, 'changed': changed, 'written': bool(args.apply and changed), 'preview': new if not args.apply else None}


def search(args):
    root, meta = k.info(args.root); scope = scoped(root, args.scope)
    cfg = storage.config(root, meta)
    business = storage.area(root, meta, 'business')
    inbox = storage.area(root, meta, 'inbox') if cfg['layout'] == 'separated' else None
    intent = getattr(args, 'intent', 'knowledge')
    if intent not in ('knowledge', 'project', 'verify'): raise ValueError('无效检索意图')
    query = args.query.strip()
    if not query: raise ValueError('查询词为空')
    entries = cards(root, scope); q = query.casefold()
    idx = scope / '知识卡片目录.md'; expected, _ = index_text(root, scope)
    current = idx.is_file() and not idx.is_symlink() and idx.read_text(encoding='utf-8') == expected
    first = [c for c in entries if q in (c['title']+' '+c['summary']+' '+c['keywords']).casefold()]
    full = [c for c in entries if q in c['text'].casefold()]
    matches = {c['path']: c for c in first + full}
    results = [dict({key: c[key] for key in ('path','title','summary','state','source','publication_status')}, kind='card') for c in matches.values()] if intent == 'knowledge' else []
    fallback = intent != 'knowledge' or not results or getattr(args, 'include_originals', False)
    warnings, unparsed = [], []
    if fallback:
        registered = storage.roles(root)
        def onerror(error): warnings.append({'path': str(error.filename or scope), 'reason': type(error).__name__})
        for base, dirs, files in os.walk(scope, followlinks=False, onerror=onerror):
            parent = Path(base)
            dirs[:] = [d for d in sorted(dirs) if not d.startswith('.') and d not in SKIP_DIRS and not (parent/d).is_symlink()]
            if inbox and parent.is_relative_to(inbox):
                dirs[:] = []; continue
            labels = {re.sub(r'^\d+[\s_-]*', '', part).casefold() for part in parent.relative_to(root).parts}
            if cfg['layout'] == 'separated':
                if not parent.is_relative_to(business): continue
            elif not labels.intersection(SOURCE_DIRS): continue
            for name in sorted(files):
                path = parent/name
                if name.startswith('.') or path.is_symlink(): continue
                relative = path.relative_to(root).as_posix()
                if path.suffix.lower() not in ('.md', '.txt'):
                    unparsed.append(relative); continue
                try:
                    k.within(root, relative)
                    if path.stat().st_size > 5*1024*1024:
                        warnings.append({'path':relative,'reason':'超过5MiB读取上限'}); continue
                    text = path.read_text(encoding='utf-8-sig')
                except (OSError, ValueError, UnicodeError) as exc:
                    warnings.append({'path':relative,'reason':type(exc).__name__}); continue
                position = text.casefold().find(q)
                if position >= 0:
                    metadata = registered.get(relative)
                    role, origin, role_basis = 'unclassified', 'unknown', 'unclassified'
                    if metadata:
                        if k.library.digest(path) == metadata.get('sha256'):
                            role, origin, role_basis = metadata['document_role'], metadata.get('content_origin', 'unknown'), 'registered_snapshot'
                        else: warnings.append({'path': relative, 'reason': '资料已变化，旧角色登记仅适用于历史版本；须重读核对'})
                    fields = dict(re.findall(r'(?m)^([^\n:：]{1,20})[：:][ \t]*(.+)$', text))
                    if not metadata and fields.get('资料角色') in storage.ROLES:
                        role, origin, role_basis = fields['资料角色'], fields.get('内容来源性质', 'unknown'), 'document_declaration'
                    if role == 'original' and origin == 'model':
                        role = 'project_output'
                        warnings.append({'path': relative, 'reason': '模型产出不能作为原始材料'})
                    kind = 'original' if role == 'original' else 'project_output' if role == 'project_output' else 'work_document' if role == 'work_document' else 'source_candidate'
                    results.append({'path':relative,'title':path.stem,'summary':text[max(0,position-80):position+len(query)+160],
                                    'state':'资料候选，未作证据等级判断','source':relative,'kind':kind,
                                    'document_role':role,'content_origin':origin,'role_basis':role_basis,
                                    'line':text[:position].count('\n')+1})
    return {'scope': str(scope), 'query': query, 'index_current': current,
            'intent':intent,'method':'按问题查知识或业务资料；角色与证据等级分开，未分类资料不冒充原件',
            'matches':results,'source_fallback':fallback,'warnings':warnings,'unparsed_sources':unparsed,
            'status':'matches_found' if results else 'no_readable_match',
            'limitations':'关键词未命中不证明资料不存在；未解析格式、权限、语义相关性和引用支持程度须由宿主核验。'}


def audit(args):
    root, meta = k.info(args.root); scope = scoped(root, args.scope)
    if storage.config(root, meta)['layout'] == 'separated' and scope.is_relative_to(storage.area(root, meta, 'business')):
        return {'scope':str(scope),'cards':0,'issues':[],'written':False,
                'limitations':'本操作只体检知识卡；业务区不要求知识索引，业务文件体检须另按授权检查。'}
    entries = cards(root, scope); issues = []
    expected, _ = index_text(root, scope); idx = scope / '知识卡片目录.md'
    if not idx.is_file() or idx.is_symlink() or idx.read_text(encoding='utf-8') != expected:
        issues.append({'type':'目录缺失或不同步','path':str(idx.relative_to(root)),'suggestion':'预览并重建自动目录','decision':'机械检查'})
    hashes = {}
    for c in entries:
        p = root / c['path']; digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest in hashes: issues.append({'type':'完全重复候选','path':c['path'],'evidence':hashes[digest],'suggestion':'核对权威版本','decision':'维护人判断'})
        else: hashes[digest] = c['path']
        if c['source'] in ('待确认', '无', ''): issues.append({'type':'来源待核实','path':c['path'],'suggestion':'补充可回查来源','decision':'维护人判断'})
        for link in re.findall(r'\]\(([^)]+)\)', c['text']):
            if link.startswith(('http:', 'https:', '#', 'mailto:')): continue
            dest = (p.parent / unquote(link.split('#')[0])).resolve()
            if not dest.is_relative_to(root) or not dest.exists(): issues.append({'type':'链接异常候选','path':c['path'],'evidence':link,'suggestion':'核查目标及权限','decision':'维护人判断'})
    return {'scope':str(scope),'cards':len(entries),'issues':issues,'written':False,'limitations':'仅检查识别范围内 UTF-8 Markdown 卡片；不判断语义冲突、失效、无使用或文件权限，不检查外链。'}


def archive(args):
    root, _ = k.info(args.root); source = k.within(root, args.file)
    if not source.is_file() or source.is_symlink(): raise ValueError('源文件不存在或为符号链接')
    if source.suffix.lower() != '.md' or source.parent.name not in CARD_DIRS: raise ValueError('只允许归档识别范围内知识卡')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    # Equal contents and filenames can occur in different responsibility partitions.
    # Bind each receipt to the source path so neither archive claims the other's origin.
    source_id = hashlib.sha256(source.relative_to(root).as_posix().encode('utf-8')).hexdigest()[:12]
    destdir = k.within(root,'99-历史归档'); dest = destdir / (source_id + '-' + digest[:16] + '-' + source.name)
    receipt = destdir / (source_id + '-' + digest[:16] + '-' + source.name + '.json')
    result = {'source':str(source),'archive':str(dest),'sha256':digest,'operation':'复制归档，原件保留','written':False}
    if not args.apply: return result
    destdir.mkdir(exist_ok=True)
    if dest.exists() and (dest.is_symlink() or hashlib.sha256(dest.read_bytes()).hexdigest() != digest): raise ValueError('归档目标冲突')
    if not dest.exists():
        with source.open('rb') as inp, dest.open('xb') as out: shutil.copyfileobj(inp,out)
    body = json.dumps({'source':source.relative_to(root).as_posix(),'archive':dest.relative_to(root).as_posix(),'sha256':digest},ensure_ascii=False,indent=2)+'\n'
    k.write_new(receipt,body); result['written']=True; result['receipt']=str(receipt)
    return result


def restore(args):
    root, _ = k.info(args.root); receipt = k.within(root,args.receipt)
    if not receipt.is_file() or receipt.parent != root / '99-历史归档': raise ValueError('无效归档回执')
    record=json.loads(receipt.read_text(encoding='utf-8')); src=k.within(root,record['archive']); dest=k.within(root,record['source'])
    if not src.is_file() or hashlib.sha256(src.read_bytes()).hexdigest()!=record['sha256']: raise ValueError('归档文件不存在或校验不符')
    if dest.exists():
        if not dest.is_file() or hashlib.sha256(dest.read_bytes()).hexdigest()!=record['sha256']: raise ValueError('原位置已有不同内容，不覆盖')
        return {'status':'already_present','path':str(dest),'written':False}
    if args.apply:
        if not dest.parent.is_dir(): raise ValueError('原目录不存在，请人工处理')
        with src.open('rb') as inp, dest.open('xb') as out: shutil.copyfileobj(inp,out)
    return {'status':'restored' if args.apply else 'preview','path':str(dest),'written':args.apply}


def supersede(args):
    root, _ = k.info(args.root)
    old=k.within(root,args.old); new=k.within(root,args.new)
    if old == new or any(not p.is_file() or p.is_symlink() or p.suffix.lower() != '.md' or p.parent.name not in CARD_DIRS for p in (old,new)):
        raise ValueError('需要两个不同的已存在知识卡')
    if not args.reason.strip() or not args.evidence.strip(): raise ValueError('替代理由与依据必填')
    event={'old':old.relative_to(root).as_posix(),'new':new.relative_to(root).as_posix(),'reason':args.reason,'evidence':args.evidence,'effective_date':args.date or '待确认'}
    eid=hashlib.sha256(json.dumps(event,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:16]
    receipt=root/'98-维护与验证'/f'替代关系-{eid}.md'
    body=('# 替代关系记录\n\n' + '\n'.join(f'{label}: {event[key]}' for label,key in [('原知识','old'),('替代知识','new'),('理由','reason'),('依据','evidence'),('生效日期','effective_date')])+'\n\n保留原卡；此记录不自动更改验证状态或权限。\n')
    created=k.write_new(receipt,body) if args.apply else False
    return {'status':'created' if created else 'already_present' if args.apply else 'preview','receipt':str(receipt),'written':created,'old_preserved':True}


def main():
    p=argparse.ArgumentParser(description='无疆典藏目录、检索与养护'); sub=p.add_subparsers(dest='action',required=True)
    for name in ('index','audit'):
        q=sub.add_parser(name); q.add_argument('root'); q.add_argument('--scope',default='')
        if name=='index': q.add_argument('--apply',action='store_true')
    q=sub.add_parser('search'); q.add_argument('root'); q.add_argument('query'); q.add_argument('--scope',default=''); q.add_argument('--intent',choices=('knowledge','project','verify'),default='knowledge'); q.add_argument('--include-originals',action='store_true',help='兼容旧接口：卡片依据不足时仍补查业务资料，不保证命中项为原件')
    q=sub.add_parser('archive'); q.add_argument('root'); q.add_argument('file'); q.add_argument('--apply',action='store_true')
    q=sub.add_parser('restore'); q.add_argument('root'); q.add_argument('receipt'); q.add_argument('--apply',action='store_true')
    q=sub.add_parser('supersede'); q.add_argument('root'); q.add_argument('old'); q.add_argument('new'); q.add_argument('--reason',required=True); q.add_argument('--evidence',required=True); q.add_argument('--date'); q.add_argument('--apply',action='store_true')
    a=p.parse_args()
    try: print(json.dumps(globals()[a.action](a),ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(json.dumps({'status':'error','message':str(e)},ensure_ascii=False)); raise SystemExit(1)


if __name__ == '__main__': main()
