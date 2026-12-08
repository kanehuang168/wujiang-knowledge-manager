"""Read-only, offline inventory of local Markdown knowledge bases (Python 3.10+)."""
from __future__ import annotations
import hashlib
import difflib
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

LINK = re.compile(r'!?\[[^\]]*\]\(([^)]+)\)|!?\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]')
SOURCE = re.compile(r'(?im)^\s*(?:[-*]\s*)?(?:来源|原文来源|source|source_url|原文链接)\s*[:：]\s*(.+?)\s*$')
MAX_BYTES = 5 * 1024 * 1024
SKIP_DIRS = {'.git', '__pycache__', '.obsidian', '.trash', '.smart-env',
             '.smtcmp_json_db', '.smtcmp_json_db_dir', 'node_modules', '.stfolder', '.venv'}


def scan(root: Path) -> dict:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError('知识库根路径必须是目录')
    files, warnings = {}, []
    assets = {}          # 扩展名 -> [数量, 字节]
    asset_paths = []
    dir_stats = {}       # 目录相对路径 -> [md 数, 其他文件数, 子目录数, 未读取数]
    def onerror(error):
        warnings.append({'path': str(error.filename or root), 'reason': type(error).__name__})
    for base, dirs, names in os.walk(root, followlinks=False, onerror=onerror):
        original_dir_count = len(dirs)
        keep = []
        for d in sorted(dirs):
            p = Path(base) / d
            if p.is_symlink():
                warnings.append({'path': p.relative_to(root).as_posix(), 'reason': '符号链接目录未读取'})
            elif d not in SKIP_DIRS and not d.startswith('.'):
                keep.append(d)
        dirs[:] = keep
        rel_dir = Path(base).relative_to(root).as_posix()
        stat = dir_stats.setdefault(rel_dir, [0, 0, original_dir_count, 0])
        for name in sorted(names):
            p = Path(base) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                stat[3] += 1
                warnings.append({'path': rel, 'reason': '符号链接未读取'})
                continue
            if p.suffix.lower() != '.md':
                # 非文本资产只统计数量与体积，不读内容（避免把大文件读入内存）
                try:
                    size = p.stat().st_size
                except OSError as e:
                    stat[3] += 1
                    warnings.append({'path': rel, 'reason': type(e).__name__})
                    continue
                ext = (p.suffix.lower() or '(无扩展名)')
                bucket = assets.setdefault(ext, [0, 0])
                bucket[0] += 1
                bucket[1] += size
                stat[1] += 1
                asset_paths.append(rel)
                continue
            stat[0] += 1
            try:
                if p.stat().st_size > MAX_BYTES:
                    stat[3] += 1
                    warnings.append({'path': rel, 'reason': '超过单文件读取上限 5 MiB'})
                    continue
                data = p.read_bytes()
                text = data.decode('utf-8-sig')
            except (OSError, UnicodeDecodeError) as e:
                stat[3] += 1
                warnings.append({'path': rel, 'reason': type(e).__name__})
                continue
            files[rel] = {'sha256': hashlib.sha256(data).hexdigest(), 'text': text}
    return {'root': str(root), 'files': files, 'warnings': warnings,
            'assets': assets, 'asset_paths': asset_paths, 'dir_stats': dir_stats}


