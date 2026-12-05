#!/usr/bin/env python3
"""Copy-first knowledge organization; no model calls and no source mutation."""
import argparse, hashlib, json, os, re, sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def digest(data): return hashlib.sha256(data).hexdigest()
def hash_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()
def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def write_new(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as f: json.dump(data, f, ensure_ascii=False, indent=2)
def inside(path, root):
    try: path.relative_to(root); return True
    except ValueError: return False
def safe_rel(value):
    if not isinstance(value, str) or not value or '\\' in value or '\x00' in value: raise ValueError('路径必须是相对路径')
    p = PurePosixPath(value)
    if p.is_absolute() or any(x in ('..', '.') for x in p.parts) or ':' in value: raise ValueError('路径越界')
    return p
def resolve_file(root, rel):
    parts = safe_rel(rel).parts; p = root
    for part in parts:
        p = p / part
        if p.is_symlink(): raise ValueError('不跟随符号链接')
    if not inside(p.resolve(), root) or not p.is_file(): raise ValueError('文件不存在或越界')
    return p

def current_paths(root):
    paths=set()
    for folder, dirs, names in os.walk(root, followlinks=False):
        parent=Path(folder)
        for name in list(dirs):
            p=parent/name
            if p.is_symlink(): paths.add(p.relative_to(root).as_posix()); dirs.remove(name)
        paths.update((parent/name).relative_to(root).as_posix() for name in names)
    return paths

def inventory(source, output):
    root = Path(source).resolve(strict=True); out = Path(output).resolve()
    if not root.is_dir() or inside(out, root): raise ValueError('清单必须写到源目录之外')
    files=[]
    for folder, dirs, names in os.walk(root, followlinks=False):
        parent=Path(folder); dirs.sort(); names.sort()
        for name in list(dirs):
            p=parent/name
            if p.is_symlink(): files.append({'path':p.relative_to(root).as_posix(),'status':'blocked_symlink'}); dirs.remove(name)
        for name in names:
            p=parent/name;rel=p.relative_to(root).as_posix()
            try:
                if p.is_symlink() or not p.is_file(): files.append({'path':rel,'status':'blocked_symlink'});continue
                size=p.stat().st_size; files.append({'path':rel,'sha256':hash_file(p),'bytes':size,'status':'inventoried','type':p.suffix.lower() or 'no_extension'})
            except OSError: files.append({'path':rel,'status':'blocked_read'})
    result={'schema':'wujiang-organize-inventory-v1','source':str(root),'files':files}
    write_new(out,result); return {'inventory':str(out),'total':len(files),'blocked':sum(x['status']!='inventoried' for x in files)}

def inspect_plan(manifest_path, plan_path, destination):
    manifest=read_json(manifest_path); plan_bytes=Path(plan_path).read_bytes(); plan=json.loads(plan_bytes.decode('utf-8-sig'))
    if manifest.get('schema')!='wujiang-organize-inventory-v1' or plan.get('schema')!='wujiang-organize-plan-v1': raise ValueError('清单或方案格式不对')
    source=Path(manifest['source']).resolve(strict=True); dest=Path(destination).resolve()
    if inside(dest,source) or inside(source,dest): raise ValueError('目标必须与源目录分离')
    if dest.is_symlink(): raise ValueError('目标不能是符号链接')
    inventory={x['path']:x for x in manifest['files']}; entries=plan.get('entries'); assert isinstance(entries,list)
    if current_paths(source)!=set(inventory): raise ValueError('源目录项目有增减，请重新盘点')
    if plan.get('mode') not in ('preserve','refine') or plan.get('sample_approved') is not True: raise ValueError('需确认正文模式与样稿')
    if plan.get('inventory_sha256') != digest(Path(manifest_path).read_bytes()): raise ValueError('方案与原始清单不匹配')
    paths=set(); mapped=set(); rows=[]; planroot=Path(plan_path).resolve().parent
    for item in entries:
        target=safe_rel(item['target']).as_posix();key=target.casefold()
        if key in paths or target=='整理台账.json': raise ValueError('目标重复或占用台账')
        paths.add(key); sources=item.get('sources',[])
        if not isinstance(sources,list) or not sources or len(set(sources))!=len(sources): raise ValueError('每个输出需要唯一来源列表')
        source_hashes={}
        source_contents=[]
        for rel in sources:
            r=inventory.get(rel)
            if not r or r['status']!='inventoried': raise ValueError('来源不在可读清单')
            p=resolve_file(source,rel)
            if hash_file(p)!=r['sha256']: raise ValueError('源文件变化，请重新盘点')
            source_hashes[rel]=r['sha256'];source_contents.append(p.read_bytes() if plan['mode']=='preserve' else b'');mapped.add(rel)
        draft=resolve_file(planroot,item['draft']); raw=draft.read_bytes()
        if digest(raw)!=item.get('draft_sha256'): raise ValueError('整理稿变化，请重新确认')
        if Path(target).suffix.lower() not in ('.md','.txt'): raise ValueError('本工具只写 UTF-8 Markdown 或文本')
        raw.decode('utf8')
        if plan['mode']=='preserve' and any(content not in raw for content in source_contents): raise ValueError('保留原文模式要求完整保留每份来源的原始字节；拆分请人工审阅或选择其他流程')
        rows.append({'target':target,'sources':sources,'source_hashes':source_hashes,'draft':str(draft),'sha256':digest(raw)})
    sample=next((r for r in rows if r['target']==plan.get('sample_target')),None)
    if not sample or sample['sha256']!=plan.get('sample_sha256'): raise ValueError('样稿及已确认指纹不一致')
    exceptions=plan.get('exceptions',[]); exc={x['path']:x.get('reason','') for x in exceptions}
    if len(exc)!=len(exceptions) or any(not reason for reason in exc.values()) or not set(exc)<=set(inventory) or mapped & set(exc): raise ValueError('未处理项需有唯一原因，且不能同时处理')
    missing=set(inventory)-mapped-set(exc)
    if missing: raise ValueError('仍有来源没有安排或未处理原因: '+', '.join(sorted(missing)[:8]))
    return {'schema':'wujiang-organize-preview-v1','source':str(source),'destination':str(dest),'mode':plan['mode'],'plan_sha256':digest(plan_bytes),'inventory_sha256':digest(Path(manifest_path).read_bytes()),'entries':rows,'exceptions':exceptions,'source_count':len(inventory)}

def do_apply(preview, confirmed):
    if confirmed!=preview['plan_sha256']: raise ValueError('方案指纹与确认不一致')
    dest=Path(preview['destination']); source=Path(preview['source']);ledger=dest/'整理台账.json'
    if dest.exists() and not dest.is_dir(): raise ValueError('目标不是目录')
    if dest.exists() and any(dest.iterdir()) and not ledger.is_file(): raise ValueError('目标非空且没有本次台账')
    if dest.is_symlink(): raise ValueError('目标不能是符号链接')
    if ledger.exists():
        if ledger.is_symlink(): raise ValueError('台账不能是符号链接')
        state=read_json(ledger)
        if state.get('plan_sha256')!=confirmed or state.get('inventory_sha256')!=preview['inventory_sha256']: raise ValueError('目标属于其他方案')
    else:
        dest.mkdir(parents=True,exist_ok=True);state={'schema':'wujiang-organize-receipt-v1','plan_sha256':confirmed,'inventory_sha256':preview['inventory_sha256'],'source':str(source),'mode':preview['mode'],'planned_targets':[r['target'] for r in preview['entries']],'entries':[],'exceptions':preview['exceptions']};write_new(ledger,state)
    existing={x['target']:x for x in state['entries']}; blocked=[]; checked=[]
    for row in preview['entries']:
        try:
            p=dest
            for part in safe_rel(row['target']).parts:
                p=p/part
                if p.is_symlink(): raise ValueError('目标包含符号链接')
            if not inside(p.resolve(),dest.resolve()): raise ValueError('目标越界')
            if row['target'] in existing:
                if not p.is_file() or digest(p.read_bytes())!=row['sha256']: raise ValueError('已有结果变化')
                checked.append(row['target']);continue
            if p.exists(): raise ValueError('目标已存在')
            for rel,expected in row['source_hashes'].items():
                if hash_file(resolve_file(source,rel))!=expected: raise ValueError('写入前源文件发生变化')
            raw=Path(row['draft']).read_bytes()
            if digest(raw)!=row['sha256']: raise ValueError('整理稿变化')
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:f.write(raw)
            if digest(p.read_bytes())!=row['sha256']: raise ValueError('写后回读不一致')
            state['entries'].append({'target':row['target'],'sources':row['sources'],'sha256':row['sha256'],'status':'written_readback_semantic_review_pending'})
            tmp=dest/('.整理台账-'+str(os.getpid())+'.tmp')
            with tmp.open('x',encoding='utf8') as f:json.dump(state,f,ensure_ascii=False,indent=2)
            os.replace(tmp,ledger);checked.append(row['target'])
        except (ValueError,OSError) as exc: blocked.append({'target':row['target'],'reason':str(exc)})
    return {'ledger':str(ledger),'written_readback':len(checked),'blocked':blocked,'untreated':preview['exceptions'],'note':'回读只验证字节；正文完整和语义仍需人工验收'}

def verify(manifest_path, destination):
    manifest=read_json(manifest_path);dest=Path(destination).resolve(strict=True); state=read_json(dest/'整理台账.json'); source=Path(manifest['source']).resolve(strict=True)
    if state.get('schema')!='wujiang-organize-receipt-v1' or state.get('inventory_sha256')!=digest(Path(manifest_path).read_bytes()):raise ValueError('台账与清单不一致')
    source_changed=[];source_blocked=[];broken=[];passed=[]
    source_added=sorted(current_paths(source)-{x['path'] for x in manifest['files']})
    for x in manifest['files']:
        if x['status']!='inventoried':source_blocked.append(x['path']);continue
        try:
            if hash_file(resolve_file(source,x['path']))!=x['sha256']:source_changed.append(x['path'])
        except (OSError,ValueError): source_changed.append(x['path'])
    for row in state['entries']:
        try:
            p=resolve_file(dest,row['target']);raw=p.read_bytes()
            if digest(raw)!=row['sha256']: raise ValueError('目标内容变化')
            if p.suffix.lower()=='.md':
                for link in re.findall(r'(?<!!)\]\(([^)]+)\)',raw.decode('utf8')):
                    link=unquote(link.split('#')[0].split('?')[0].strip('<>'))
                    if not link or re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',link):continue
                    q=(p.parent/link).resolve()
                    if not inside(q,dest) or not q.exists():broken.append({'file':row['target'],'link':link})
            passed.append(row['target'])
        except (OSError,ValueError,UnicodeError):broken.append({'file':row['target'],'link':'文件缺失或内容变化'})
    pending=sorted(set(state.get('planned_targets',[]))-set(passed))
    return {'inventory_total':len(manifest['files']),'written_readback':len(passed),'pending_targets':pending,'pending_semantic_review':len(passed),'untreated':state['exceptions'],'source_changed':source_changed,'source_added':source_added,'source_blocked':source_blocked,'broken_or_unverified_links':broken,'note':'不检查 Obsidian 双链、远程链接或二进制内容；语义完整性需人工验收'}

def main():
    p=argparse.ArgumentParser(description='已有知识库整理：只读盘点、可核对方案、保留原件的分批写入和回读');sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('inventory');a.add_argument('source');a.add_argument('--output',required=True)
    a=sub.add_parser('preview');a.add_argument('inventory');a.add_argument('plan');a.add_argument('destination')
    a=sub.add_parser('apply');a.add_argument('inventory');a.add_argument('plan');a.add_argument('destination');a.add_argument('--confirmed-plan-sha',required=True)
    a=sub.add_parser('verify');a.add_argument('inventory');a.add_argument('destination')
    args=p.parse_args()
    try:
        if args.cmd=='inventory': result=inventory(args.source,args.output)
        elif args.cmd=='preview': result=inspect_plan(args.inventory,args.plan,args.destination)
        elif args.cmd=='apply': result=do_apply(inspect_plan(args.inventory,args.plan,args.destination),args.confirmed_plan_sha)
        else: result=verify(args.inventory,args.destination)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if result.get('blocked') or result.get('source_changed') or result.get('source_added') or result.get('pending_targets') or result.get('broken_or_unverified_links') else 0
    except (ValueError,OSError,KeyError,TypeError,AssertionError,UnicodeError,json.JSONDecodeError) as e:
        print(json.dumps({'error':str(e)},ensure_ascii=False),file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
