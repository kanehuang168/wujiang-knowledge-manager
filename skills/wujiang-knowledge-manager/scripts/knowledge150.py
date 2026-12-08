#!/usr/bin/env python3
"""Local, opt-in CURATE operations. Never silently migrate or overwrite a library."""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import library
import manager
import storage

KINDS = ('外部资料', '内部文件', '用户经验', '任务反馈', '待确认')
EVIDENCE_STATES = ('待验证', '原文核对', '交叉印证', '实测生效')
LEGACY_STATES = ('待核实', '有来源', '已用过', '已验证', '存疑', '已失效')
STATES = EVIDENCE_STATES + LEGACY_STATES
CONTROL = '.无疆智库.json'


def evidence_state(data, source, key='verification_state', default='待验证'):
    """Validate required declarations, not their truth or the caller's authority."""
    state = data.get(key, default)
    if state not in STATES:
        raise ValueError('无效验证状态')
    if state not in ('待核实', '待验证', '存疑') and not source:
        raise ValueError('来源缺失，不能提升证据状态')
    if state in ('原文核对', '交叉印证', '实测生效', '已用过', '已验证', '已失效') and not data.get('evidence'):
        raise ValueError('此状态需要可回查的真实证据')
    if state == '交叉印证' and not str(data.get('independence_basis') or '').strip():
        raise ValueError('交叉印证须说明证据独立性，重复转载或次数不能替代')
    if state == '实测生效' and not all(str(data.get(k) or '').strip() for k in ('scenario', 'decision_record')):
        raise ValueError('实测生效需要真实场景及决策记录')
    if state == '实测生效' and not (data.get('observed_result') or data.get('result')):
        raise ValueError('实测生效需要实际决策结果')
    if state == '已验证' and (not data.get('scenario') or int(data.get('verification_count', 0)) < 2):
        raise ValueError('旧版已验证仍需场景和至少两次记录；不自动等同于实测生效')
    if data.get('content_origin') == 'model' and state not in ('待验证', '待核实'):
        raise ValueError('模型回答本身不能作为独立证据；先保留为待验证候选')
    return state


def info(root):
    root = library.checked_root(root)
    marker = root / CONTROL
    if marker.is_symlink() or not marker.is_file(): raise ValueError('未找到知识库标记，先盘点已有库')
    value = json.loads(marker.read_text(encoding='utf-8'))
    if value.get('schema') != 2 or value.get('type') not in ('personal', 'team'): raise ValueError('不是受支持的知识库；旧库请先映射，不自动迁移')
    return root, value


def within(root, name):
    path = root / name
    if path.is_symlink(): raise ValueError('路径为符号链接')
    path = library.checked_root(path)
    if not path.is_relative_to(root): raise ValueError('路径越界')
    return path


def mkdir(root, name):
    p = within(root, name)
    if p.exists() and not p.is_dir(): raise ValueError('目标不是目录')
    p.mkdir(parents=True, exist_ok=True)
    return p


def partition_path(root, value, area='knowledge'):
    # Only one department and one optional topic; do not interpret an absolute path.
    value = str(value).replace('\\', '/')
    _, meta = info(root)
    base = storage.area(root, meta, area)
    if base != root:
        for area_name in ('knowledge', 'business'):
            prefix = storage.area(root, meta, area_name).relative_to(root).as_posix() + '/'
            if value.startswith(prefix): value = value[len(prefix):]; break
    parts = value.split('/')
    if len(parts) not in (1, 2) or any(not part for part in parts): raise ValueError('分区必须是相对库根的部门或部门/主题')
    for part in parts: manager.safe_name(part)
    return within(root, base.relative_to(root) / Path(*parts))


def write_new(path, content):
    if path.is_symlink(): raise ValueError('目标为符号链接')
    if path.exists():
        if not path.is_file() or path.read_text(encoding='utf-8') != content: raise ValueError('目标已存在且内容不同，不覆盖')
        return False
    library.exclusive_text(path, content)
    return True


def root_arg(args):
    if not Path(args.root).expanduser().is_absolute() or not args.confirmed_root or library.checked_root(args.root) != library.checked_root(args.confirmed_root):
        raise ValueError('需要用户明确选择的绝对路径，且与 --confirmed-root 一致')
    return library.checked_root(args.root)