def evaluate(inventory: dict, near_threshold: float = 0.85) -> dict:
    root = Path(inventory['root'])
    files = inventory['files']
    hashes, inbound, broken, source_missing = {}, {p: 0 for p in files}, [], []
    stems = {}
    for name in files:
        hashes.setdefault(files[name]['sha256'], []).append(name)
        stems.setdefault(Path(name).stem.casefold(), []).append(name)
    for name in inventory.get('asset_paths', []):
        stems.setdefault(Path(name).stem.casefold(), []).append(name)
    for name, record in sorted(files.items()):
        text = record['text']
        if any(re.sub(r'^\d+[\s_\-]*', '', part).casefold() in {'知识卡', '知识卡片', '经验规律', 'cards', 'experiences'} for part in Path(name).parts[:-1]) or Path(name).stem.startswith(('知识卡片-', '知识卡-', '经验规律-')):
            match = SOURCE.search(text)
            if not match or match.group(1).strip().strip('"\'') in {'', '待确认', '未知', 'null', 'None'}:
                source_missing.append(name)
        for match in LINK.finditer(text):
            if match.group(2):
                target = unquote(match.group(2).strip())
                if '/' in target or '\\' in target:
                    paths = [root / target, root / Path(name).parent / target]
                    paths += [p.with_suffix('.md') for p in list(paths) if not p.suffix]
                    candidates = sorted({p.resolve().relative_to(root).as_posix() for p in paths if p.resolve().is_relative_to(root) and p.is_file()})
                else:
                    candidates = stems.get(Path(target).stem.casefold(), [])
                    if Path(target).suffix: candidates = [p for p in candidates if Path(p).name.casefold() == target.casefold()]
                if len(candidates) == 1:
                    if candidates[0] in inbound: inbound[candidates[0]] += 1
                elif not candidates: broken.append({'file': name, 'target': match.group(2), 'kind': 'wikilink'})
                else: broken.append({'file': name, 'target': match.group(2), 'kind': 'ambiguous-wikilink'})
                continue
            raw = match.group(1).strip()
            if raw.startswith('<') and '>' in raw: raw = raw[1:raw.index('>')]
            else: raw = re.sub(r'\s+["\'][^"\']*["\']\s*$', '', raw)
            url = urlsplit(raw)
            if url.scheme or raw.startswith(('#', '//')) or not url.path: continue
            candidate = (root / Path(name).parent / unquote(url.path)).resolve()
            if not candidate.is_relative_to(root):
                broken.append({'file': name, 'target': raw, 'kind': 'outside-root-unchecked'})
            elif not candidate.exists():
                broken.append({'file': name, 'target': raw, 'kind': 'missing'})
            elif candidate.is_file() and candidate.relative_to(root).as_posix() in inbound:
                inbound[candidate.relative_to(root).as_posix()] += 1
    names = sorted(files)
    near, comparisons, truncated = [], 0, False
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            if comparisons >= 100_000:
                truncated = True
                break
            comparisons += 1
            a, b = Path(first).stem.casefold(), Path(second).stem.casefold()
            if a and b and difflib.SequenceMatcher(None, a, b).ratio() >= near_threshold:
                near.append({'files': [first, second], 'similarity': round(difflib.SequenceMatcher(None, a, b).ratio(), 3)})
        if truncated: break
    assets = inventory.get('assets') or {}
    dir_stats = inventory.get('dir_stats') or {}
    asset_total = sum(v[1] for v in assets.values())
    md_total = sum(len(f['text'].encode('utf-8')) for f in files.values())
    all_total = asset_total + md_total
    non_text = [{'ext': e, 'count': v[0], 'mb': round(v[1] / 1048576, 1)}
                for e, v in sorted(assets.items(), key=lambda x: -x[1][1])]
    # 目录空置分三档：真空 / 只有非文本 / 有非文本和文本
    dir_states = []
    for rel_dir, (md_n, asset_n, child_n, unknown_n) in sorted(dir_stats.items()):
        if unknown_n:
            state = '存在未读取项'
        elif not md_n and not asset_n and child_n:
            state = '仅含子目录'
        elif md_n and asset_n:
            state = 'Markdown及其他格式'
        elif md_n:
            continue
        elif asset_n:
            state = '仅其他格式文件'
        else:
            state = '真空'
        dir_states.append({'dir': rel_dir, 'state': state, 'md': md_n, 'assets': asset_n, 'subdirs': child_n, 'unreadable': unknown_n})
    return {
        'schema_version': 2, 'root': str(root), 'markdown_files': len(files),
        'exact_duplicate_groups': [v for _, v in sorted(hashes.items()) if len(v) > 1],
        'similar_name_candidates': near, 'near_name_threshold': near_threshold,
        'near_name_comparisons': comparisons, 'near_name_truncated': truncated,
        'broken_or_unverified_links': broken,
        'zero_inbound_candidates': [p for p, n in sorted(inbound.items()) if n == 0],
        'cards_missing_source': source_missing,
        'non_text_assets': non_text,
        'asset_file_total': sum(v[0] for v in assets.values()),
        'asset_mb_total': round(asset_total / 1048576, 1),
        'binary_ratio': round(asset_total / all_total, 3) if all_total else 0.0,
        'top_asset_ext': (non_text[0]['ext'] if non_text else ''),
        'top_asset_mb': (non_text[0]['mb'] if non_text else 0),
        'dir_states': dir_states,
        'warnings': inventory['warnings'],
        'limitations': ['只读本地文件：Markdown 读正文，其他格式只统计数量与体积，不解析内容。',
                        '零入链、相同内容及近名只表示候选，不代表无用或可删除；近名比较最多 100000 对。',
                        '普通链接、Markdown图片及双链嵌入检查本地路径；不判断图片内容、复杂嵌套Markdown或远程链接。',
                        '不能自动判断语义重复、知识冲突、资料是否过期或权利。',
                        '「真空目录」仅指无直接文件、无子目录且无未读取项；其他格式并不等于二进制。',
                        '体积和类型仅用于提示；媒体存放和阈值由用户决定。'],
    }
