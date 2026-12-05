"""Produce a repeatable offline inventory report without writing to the knowledge base."""
import argparse
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from scan import evaluate, scan


def markdown(report):
    lines = ['# 知识库机械体检', '', f"- 扫描目录：{report['root']}", f"- 读取 Markdown 文件：{report['markdown_files']}", '']
    lines.append(f"- 其他格式文件：{report.get('asset_file_total', 0)} 个，合计 {report.get('asset_mb_total', 0)} MB（占本次已统计体积 {report.get('binary_ratio', 0):.1%}，未读取项不计入）")
    lines.append(f"- 近名阈值：{report['near_name_threshold']}；比较 {report['near_name_comparisons']} 对；截断：{report['near_name_truncated']}")
    lines.append('')
    assets = report.get('non_text_assets') or []
    if assets:
        lines.extend(['## 其他格式文件构成', '', '| 类型 | 数量 | 体积(MB) |', '|---|---|---|'])
        for a in assets[:15]:
            lines.append(f"| {a['ext']} | {a['count']} | {a['mb']} |")
        lines.append('')
        mb_total = report.get('asset_mb_total', 0)
        share = (report.get('top_asset_mb', 0) / mb_total) if mb_total else 0
        if mb_total >= 5000 or share >= 0.6:
            lines.append("> 其他格式文件合计 %.0f MB，其中 %s 占 %.0f%%。建议评估媒体外置："
                         "请按实际索引、同步和备份需要决定。" % (
                             mb_total, report.get('top_asset_ext', '单一类型'), share * 100))
            lines.append('')
    states = report.get('dir_states') or []
    hollow = [d for d in states if d['state'] != 'Markdown及其他格式']
    if hollow:
        lines.extend(['## 目录状态（含未读取项与子目录）', '',
                      '| 目录 | 状态 | Markdown | 其他文件 |', '|---|---|---|---|'])
        for d in hollow[:40]:
            lines.append(f"| `{d['dir']}` | {d['state']} | {d['md']} | {d['assets']} |")
        if len(hollow) > 40:
            lines.append(f"| …另有 {len(hollow) - 40} 个 | | | |")
        lines.append('')
        only_asset = [d for d in hollow if d['state'] == '仅其他格式文件']
        if only_asset:
            lines.append(f"> 「仅其他格式文件」的 {len(only_asset)} 个目录**不是空目录**，早前版本漏统计非文本文件会把它们误判为空。")
            lines.append('')
    sections = [('完全相同内容候选', report['exact_duplicate_groups']), ('近似文件名候选', report['similar_name_candidates']), ('失效或需人工检查的相对链接', report['broken_or_unverified_links']), ('零入链候选', report['zero_inbound_candidates']), ('知识卡缺少来源字段', report['cards_missing_source']), ('未读取项', report['warnings'])]
    for title, entries in sections:
        lines.extend([f'## {title}', ''])
        if not entries: lines.append('- 无')
        else:
            for item in entries:
                value = json.dumps(item, ensure_ascii=False) if not isinstance(item, str) else item
                lines.append('- ' + value.replace('\n', ' '))
        lines.append('')
    lines.extend(['## 范围与限制', ''] + ['- ' + x for x in report['limitations']])
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description='本地知识库机械体检；只读、不联网、不自动修复')
    parser.add_argument('root', type=Path, help='授权读取的本地知识库目录')
    parser.add_argument('--format', choices=('json', 'markdown'), default='markdown')
    parser.add_argument('--near-threshold', type=float, default=0.85, help='文件名相似度候选阈值，0 至 1（默认 0.85）')
    args = parser.parse_args()
    if not 0 <= args.near_threshold <= 1:
        parser.error('--near-threshold 必须在 0 到 1 之间')
    try:
        report = evaluate(scan(args.root), args.near_threshold)
    except (OSError, ValueError) as error:
        print(f'无法扫描：{error}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.format == 'json' else markdown(report), end='\n' if args.format == 'json' else '')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