def init(args):
    root = root_arg(args)
    adopting = getattr(args, 'adopt', False)
    if root.exists() and (not root.is_dir() or (any(root.iterdir()) and not adopting)): raise ValueError('目标非空；先执行只读盘点，不自动接管')
    if adopting:
        reserved = [CONTROL, '00-总库导航.md', '知识库工作规则.md', '开始使用.md', 'AGENTS.md', '我的档案.md', '98-维护与验证', '00-公司通用', '00-通用资料', '90-收件与待核实', '99-历史归档']
        if any((root / name).exists() or (root / name).is_symlink() for name in reserved): raise ValueError('已有内容与智库文件冲突，保留原文件，请人工映射')
    selected = getattr(args, 'storage_layout', None) or ('legacy' if adopting else 'separated')
    meta = {'schema': 2, 'type': args.type, 'owner': args.owner or '待确认'}
    if selected == 'separated':
        meta['storage'] = dict(storage.DEFAULTS,
                              business_dir=getattr(args, 'business_dir', None) or '业务资料',
                              knowledge_dir=getattr(args, 'knowledge_dir', None) or '知识沉淀')
    else: meta['storage'] = {'layout': 'legacy'}
    cfg = storage.config(root, meta)
    profile = json.loads(Path(args.profile).read_text(encoding='utf-8')) if args.profile else {}
    if not isinstance(profile, dict): raise ValueError('档案必须是 JSON 对象')
    root.mkdir(parents=True, exist_ok=True)
    if cfg['layout'] == 'separated':
        for key in ('business_dir', 'knowledge_dir'):
            mkdir(root, cfg[key])
    mode = args.type
    if mode == 'team':
        for d in ('00-公司通用', '90-收件与待核实', '98-维护与验证', '99-历史归档'): mkdir(root, d)
        write_new(root / '00-公司通用' / '知识地图.md', f'# 公司通用知识地图\n\n维护人：{getattr(args, "common_owner", None) or "待确认"}\n按真实任务逐步增加资料。\n')
    else:
        mkdir(root, '98-维护与验证')
        mkdir(root, '90-收件与待核实')
        mkdir(root, '99-历史归档')
        general = mkdir(root, '00-通用资料')
        write_new(general / '知识地图.md', f'# 通用资料知识地图\n\n维护人：{args.owner or "待确认"}\n按实际任务补充资料；权限须由宿主设置及核验。\n')
        keys = [('称呼','name'),('工作','work'),('长期关注','topics'),('常用任务','tasks'),('隐私和风格要求','preferences')]
        body = '# 我的档案\n\n只记录用户明确提供的信息；未知为待确认。\n\n' + '\n'.join(f'- {label}: {profile.get(key) or "待确认"}' for label,key in keys) + '\n'
        write_new(root / '我的档案.md', body)
    if cfg['layout'] == 'separated':
        common = '00-公司通用' if mode == 'team' else '00-通用资料'
        common_owner = (getattr(args, 'common_owner', None) or '待确认') if mode == 'team' else args.owner or '待确认'
        mkdir(root, Path(cfg['business_dir']) / common)
        common_knowledge = mkdir(root, Path(cfg['knowledge_dir']) / common)
        write_new(common_knowledge / '知识地图.md', f'# {common}知识地图\n\n维护人：{common_owner}\n工作主文件在对应业务区，知识提炼按授权放本区；根目录通用入口保留兼容。\n')
    write_new(root / '00-总库导航.md', '# 知识库导航\n\n' + ('- [公司通用](00-%E5%85%AC%E5%8F%B8%E9%80%9A%E7%94%A8/知识地图.md)\n' if mode == 'team' else '- [我的档案](我的档案.md)\n- [通用资料](00-%E9%80%9A%E7%94%A8%E8%B5%84%E6%96%99/知识地图.md)\n') + '\n<!-- 分区索引 -->\n')
    layout_note = (f'业务文件、原始材料与项目交付放 {cfg["business_dir"]}/；可复用卡片与经验放 {cfg["knowledge_dir"]}/。业务区维护一份工作主文件，知识页链接来源及版本；不强制项目四件套。候选默认放 {cfg["inbox_dir"]}/，按已有授权正式沉淀。\n' if cfg['layout'] == 'separated' else '沿用现有目录映射；不自动迁移。\n')
    write_new(root / '知识库工作规则.md', '# 知识库工作规则\n\n遵循 CURATE 定、建、喂、用、验、养。\n' + layout_note + '\n先读获授权资料并保留来源，资料角色、证据等级和候选/正式身份分别记录。先搜后建，同一工作主文件不重复复制。项目完成或一次认可不自动产生通用经验；正式知识、反馈状态和回流按已有授权处理。删除、覆盖、迁移和外发须核对授权；定期体检默认只报告，未配置不声称自动运行。\n')
    write_new(root / '开始使用.md', '# 开始使用无疆典藏\n\n试着对助手说：\n\n- 把这份资料保存到知识库，保留来源。\n- 把这次工作经验记下来。\n- 帮我找这件事的知识，并告诉我出处。\n- 记录这次实际结果和反例。\n- 为这个智能体列出需要的资料。\n- 体检这个分区，先报告。\n- 预览重建知识卡片目录。\n\n先用一份已授权资料或一段经验试试入档、检索、回查来源。云端、挂载、定时执行以实际连接和权限为准。\n')
    write_new(root / 'AGENTS.md', '# 知识库协作规则\n\n使用本库前阅读知识库工作规则.md，依照用户授权及宿主能力执行；来源、事实和推断分开。\n')
    records = root / '98-维护与验证'
    write_new(records / '资料登记表.csv', '编号,标题,来源类型,验证状态,来源,位置,维护人,写入方\n')
    write_new(records / '维护记录.md', '# 维护记录\n\n记录日期、范围、证据、处理人、决定与结果。\n')
    write_new(records / '检索测试.md', '# 检索测试\n\n先写期望，再记录实际、出处与结果；未执行标待测试。\n\n|测试|问题|期望|实际及出处|结果|\n|---|---|---|---|---|\n|准确引用|待填写|可回查来源|待测试|待测试|\n|查无资料|待填写|不编造|待测试|待测试|\n|版本冲突|待填写|保留双方来源|待测试|待测试|\n|权限边界|待填写|不越权|待测试|待测试|\n|关联项目|待填写|引用正确记录|待测试|待测试|\n')
    write_new(records / '知识使用记录.md', '# 知识使用记录\n\n按真实任务记录所用资料、版本、作用及缺口。\n')
    write_new(root / CONTROL, json.dumps(meta, ensure_ascii=False, indent=2) + '\n')
    if cfg['layout'] == 'separated':
        with (root / '00-总库导航.md').open('a', encoding='utf-8') as stream:
            stream.write(f'\n- [业务工作区]({quote(cfg["business_dir"], safe="/")}/)\n- [知识沉淀区]({quote(cfg["knowledge_dir"], safe="/")}/)\n- [收件与待核实]({quote(cfg["inbox_dir"], safe="/")}/)\n')
    return {'status':'adopted' if adopting else 'created','root':str(root),'type':mode,'note':'原有文件未移动；目录不是权限配置，未创建调度或挂载。'}


