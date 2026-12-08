"""Isolated runtime regression; no provider/model calls or actual user-library writes."""
import argparse
import csv
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.dont_write_bytecode = True
parser = argparse.ArgumentParser()
parser.add_argument('--skill-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'skills/wujiang-knowledge-manager')
args, rest = parser.parse_known_args()
SKILL = args.skill_dir.resolve()
sys.path.insert(0, str(SKILL / 'scripts'))
import knowledge150 as k
import curate_tools as c
import scan

BASE = Path(__file__).resolve().parent / '.test-work'
BASE.mkdir(parents=True, exist_ok=True)


class DiancangTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='case-', dir=BASE))
        self.root = self.work / 'library'
        k.init(NS(root=str(self.root), confirmed_root=str(self.root), type='personal',
                  owner='合成维护人', common_owner=None, profile=None, storage_layout='legacy'))

    def request(self, data, name='input.json'):
        p = self.work / name
        p.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return p

    def record(self, **values):
        data = dict(title='合成卡片', summary='可核对结论', source='合成原文', keywords='测试关键词')
        data.update(values)
        return k.record(NS(root=str(self.root), input=str(self.request(data)), partition=None))

    def test_feed_detects_source_change_before_copy(self):
        source = self.work / 'original.txt'
        source.write_bytes(b'old-snapshot')
        request = self.request({'file': str(source), 'source': '合成来源'})
        original = k.manager.safe_name
        def edit(value):
            if value == source.name:
                source.write_bytes(b'new-source-during-copy')
            return original(value)
        with patch.object(k.manager, 'safe_name', edit):
            with self.assertRaises(ValueError):
                k.feed(NS(root=str(self.root), input=str(request), partition=None))
        with (self.root/'98-维护与验证/资料登记表.csv').open(encoding='utf-8') as stream:
            self.assertEqual(len(list(csv.reader(stream))), 1)

    def test_feed_normal_and_repeat(self):
        source = self.work / 'original.txt'; source.write_bytes(b'stable-snapshot')
        request = self.request({'file': str(source), 'source': '合成来源'})
        a = NS(root=str(self.root), input=str(request), partition=None)
        first = k.feed(a); second = k.feed(a)
        self.assertEqual(hashlib.sha256(Path(first['original']).read_bytes()).hexdigest(), first['sha256'])
        self.assertEqual(second['status'], 'already_present')
        self.assertEqual(second['record_id'], first['record_id'])

    def test_four_state_support_and_idempotence(self):
        first = self.record(verification_state='原文核对', evidence='合成来源第一段已逐项核对')
        second = self.record(verification_state='原文核对', evidence='合成来源第一段已逐项核对')
        self.assertEqual(first['verification_state'], '原文核对')
        self.assertEqual(second['status'], 'already_present')
        with self.assertRaises(ValueError):
            self.record(verification_state='交叉印证', evidence='重复转载两次')
        good = self.record(verification_state='交叉印证', evidence='原件与实践记录',
                           independence_basis='一手文件与独立的实际使用记录相互支持')
        self.assertEqual(good['verification_state'], '交叉印证')

    def test_effective_state_requires_decision_result(self):
        with self.assertRaises(ValueError):
            self.record(verification_state='实测生效', evidence='只有一次点赞')
        good = self.record(verification_state='实测生效', evidence='合成决策记录与结果',
                           scenario='隔离演示', decision_record='合成决策编号', observed_result='实际结果仅为测试夹具')
        self.assertEqual(good['verification_state'], '实测生效')

    def test_raw_only_answer_is_found(self):
        folder=self.root/'01-原始资料'; folder.mkdir()
        (folder/'source.md').write_text('# 原件\n\n原件独有QF278\n', encoding='utf-8')
        result=c.search(NS(root=str(self.root), scope='', query='原件独有QF278'))
        self.assertTrue(result['matches'])
        self.assertEqual(result['matches'][0]['kind'], 'source_candidate')
        self.assertEqual(result['source_fallback'], True)

    def test_original_search_scope_is_respected(self):
        k.partition(NS(root=str(self.root), name='范围甲', parent=None, owner=None, layout='standard'))
        k.partition(NS(root=str(self.root), name='范围乙', parent=None, owner=None, layout='standard'))
        folders=sorted(self.root.glob('0[12]-*'))
        target=next(p for p in folders if '范围乙' in p.name)
        (target/'01-原始资料/private.md').write_text('其他分区独有词', encoding='utf-8')
        selected=next(p for p in folders if '范围甲' in p.name)
        result=c.search(NS(root=str(self.root), scope=selected.name, query='其他分区独有词'))
        self.assertFalse(result['matches'])

    def test_images_and_space_paths_are_checked(self):
        folder=self.work/'links'; folder.mkdir(); (folder/'valid image.png').write_bytes(b'image')
        (folder/'note.md').write_text('![有效](<valid image.png>)\n![丢失](missing.png)\n![[lost.pdf]]', encoding='utf-8')
        report=scan.evaluate(scan.scan(folder))
        targets={r['target'] for r in report['broken_or_unverified_links']}
        self.assertIn('missing.png', targets); self.assertIn('lost.pdf', targets)
        self.assertNotIn('valid image.png', targets)

    def test_legacy_markers_and_index_still_work(self):
        self.assertTrue((self.root/'.无疆智库.json').exists())
        self.record(verification_state='有来源')
        c.index(NS(root=str(self.root), scope='', apply=True))
        text=(self.root/'知识卡片目录.md').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('<!-- 无疆智库自动目录 v1 -->'))
        self.assertEqual(c.search(NS(root=str(self.root), scope='', query='测试关键词'))['matches'][0]['state'], '有来源')

    @unittest.skipUnless((SKILL/'scripts/knowledge_flow.py').exists(), 'new feature absent in baseline')
    def test_progress_idempotence_and_changed_dependency(self):
        flow=importlib.import_module('knowledge_flow')
        source=self.root/'01-原始资料'; source.mkdir(); (source/'a.md').write_text('source A', encoding='utf-8')
        pages=self.root/'02-知识卡片'; pages.mkdir(); page=pages/'a.md';page.write_text('derived A', encoding='utf-8')
        manifest={'task_id':'fixture-1','stage':'compiled','sources':['01-原始资料/a.md'],'pages':['02-知识卡片/a.md']}
        req=self.request(manifest)
        a=NS(root=str(self.root), input=str(req), apply=True)
        self.assertEqual(flow.progress(a)['status'], 'recorded')
        self.assertEqual(flow.progress(a)['status'], 'already_present')
        (source/'a.md').write_text('source A updated', encoding='utf-8')
        page.write_text('human or external edit', encoding='utf-8')
        result=flow.impact(NS(root=str(self.root)))
        self.assertTrue(result['affected'])
        self.assertTrue(result['affected'][0]['protected'])
        self.assertEqual(page.read_text(encoding='utf-8'), 'human or external edit')

    @unittest.skipUnless((SKILL/'scripts/knowledge_flow.py').exists(), 'new feature absent in baseline')
    def test_progress_rejects_empty_compilation_and_unsafe_paths(self):
        flow=importlib.import_module('knowledge_flow')
        req=self.request({'task_id':'empty','stage':'compiled','sources':['../outside.md'],'pages':[]})
        with self.assertRaises(ValueError):flow.progress(NS(root=str(self.root),input=str(req),apply=True))

    def test_legacy_implicit_state_replay_from_old_runtime(self):
        # Generate the file with the untouched installed baseline, then replay with this candidate.
        data={'title':'旧输入无状态','summary':'保持历史内容','source':'旧原文'}
        req=self.request(data)
        old=Path(__file__).parent/'baseline-runtime'
        self.assertTrue(old.is_dir(), 'frozen runtime required')
        result=subprocess.run([sys.executable,'-B','-X','utf8',str(old/'knowledge150.py'),
                               'record',str(self.root),str(req)],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        first=json.loads(result.stdout); before=Path(first['card']).read_bytes()
        again=k.record(NS(root=str(self.root),input=str(req),partition=None))
        self.assertEqual(again['status'],'already_present')
        self.assertEqual(again['verification_state'],'有来源')
        self.assertEqual(Path(first['card']).read_bytes(),before)

    def test_model_candidate_cannot_upgrade_via_feedback(self):
        card=self.record(content_origin='model',knowledge_role='经验候选')
        req=self.request({'result':'自评不错','evidence':'同一个模型答案','state':'原文核对','apply_state':True})
        with self.assertRaises(ValueError):
            k.feedback(NS(root=str(self.root),card=Path(card['card']).relative_to(self.root).as_posix(),input=str(req)))
        pending=self.request({'result':'待独立验证','evidence':'本次对话线索'})
        result=k.feedback(NS(root=str(self.root),card=Path(card['card']).relative_to(self.root).as_posix(),input=str(pending)))
        self.assertIn('建议状态: 待验证',Path(result['feedback']).read_text(encoding='utf-8'))

    def test_feedback_effective_evidence_and_archive_restore(self):
        card=self.record(verification_state='原文核对',evidence='合成原件核对')
        rel=Path(card['card']).relative_to(self.root).as_posix()
        req=self.request({'result':'合成结果','evidence':'合成依据','state':'实测生效',
                          'scenario':'合成场景','decision_record':'合成记录编号','apply_state':True})
        result=k.feedback(NS(root=str(self.root),card=rel,input=str(req)))
        self.assertTrue(result['state_changed'])
        self.assertIn('合成记录编号',Path(result['feedback']).read_text(encoding='utf-8'))
        self.assertFalse(k.feedback(NS(root=str(self.root),card=rel,input=str(req)))['state_changed'])
        archive=c.archive(NS(root=str(self.root),file=rel,apply=True))
        self.assertTrue(Path(card['card']).exists())
        before=Path(card['card']).read_bytes()
        Path(card['card']).unlink()  # Synthetic test fixture only; simulate a missing original.
        c.restore(NS(root=str(self.root),receipt=Path(archive['receipt']).relative_to(self.root).as_posix(),apply=True))
        self.assertEqual(Path(card['card']).read_bytes(),before)

    def test_originals_when_cards_match_and_unparsed_files_reported(self):
        self.record(keywords='共享词',verification_state='待验证')
        folder=self.root/'01-原始资料';folder.mkdir()
        (folder/'原文.txt').write_text('共享词与原文补充',encoding='utf-8')
        (folder/'未解析.pdf').write_bytes(b'fake pdf')
        (folder/'无法解码.txt').write_bytes(b'\xff\xfe\x80')
        result=c.search(NS(root=str(self.root),scope='',query='共享词',include_originals=True))
        self.assertEqual({m['kind'] for m in result['matches']},{'card','source_candidate'})
        self.assertTrue(result['unparsed_sources']);self.assertTrue(result['warnings'])

    def test_transitive_impact_and_receipt_recovery_rules(self):
        flow=importlib.import_module('knowledge_flow')
        folder=self.root/'01-原始资料';folder.mkdir()
        source=folder/'a.md';source.write_text('A',encoding='utf-8')
        pages=self.root/'02-知识卡片';pages.mkdir()
        b=pages/'b.md';b.write_text('B',encoding='utf-8')
        d=pages/'c.md';d.write_text('C',encoding='utf-8')
        def send(data,apply=True):
            return flow.progress(NS(root=str(self.root),input=str(self.request(data)),apply=apply))
        first={'task_id':'A-B','stage':'compiled','sources':['01-原始资料/a.md'],'pages':['02-知识卡片/b.md']}
        send(first);send({'task_id':'B-C','stage':'compiled','sources':['02-知识卡片/b.md'],'pages':['02-知识卡片/c.md']})
        checked=dict(first,stage='checked')
        with self.assertRaises(ValueError):send(checked)
        b.write_text('B edited externally',encoding='utf-8')
        with self.assertRaises(ValueError):send(first)
        with self.assertRaises(ValueError):send(dict(first,acknowledged_changes='02-知识卡片/b.md'))
        send(dict(first,acknowledged_changes=['02-知识卡片/b.md'],review_notes='已核对测试差异'))
        source.write_text('A updated',encoding='utf-8')
        with self.assertRaises(ValueError):send(first)
        result=flow.impact(NS(root=str(self.root)))
        self.assertEqual({x['path'] for x in result['affected']},{'02-知识卡片/b.md','02-知识卡片/c.md'})

    def test_legacy_journal_and_corruption_are_not_silently_ignored(self):
        flow=importlib.import_module('knowledge_flow')
        journal=self.root/flow.JOURNAL
        journal.write_text('{"operation":"legacy-ingest","file":"old.md"}\n',encoding='utf-8')
        before=journal.read_bytes()
        self.assertEqual(flow.impact(NS(root=str(self.root)))['tracked_pages'],0)
        self.assertEqual(journal.read_bytes(),before)
        with journal.open('a',encoding='utf-8') as stream:stream.write('broken json\n')
        with self.assertRaises(ValueError):flow.impact(NS(root=str(self.root)))

    def test_acknowledged_page_reversion_becomes_current_receipt(self):
        flow=importlib.import_module('knowledge_flow')
        source=self.root/'01-原始资料';source.mkdir()
        (source/'a.md').write_text('stable',encoding='utf-8')
        pages=self.root/'02-知识卡片';pages.mkdir();page=pages/'b.md'
        page.write_text('first',encoding='utf-8')
        data={'task_id':'reversion','stage':'compiled','sources':['01-原始资料/a.md'],
              'pages':['02-知识卡片/b.md'],'acknowledged_changes':['02-知识卡片/b.md'],'review_notes':'核对合成改动'}
        def send():return flow.progress(NS(root=str(self.root),input=str(self.request(data)),apply=True))
        send();page.write_text('second',encoding='utf-8');send()
        page.write_text('first',encoding='utf-8')
        self.assertEqual(send()['status'],'recorded')
        self.assertEqual(send()['status'],'already_present')
        self.assertFalse(flow.impact(NS(root=str(self.root)))['affected'])

    def dependency_fixture(self):
        source=self.root/'01-原始资料';source.mkdir()
        a=source/'rule.md';a.write_text('original rule',encoding='utf-8')
        correction=source/'correction.md';correction.write_text('citation correction',encoding='utf-8')
        pages=self.root/'02-知识卡片';pages.mkdir()
        page=pages/'answer.md';page.write_text('answer depends on rule',encoding='utf-8')
        return a,correction,page

    def flow_send(self,task_id,sources,pages,**extra):
        flow=importlib.import_module('knowledge_flow')
        data=dict(task_id=task_id,stage='compiled',sources=sources,pages=pages,**extra)
        return flow.progress(NS(root=str(self.root),input=str(self.request(data)),apply=True))

    def test_partial_receipt_preserves_dependencies_and_replays(self):
        flow=importlib.import_module('knowledge_flow')
        a,f,page=self.dependency_fixture()
        self.flow_send('original',['01-原始资料/rule.md'],['02-知识卡片/answer.md'])
        result=self.flow_send('correction',['01-原始资料/correction.md'],['02-知识卡片/answer.md'])
        last=flow.events(self.root)[-1]
        self.assertEqual({s['path'] for s in last['sources']},{'01-原始资料/rule.md','01-原始资料/correction.md'})
        self.assertEqual(result['inherited_sources'],['01-原始资料/rule.md'])
        self.assertEqual(self.flow_send('correction',['01-原始资料/correction.md'],['02-知识卡片/answer.md'])['status'],'already_present')
        a.write_text('changed upstream',encoding='utf-8')
        self.assertEqual(flow.impact(NS(root=str(self.root)))['affected'][0]['path'],'02-知识卡片/answer.md')

    def test_partial_receipt_keeps_recorded_source_version_until_reread(self):
        flow=importlib.import_module('knowledge_flow')
        a,f,page=self.dependency_fixture();old_hash=flow.fingerprint(a)
        self.flow_send('original',['01-原始资料/rule.md'],['02-知识卡片/answer.md'])
        a.write_text('upstream changed before correction',encoding='utf-8')
        self.flow_send('correction',['01-原始资料/correction.md'],['02-知识卡片/answer.md'])
        sources={s['path']:s['sha256'] for s in flow.events(self.root)[-1]['sources']}
        self.assertEqual(sources['01-原始资料/rule.md'],old_hash)
        self.assertTrue(flow.impact(NS(root=str(self.root)))['affected'])

    def test_dependency_removal_requires_explicit_review_and_ack(self):
        flow=importlib.import_module('knowledge_flow')
        self.dependency_fixture()
        self.flow_send('original',['01-原始资料/rule.md'],['02-知识卡片/answer.md'])
        with self.assertRaises(ValueError):
            self.flow_send('replace',['01-原始资料/correction.md'],['02-知识卡片/answer.md'],replace_sources=True)
        with self.assertRaises(ValueError):
            self.flow_send('bad',['01-原始资料/correction.md'],['02-知识卡片/answer.md'],replace_sources='yes')
        options=dict(replace_sources=True,acknowledged_source_removals=['01-原始资料/rule.md'],review_notes='合成声明：新页面不再使用原规则')
        result=self.flow_send('replace',['01-原始资料/correction.md'],['02-知识卡片/answer.md'],**options)
        self.assertEqual(result['status'],'recorded')
        self.assertEqual(self.flow_send('replace',['01-原始资料/correction.md'],['02-知识卡片/answer.md'],**options)['status'],'already_present')
        self.assertTrue(flow.events(self.root)[-1]['replace_sources'])
        self.assertEqual(flow.events(self.root)[0]['sources'][0]['path'],'01-原始资料/rule.md')

    def test_inherited_versions_conflict_requires_split_receipts(self):
        flow=importlib.import_module('knowledge_flow')
        a,f,page=self.dependency_fixture()
        self.flow_send('version-a',['01-原始资料/rule.md'],['02-知识卡片/answer.md'])
        a.write_text('new version',encoding='utf-8')
        other=self.root/'02-知识卡片/other.md';other.write_text('other version',encoding='utf-8')
        self.flow_send('version-b',['01-原始资料/rule.md'],['02-知识卡片/other.md'])
        before=(self.root/flow.JOURNAL).read_bytes()
        with self.assertRaises(ValueError):
            self.flow_send('mixed',['01-原始资料/correction.md'],['02-知识卡片/answer.md','02-知识卡片/other.md'])
        self.assertEqual((self.root/flow.JOURNAL).read_bytes(),before)

    def test_previous_full_receipt_remains_idempotent(self):
        flow=importlib.import_module('knowledge_flow')
        self.dependency_fixture()
        previous=Path(__file__).resolve().parent/'fixtures/v1_13_1/knowledge_flow.py'
        req=self.request({'task_id':'old-full','stage':'compiled','sources':['01-原始资料/rule.md'],'pages':['02-知识卡片/answer.md']})
        result=subprocess.run([sys.executable,'-B','-X','utf8',str(previous),'progress',str(self.root),str(req),'--apply'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        before=(self.root/flow.JOURNAL).read_bytes()
        replay=flow.progress(NS(root=str(self.root),input=str(req),apply=True))
        self.assertEqual(replay['status'],'already_present')
        self.assertEqual((self.root/flow.JOURNAL).read_bytes(),before)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0], *rest])
