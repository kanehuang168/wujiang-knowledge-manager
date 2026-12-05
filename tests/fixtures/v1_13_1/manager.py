#!/usr/bin/env python3
"""Create a local master library, responsibility partitions and traceable records."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import library

MARKER = '.无疆智库.json'


def safe_name(value):
    value = str(value).strip()
    if not value or value in ('.', '..') or re.search(r'[<>:"/\\|?*\x00-\x1f]', value) or value.endswith(('.', ' ')):
        raise ValueError('名称不安全，请使用普通文件夹名称')
    if value.upper().split('.')[0] in ('CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))):
        raise ValueError('名称不可使用系统保留名称')
    return value


def root_for(value):
    root = library.checked_root(value)
    marker = root / MARKER
    if marker.is_symlink() or not marker.is_file():
        raise ValueError('未找到总库标记；已有库请先由宿主盘点映射，不自动迁移')
    return root


def init(args):
    if not Path(args.root).expanduser().is_absolute() or not args.confirmed_root:
        raise ValueError('请先取得用户明确提供的绝对目标路径，并使用 --confirmed-root 原样传入；不能自行推断工作区路径')
    if library.checked_root(args.root) != library.checked_root(args.confirmed_root):
        raise ValueError('目标路径与用户明确提供的路径不一致')
    root = library.checked_root(args.root)
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ValueError('目标目录非空；请复用已有库并先映射，不覆盖')
    root.mkdir(parents=True, exist_ok=True)
    for name in ('00-公司通用', '90-收件与待核实', '98-维护与验证', '99-历史归档'):
        (root / name).mkdir(exist_ok=False)
    library.initialize(SimpleNamespace(root=str(root / '00-公司通用')))
    owner = (args.owner or '').strip() or '待确认'
    interval = (args.interval or '').strip() or '待确认'
    owner_cell = owner.replace('|', '｜').replace('\n', ' ').replace('\r', ' ')
    library.exclusive_text(root / '总库说明.md', f'# 总库说明\n\n公司通用为共享底座；按维护责任增加分区，智能体按任务和授权选择。\n\n维护人：{owner}\n维护周期：{interval}\n')
    library.exclusive_text(root / '分区登记.md', f'# 分区登记\n\n| 分区 | 维护人 | 权限 | 权威位置 |\n|---|---|---|---|\n| 00-公司通用 | {owner_cell} | 待确认 | 本目录 |\n')
    library.exclusive_text(root / '98-维护与验证' / '维护规则.md', f'# 维护规则\n\n维护人：{owner}\n维护周期：{interval}\n\n先检查报告，保留原件和冲突；语义判断及敏感操作由负责人决定。\n')
    library.exclusive_text(root / MARKER, json.dumps({'schema': 1, 'type': 'wujiang-master-library'}, ensure_ascii=False))
    return {'status': 'created', 'root': str(root), 'shared_partition': str(root / '00-公司通用')}


def partition(args):
    root = root_for(args.root)
    name = safe_name(args.name)
    if name in ('90-收件与待核实', '98-维护与验证', '99-历史归档'):
        raise ValueError('不能将系统目录作为分区')
    target = root / name
    registry = root / '分区登记.md'
    if registry.is_symlink() or not registry.is_file():
        raise ValueError('分区登记不存在或不安全，请先修复')
    if target.exists():
        raise ValueError('分区已存在，请先核对，不重复创建')
    result = library.initialize(SimpleNamespace(root=str(target)))
    library.exclusive_text(target / '分区说明.md', f'# {name}\n\n维护人: {args.owner or "待确认"}\n权限: {args.access or "待确认"}\n权威位置: 本分区；按实际权限配置。\n')
    def cell(value): return str(value or '待确认').replace('|', '｜').replace('\n', ' ').replace('\r', ' ')
    with registry.open('a', encoding='utf-8', newline='\n') as out:
        out.write(f'| {name} | {cell(args.owner)} | {cell(args.access)} | 本分区 |\n')
    return {'status': 'created', 'partition': str(target), 'owner': args.owner or '待确认', 'access': args.access or '待确认', 'files': result['created'], 'registry': str(registry), 'note': '文件夹不是权限控制，需由宿主配置并核验'}


def target_partition(root, value):
    target = root / safe_name(value)
    if target.is_symlink() or not target.is_dir() or not (target / '知识地图.md').is_file():
        raise ValueError('目标分区不存在或未初始化')
    library.checked_root(target)
    return target


def experience(args):
    root = root_for(args.root)
    target = target_partition(root, args.partition)
    data = json.loads(Path(args.record).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not str(data.get('title', '')).strip() or not str(data.get('summary', '')).strip():
        raise ValueError('经验记录至少需要 title 和 summary')
    # Source is a real, user-authorized conversation or document locator supplied by the host.
    source = str(data.get('source') or '').strip()
    fields = ('title', 'scenario', 'problem', 'summary', 'observed_result', 'limitations', 'source', 'owner')
    labels = ('标题', '适用场景', '问题', '经验摘要', '真实结果与依据', '限制及待确认', '来源与定位', '维护人')
    body = '\n\n'.join(f'{label}: {str(data.get(field) or "待确认").strip()}' for field, label in zip(fields, labels)) + '\n'
    payload = body.encode('utf-8')
    key = hashlib.sha256(payload).hexdigest()[:16]
    inbox = target / '00-收件箱'
    if inbox.is_symlink() or not inbox.is_dir(): raise ValueError('收件箱不存在或不安全')
    original = inbox / f'经验-{key}.md'
    if original.exists():
        if original.is_symlink() or original.read_bytes() != payload: raise ValueError('经验原件冲突，未覆盖')
    else: library.exclusive_text(original, body)
    result = library.ingest(SimpleNamespace(root=str(target), file=str(original), source=source, summary=str(data['summary']).strip(), owner=str(data.get('owner') or '').strip()))
    return {'status': result['status'], 'partition': str(target), 'record': result, 'note': '经验由宿主整理；无来源时保留待核实，未经验证不自动晋升为通用规则。'}


def mapping(args):
    root = root_for(args.root)
    data = json.loads(Path(args.mapping).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not data.get('agent') or not isinstance(data.get('nodes'), list) or not data['nodes']:
        raise ValueError('需要 agent 和非空 nodes 数组')
    for node in data['nodes']:
        if not isinstance(node, dict) or not node.get('node') or not isinstance(node.get('partitions'), list): raise ValueError('节点需要名称与分区数组')
        for name in node['partitions']: target_partition(root, name)
    normalized = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    name = safe_name(data['agent'])
    target = root / '98-维护与验证' / f'智能体配资料-{name}.json'
    if target.is_symlink(): raise ValueError('目标是符号链接')
    if target.exists():
        if target.read_text(encoding='utf-8') != normalized: raise ValueError('配置已存在且内容不同；未覆盖，请另存新版本')
        status = 'already_present'
    else: library.exclusive_text(target, normalized); status = 'created'
    return {'status': status, 'mapping': str(target), 'mounted': False, 'note': '仅保存配置清单；实际挂载须由宿主执行并验证权限。'}


def main():
    parser = argparse.ArgumentParser(description='无疆典藏总库与责任分区')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('init'); p.add_argument('root'); p.add_argument('--confirmed-root', help='用户明确提供并授权的绝对路径，不得自行猜测'); p.add_argument('--owner', help='已明确的总库维护人'); p.add_argument('--interval', help='已明确的维护周期')
    p = sub.add_parser('partition'); p.add_argument('root'); p.add_argument('name'); p.add_argument('--owner'); p.add_argument('--access')
    p = sub.add_parser('experience'); p.add_argument('root'); p.add_argument('partition'); p.add_argument('record')
    p = sub.add_parser('mapping'); p.add_argument('root'); p.add_argument('mapping')
    args = parser.parse_args()
    try:
        print(json.dumps({'init': init, 'partition': partition, 'experience': experience, 'mapping': mapping}[args.command](args), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == '__main__': main()