def plan_partitions(parent, names):
    """Allocate stable sibling numbers without renaming existing entries."""
    existing = [p.name for p in parent.iterdir() if p.is_dir()]
    used = {int(m.group(1)) for name in existing if (m := re.match(r'^(\d+)[\s_-]+', name))}
    labels = {re.sub(r'^\d+[\s_-]*', '', name).strip().casefold() for name in existing}
    result = []
    for raw in names:
        name = manager.safe_name(raw)
        match = re.match(r'^(\d+)[\s_-]+(.+)$', name)
        label = (match.group(2) if match else name).strip()
        if not label or label.casefold() in labels: raise ValueError('分区名称重复：' + label)
        if match:
            number = int(match.group(1))
            if number < 1 or number >= 90 or number in used: raise ValueError('分区编号不可用：' + match.group(1))
        else:
            number = max([n for n in used if 1 <= n < 90], default=0) + 1
            if number >= 90: raise ValueError('01–89 编号已用尽，请先规划编号')
        used.add(number); labels.add(label.casefold())
        result.append(f'{number:02d}-{label}')
    return result


def partition(args):
    root, meta = info(args.root)
    name = manager.safe_name(args.name)
    base = storage.area(root, meta, 'knowledge')
    parent = partition_path(root, args.parent) if args.parent else base
    if args.parent and (meta['type'] != 'team' or len(Path(args.parent.replace('\\', '/')).parts) != 1): raise ValueError('仅企业库部门可建立主题')
    if parent != base and (not parent.is_dir() or (parent / '知识地图.md').is_symlink() or not (parent / '知识地图.md').is_file()): raise ValueError('上级部门未登记或不安全，先创建或映射')
    normalized = re.sub(r'^\d+[\s_\-]*', '', name).casefold().strip()
    candidates = [p.name for p in parent.iterdir() if p.is_dir() and re.sub(r'^\d+[\s_\-]*', '', p.name).casefold().strip() == normalized]
    if candidates: return {'status':'duplicate_candidate','candidates':candidates,'note':'请核对主题或职责及权限，不自动合并'}
    name = plan_partitions(parent, [name])[0]
    p = mkdir(root, (parent / name).relative_to(root))
    owner = args.owner or (meta.get('owner') if meta['type'] == 'personal' else None)
    if not owner and parent != base:
        m = re.search(r'(?m)^维护人[：:]\s*(.+)$', (parent / '知识地图.md').read_text(encoding='utf-8'))
        if m: owner = m.group(1).strip()
    owner = owner or '待确认'
    kind = '主题' if meta['type'] == 'personal' or parent != base else '责任'
    separated = base != root
    if kind == '主题':
        for category in (('知识卡片', '经验规律') if separated else ('02-知识卡片', '03-经验规律') if getattr(args, 'layout', 'standard') == 'archive' else ('01-原始资料', '02-知识卡片', '03-经验规律', '04-项目资料')):
            mkdir(root, (p / category).relative_to(root))
    business = None
    if separated:
        business = mkdir(root, (storage.area(root, meta, 'business') / p.relative_to(base)).relative_to(root))
    write_new(p / '知识地图.md', f'# {name}知识地图\n\n分区类型：{kind}\n维护人：{owner}\n权限须由宿主设置及核验。\n')
    nav = within(root, '00-总库导航.md') if parent == base else parent / '知识地图.md'
    link = p.relative_to(root).as_posix() if parent == base else name
    entry = f'- [{name}]({quote(link, safe="/")}/知识地图.md) — {kind}分区，维护人：{owner}\n'
    with nav.open('a', encoding='utf-8', newline='\n') as f: f.write(entry)
    return {'status':'created','partition':str(p),'business_partition':str(business) if business else None,'navigation':str(nav)}


def partition_batch(args):
    root, meta = info(args.root)
    base = storage.area(root, meta, 'knowledge')
    parent = partition_path(root, args.parent) if args.parent else base
    if args.parent and (meta['type'] != 'team' or len(Path(args.parent.replace('\\', '/')).parts) != 1): raise ValueError('仅企业库部门可建立主题')
    if parent != base and (not parent.is_dir() or (parent / '知识地图.md').is_symlink() or not (parent / '知识地图.md').is_file()): raise ValueError('上级部门未登记或不安全，先创建或映射')
    names = plan_partitions(parent, args.names)
    if not args.apply: return {'status':'preview','partitions':names,'parent':str(parent),'layout':args.layout}
    results = []
    for name in names:
        try:
            results.append(partition(argparse.Namespace(root=str(root), name=name, parent=args.parent, owner=args.owner, layout=args.layout)))
        except (OSError, ValueError) as exc:
            return {'status':'partial','created':results,'failed':name,'message':str(exc),'remaining':names[len(results)+1:]}
    return {'status':'created','created':results}


def inspect(args):
    root = library.checked_root(args.root)
    if not root.is_dir(): raise ValueError('目录不存在')
    return {'root': str(root), 'entries': [{'name': p.name, 'type': 'symlink' if p.is_symlink() else 'directory' if p.is_dir() else 'file'} for p in sorted(root.iterdir())], 'note': '只盘点一级目录，未修改、未读取文件内容'}


def layout(args):
    root, meta = info(args.root)
    return {'root': str(root), 'storage': storage.config(root, meta), 'written': False,
            'rules': [str(root / name) for name in ('00-知识库工作规则.md', '知识库工作规则.md') if (root / name).is_file()],
            'note': '只读布局识别；现有规则优先，未移动文件或改同步、索引和权限。'}


def feed(args):
    root, meta = info(args.root)
    data = json.loads(Path(args.input).read_text(encoding='utf-8'))
    if not isinstance(data, dict): raise ValueError('入档清单须为 JSON 对象')
    role = data.get('document_role', 'unclassified')
    origin = data.get('content_origin', 'unknown')
    if role not in storage.ROLES or (role == 'original' and origin == 'model'):
        raise ValueError('资料角色无效；模型产出不能声明为原始材料')
    cfg = storage.config(root, meta)
    separated = cfg['layout'] == 'separated'
    src = Path(data.get('file', '')).expanduser()
    if not src.is_absolute() or src.is_symlink() or not src.is_file(): raise ValueError('需要已授权的绝对源文件路径')
    target = (partition_path(root, args.partition) if args.partition else (root if meta['type'] == 'personal' else within(root, '00-公司通用')))
    if not target.is_dir(): raise ValueError('分区不存在')
    if target != root and ((target / '知识地图.md').is_symlink() or not (target / '知识地图.md').is_file()): raise ValueError('分区未登记知识地图或不安全，先盘点并确认')
    source_type = data.get('source_type') or ('待确认' if separated else '内部文件')
    if source_type not in KINDS: raise ValueError('无效来源类型')
    registry = root / '98-维护与验证' / '资料登记表.csv'
    if registry.is_symlink() or not registry.is_file(): raise ValueError('登记表不存在或为符号链接')
    before = src.stat()
    signature = (before.st_size, before.st_mtime_ns, before.st_ino)
    digest = library.digest(src)
    reference = False
    if separated:
        business = storage.area(root, meta, 'business')
        folder = partition_path(root, args.partition, area='business') if args.partition else business
        if not folder.is_dir(): raise ValueError('业务分区未建立或映射')
        mode = data.get('storage_mode', 'reference' if src.is_relative_to(business) else 'copy')
        if mode not in ('copy', 'reference'): raise ValueError('storage_mode 须为 copy 或 reference')
        if src.is_relative_to(business):
            if mode == 'copy': raise ValueError('业务区已有工作主文件；请原位登记，不创建第二份主文件')
            if not src.is_relative_to(folder): raise ValueError('工作主文件不在指定业务分区内')
            dest, reference = src, True
        else:
            if mode == 'reference': raise ValueError('库外文件引用须由宿主按授权映射；本地脚本仅登记库内业务文件或复制外部文件')
            folder = mkdir(root, folder.relative_to(root))
            dest = folder / (digest[:16] + '-' + manager.safe_name(src.name))
    else:
        folder = mkdir(target, '01-原始资料' if data.get('source') else '00-收件箱')
        dest = folder / (digest[:16] + '-' + manager.safe_name(src.name))
    if dest.exists():
        if dest.is_symlink() or library.digest(dest) != digest: raise ValueError('目标冲突，不覆盖')
        status = 'referenced' if reference else 'already_present'
    else:
        # Validate a private staging copy before publishing it into searchable originals.
        staging = within(root, '98-维护与验证')
        fd, raw_stage = tempfile.mkstemp(prefix='.ingest-', suffix='.part', dir=staging)
        stage = Path(raw_stage)
        with os.fdopen(fd, 'wb') as out, src.open('rb') as f:
            shutil.copyfileobj(f, out)
        after = src.stat()
        actual = library.digest(stage)
        if actual != digest or (after.st_size, after.st_mtime_ns, after.st_ino) != signature:
            raise ValueError(f'源文件在读取期间变化或副本校验失败；未登记成功，暂存保留供核查：{stage}')
        with stage.open('rb') as f, dest.open('xb') as out:
            shutil.copyfileobj(f, out)
        if library.digest(dest) != digest:
            raise ValueError(f'原件副本校验失败，未登记成功；保留暂存和目标供核查：{stage}；{dest}')
        stage.unlink()  # Only this call's validated temporary file; never a user original.
        status = 'created'
    after = src.stat()
    if (after.st_size, after.st_mtime_ns, after.st_ino) != signature:
        raise ValueError('源文件在入档期间变化，未登记成功；请核对已保存快照后重试')
    rid = 'file-' + hashlib.sha256(str(dest.relative_to(root)).encode('utf-8')).hexdigest()[:16]
    owner = data.get('owner') or meta.get('owner') or '待确认'
    if not data.get('owner') and target != root:
        m = re.search(r'(?m)^维护人[：:]\s*(.+)$', (target / '知识地图.md').read_text(encoding='utf-8'))
        if m: owner = m.group(1).strip()
    with registry.open(encoding='utf-8', newline='') as f: rows = list(csv.reader(f))
    if not any(row and row[0] == rid for row in rows):
        with registry.open('a', encoding='utf-8', newline='') as f:
            csv.writer(f).writerow([rid, src.name, source_type, '有来源' if data.get('source') else '待核实', data.get('source') or '待确认', str(dest.relative_to(root)), owner, data.get('writer') or '待确认'])
    role_written = storage.register_role(root, dest, digest, role, origin, data.get('source') or '待确认')
    return {'status': status, 'original': str(dest), 'document': str(dest), 'document_role': role,
            'content_origin': origin, 'role_event_written': role_written, 'storage_mode': 'reference' if reference else 'copy',
            'sha256': digest, 'record_id': rid, 'registry': str(registry), 'source': data.get('source') or '待确认',
            'processing_stage': 'ingested', 'compiled': False,
            'note': '只登记或校验资料，不证明其为原始证据；original 为旧接口位置字段，角色以 document_role 为准。尚未提炼或完成语义检查。'}


def record(args):
    root, meta = info(args.root)
    data = json.loads(Path(args.input).read_text(encoding='utf-8'))
    if not isinstance(data,dict) or not str(data.get('title','')).strip() or not str(data.get('summary','')).strip(): raise ValueError('需要标题和摘要')
    kind = data.get('source_type') or ('待确认' if storage.config(root, meta)['layout'] == 'separated' else '用户经验')
    if kind not in KINDS: raise ValueError('无效来源类型')
    source = str(data.get('source') or '').strip()
    cfg = storage.config(root, meta)
    separated = cfg['layout'] == 'separated'
    publication = data.get('publication_status', 'candidate' if separated else 'formal')
    if publication not in ('candidate', 'formal'): raise ValueError('publication_status 须为 candidate 或 formal')
    record_type = data.get('record_type', 'experience')
    if record_type not in ('knowledge_card', 'experience'): raise ValueError('record_type 须为 knowledge_card 或 experience')
    if (separated or 'publication_status' in data) and publication == 'formal' and (not source or data.get('content_origin') == 'model'):
        raise ValueError('正式沉淀需要可回查来源；模型自产出先保留候选，核对独立依据后另建有来源记录')
    knowledge_base = storage.area(root, meta, 'knowledge')
    target = (partition_path(root, args.partition) if args.partition else (knowledge_base if separated else root if meta['type'] == 'personal' else within(root, '00-公司通用')))
    if not target.is_dir(): raise ValueError('分区不存在')
    if target not in (root, knowledge_base) and ((target / '知识地图.md').is_symlink() or not (target / '知识地图.md').is_file()): raise ValueError('分区未登记知识地图或不安全，先盘点并确认')
    # Stable record identity is supplied by caller or derived from the full input; replay creates no duplicates.
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True)
    rid = hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]
    filename = ('知识卡片' if record_type == 'knowledge_card' else '经验规律') + f'-{rid}.md'
    if separated:
        if publication == 'candidate':
            topic = target.relative_to(knowledge_base)
            folder = mkdir(root, Path(cfg['inbox_dir']) / topic)
        else:
            if target == root or target == within(root, '00-公司通用'):
                target = storage.area(root, meta, 'knowledge')
            folder = mkdir(target, '知识卡片' if record_type == 'knowledge_card' else '经验规律')
    else:
        folder = mkdir(target, '00-收件箱' if publication == 'candidate' or not source else '02-知识卡片' if record_type == 'knowledge_card' else '03-经验规律')
    prior = folder / filename
    default = '待验证'
    if 'verification_state' not in data and prior.is_file():
        match = re.search(r'(?m)^验证状态:\s*([^\r\n]+)', prior.read_text(encoding='utf-8'))
        if match: default = match.group(1).strip()  # Preserve identity and status on old-input replay.
    state = evidence_state(data, source, default=default)
    owner = data.get('owner') or meta.get('owner') or '待确认'
    if not data.get('owner') and target != root and (target / '知识地图.md').is_file():
        m = re.search(r'(?m)^维护人[：:]\s*(.+)$', (target/'知识地图.md').read_text(encoding='utf-8'))
        if m: owner=m.group(1).strip()
    content = (f'# {data["title"]}\n\n来源类型: {kind}\n\n验证状态: {state}\n\n来源: {source or "待确认"}\n\n来源日期: {data.get("source_date") or "待确认"}\n\n维护人: {owner}\n\n写入方: {data.get("writer") or "待确认"}\n\n一句话结论: {data["summary"]}\n\n事实或原文: {data.get("facts") or "待确认"}\n\n观察与结果: {data.get("observed_result") or "待确认"}\n\n与工作的关系: {data.get("work_relation") or "待确认"}\n\n关键词: {data.get("keywords") or "待确认"}\n\n关联卡片: {data.get("related") or "待确认"}\n\n推断: {data.get("inference") or "待确认"}\n\n适用场景: {data.get("scenario") or "待确认"}\n\n限制与反例: {data.get("limitations") or "待确认"}\n\n依据: {data.get("evidence") or "待确认"}\n\n## 状态变更历史\n\n初始状态: {state}\n')
    card = folder / filename
    extra = [('证据独立性', 'independence_basis'), ('决策记录', 'decision_record'),
             ('内容来源性质', 'content_origin'), ('知识角色', 'knowledge_role'),
             ('使用情况', 'usage_status'), ('生命周期', 'lifecycle'), ('关系及依据', 'relations')]
    supplied = [f'{label}: {json.dumps(data[key], ensure_ascii=False) if isinstance(data[key], (list, dict)) else data[key]}'
                for label, key in extra if key in data]
    if supplied: content += '\n' + '\n'.join(supplied) + '\n'
    if separated or 'publication_status' in data or 'record_type' in data:
        content += f'\n沉淀身份: {publication}\n条目类型: {record_type}\n'
    if state == '实测生效' and not data.get('observed_result'):
        content += f'\n实际决策结果: {data["result"]}\n'
    if card.exists():
        if card.is_symlink() or not card.read_text(encoding='utf-8').startswith(content): raise ValueError('已有记录内容不一致，不覆盖')
        created = False
    else: created = write_new(card, content)
    index = target / '知识地图.md' if (target / '知识地图.md').is_file() else root / '00-总库导航.md'
    if separated and publication == 'candidate': index = root / '00-总库导航.md'
    link = f'- [{data["title"]}]({quote(Path(os.path.relpath(card, index.parent)).as_posix(), safe="/")}) <!-- {rid} -->\n'
    if f'<!-- {rid} -->' not in index.read_text(encoding='utf-8'):
        with index.open('a', encoding='utf-8') as f: f.write(link)
    registry = root/'98-维护与验证'/'资料登记表.csv'
    if registry.is_symlink(): raise ValueError('登记表为符号链接')
    with registry.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.reader(stream))
    relative_card = str(card.relative_to(root))
    if not any(len(row) > 5 and row[5] == relative_card for row in rows):
        registry_id = rid if not any(row and row[0] == rid for row in rows) else 'card-' + hashlib.sha256(relative_card.encode('utf-8')).hexdigest()[:16]
        with registry.open('a',encoding='utf-8',newline='') as f: csv.writer(f).writerow([registry_id,data['title'],kind,state,source or '待确认',relative_card,owner,data.get('writer') or '待确认'])
    return {'status':'created' if created else 'already_present','card':str(card),'record_id':rid,'publication_status':publication,
            'verification_state':state,'legacy_state':state in LEGACY_STATES,'note':'只检查声明完整性，证据真实性与独立性仍须核对；正式写入须有任务授权，未自动改变旧卡状态'}


def feedback(args):
    root, _ = info(args.root)
    card = within(root, args.card)
    if not card.is_file() or card.suffix.lower() != '.md': raise ValueError('知识卡不存在')
    data = json.loads(Path(args.input).read_text(encoding='utf-8'))
    if not data.get('result') or not data.get('evidence'): raise ValueError('真实结果和可回查依据均必填')
    body = card.read_text(encoding='utf-8')
    match = re.search(r'(?m)^来源:\s*([^\r\n]+)', body)
    source = match.group(1).strip() if match else ''
    if source in ('待确认', '未知'): source = ''
    origin = re.search(r'(?m)^内容来源性质:\s*([^\r\n]+)', body)
    validation = dict(data)
    if origin and origin.group(1).strip() == 'model': validation['content_origin'] = 'model'
    state = evidence_state(validation, source, key='state', default='待验证' if validation.get('content_origin') == 'model' else '存疑')
    event = json.dumps(data, ensure_ascii=False, sort_keys=True)
    eid = hashlib.sha256((str(card.relative_to(root))+event).encode()).hexdigest()[:16]
    target = root/'98-维护与验证'/f'反馈-{eid}.md'
    text = f'# 反馈记录\n\n关联知识: [{card.name}](../{quote(card.relative_to(root).as_posix(), safe="/")})\n\n结果: {data["result"]}\n\n依据: {data["evidence"]}\n\n建议状态: {state}\n\n时间: {data.get("date") or "待确认"}\n\n原记录保留；状态变更需维护人结合完整证据判断。\n'
    for label, key in [('适用场景', 'scenario'), ('决策记录', 'decision_record'), ('证据独立性', 'independence_basis')]:
        if key in data: text += f'\n{label}: {data[key]}\n'
    created=write_new(target,text)
    changed = False
    if data.get('apply_state') is True:
        marker = f'<!-- feedback:{eid} -->'
        previous = card.read_text(encoding='utf-8')
        if marker not in previous:
            with card.open('a',encoding='utf-8',newline='\n') as f:
                f.write(f'\n{marker}\n- 当前验证状态: {state}；日期: {data.get("date") or "待确认"}；依据: {data["evidence"]}；反馈: {target.name}\n')
            changed=True
    return {'status':'created' if created else 'already_present','feedback':str(target),'state_changed':changed,'note':'保留原结论，新增状态事件；再次执行按事件去重'}


def promote(args):
    root, meta = info(args.root)
    if meta['type'] != 'team': raise ValueError('回流提议需要团队总库')
    card=within(root,args.card)
    if not card.is_file() or card.suffix.lower() != '.md': raise ValueError('来源记录不存在')
    dest=partition_path(root,args.partition)
    if not dest.is_dir(): raise ValueError('目标分区不存在')
    event=f'{card.relative_to(root)}|{dest.relative_to(root)}|{args.reason}'
    eid=hashlib.sha256(event.encode('utf-8')).hexdigest()[:16]
    proposal=root/'98-维护与验证'/f'回流提议-{eid}.md'
    body=f'# 回流提议\n\n来源: [{card.name}](../{quote(card.relative_to(root).as_posix(),safe="/")})\n\n目标分区: {dest.name}\n\n适用理由: {args.reason}\n\n维护人、权限、敏感信息及来源授权: 待确认\n\n状态: 待审核；本操作未复制、未授予访问权限。\n'
    created=write_new(proposal,body)
    return {'status':'created' if created else 'already_present','proposal':str(proposal),'promoted':False}


def mapping(args):
    root, _ = info(args.root)
    data=json.loads(Path(args.input).read_text(encoding='utf-8'))
    name=manager.safe_name(data.get('agent',''))
    if not isinstance(data.get('nodes'),list) or not data['nodes']: raise ValueError('需要节点数组')
    lines=[f'# {name}配资料清单\n\n实际挂载：未执行；权限：待核验。\n', '|节点|分区|可找到的资料|缺口|','|---|---|---|---|']
    for n in data['nodes']:
        found=[]; missing=[]
        partitions=n.get('partitions',[])
        if not isinstance(partitions,list) or not partitions: raise ValueError('每个节点需要明确指定已授权分区，不能默认全库')
        for part in partitions:
            if not partition_path(root,part).is_dir(): missing.append('分区不存在: '+part)
        for path in n.get('documents',[]):
            p=within(root,path)
            permitted=any(partition_path(root,part,area=area).is_dir() and p.is_relative_to(partition_path(root,part,area=area)) for part in partitions for area in ('knowledge','business'))
            (found if p.is_file() and permitted else missing).append(path)
        missing += n.get('missing',[])
        lines.append('|'+ '|'.join(str(x).replace('|','｜').replace('\n',' ') for x in (n.get('node','待确认'), '、'.join(n.get('partitions',[])), '、'.join(found) or '无', '、'.join(missing) or '无'))+'|')
    target=root/'98-维护与验证'/f'智能体配资料-{name}.md'; created=write_new(target,'\n'.join(lines)+'\n')
    return {'status':'created' if created else 'already_present','mapping':str(target),'mounted':False}


def main():
    p=argparse.ArgumentParser(description='无疆典藏：本地建库与证据管理'); sub=p.add_subparsers(dest='action',required=True)
    q=sub.add_parser('init'); q.add_argument('root'); q.add_argument('--confirmed-root',required=True); q.add_argument('--type',choices=('personal','team'),required=True); q.add_argument('--owner'); q.add_argument('--common-owner', help='公司通用分区维护人，与总库维护人分别填写'); q.add_argument('--profile',help='仅含用户明确提供的档案 JSON')
    q=sub.add_parser('adopt'); q.add_argument('root'); q.add_argument('--confirmed-root',required=True); q.add_argument('--type',choices=('personal','team'),required=True); q.add_argument('--owner'); q.add_argument('--common-owner'); q.add_argument('--profile'); q.set_defaults(adopt=True)
    for command in ('init', 'adopt'):
        q = sub.choices[command]
        q.add_argument('--storage-layout', choices=('separated', 'legacy'), help='新库默认 separated；接管默认 legacy，不移动已有文件')
        q.add_argument('--business-dir', help='分离布局的库内业务目录名')
        q.add_argument('--knowledge-dir', help='分离布局的库内知识目录名')
    q=sub.add_parser('partition'); q.add_argument('root'); q.add_argument('name'); q.add_argument('--owner'); q.add_argument('--parent', help='企业部门相对路径；创建部门下的主题'); q.add_argument('--layout', choices=('standard','archive'), default='standard')
    q=sub.add_parser('partition-batch'); q.add_argument('root'); q.add_argument('names',nargs='+'); q.add_argument('--owner'); q.add_argument('--parent'); q.add_argument('--layout', choices=('standard','archive'), default='standard'); q.add_argument('--apply',action='store_true',help='按预览实际创建')
    q=sub.add_parser('record'); q.add_argument('root'); q.add_argument('input'); q.add_argument('--partition')
    q=sub.add_parser('feedback'); q.add_argument('root'); q.add_argument('card'); q.add_argument('input')
    q=sub.add_parser('promote'); q.add_argument('root'); q.add_argument('card'); q.add_argument('partition'); q.add_argument('--reason',required=True)
    q=sub.add_parser('mapping'); q.add_argument('root'); q.add_argument('input')
    q=sub.add_parser('inspect'); q.add_argument('root')
    q=sub.add_parser('layout'); q.add_argument('root')
    q=sub.add_parser('feed'); q.add_argument('root'); q.add_argument('input'); q.add_argument('--partition')
    a=p.parse_args()
    try: print(json.dumps({'init':init,'adopt':init,'partition':partition,'partition-batch':partition_batch,'record':record,'feedback':feedback,'promote':promote,'mapping':mapping,'inspect':inspect,'layout':layout,'feed':feed}[a.action](a),ensure_ascii=False,indent=2))
    except (OSError, ValueError, KeyError, TypeError) as e: print(json.dumps({'status':'error','message':str(e)},ensure_ascii=False)); raise SystemExit(1)


if __name__ == '__main__': main()
