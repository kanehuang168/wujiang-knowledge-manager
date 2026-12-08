"""Storage-boundary regression with synthetic files; real host acceptance is separate."""
import argparse
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parents[1] / 'skills/wujiang-knowledge-manager'
sys.path.insert(0, str(SKILL / 'scripts'))
import knowledge150 as k
import curate_tools as c
import storage

BASE = Path(__file__).parent / '.test-work'
BASE.mkdir(exist_ok=True)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='separated-', dir=BASE))
        self.root = self.work / 'library'
        k.init(NS(root=str(self.root), confirmed_root=str(self.root), type='personal',
                  owner='合成维护人', profile=None))

    def request(self, data):
        p = self.work / 'request.json'
        p.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return str(p)

    def record(self, **extra):
        data = dict(title='何时先补问', summary='信息不足时先补问', source='业务资料/依据.md', keywords='先补问', **extra)
        return k.record(NS(root=str(self.root), input=self.request(data), partition=None))

    def search(self, query, **extra):
        return c.search(NS(root=str(self.root), scope='', query=query, **extra))

    def feed(self, path, **extra):
        data = dict(file=str(path), source='合成授权原文', **extra)
        return k.feed(NS(root=str(self.root), input=self.request(data), partition=None))

    def test_new_library_has_two_areas_without_four_category_bundle(self):
        result = k.partition(NS(root=str(self.root), name='客户服务', parent=None, owner=None, layout='standard'))
        knowledge = Path(result['partition']); business = Path(result['business_partition'])
        self.assertEqual(knowledge.parent.name, '知识沉淀')
        self.assertTrue((knowledge/'经验规律').is_dir())
        self.assertTrue(business.is_dir())
        self.assertFalse((knowledge/'01-原始资料').exists())
        self.assertFalse((business/'04-项目资料').exists())
        self.assertIn('知识沉淀/01-', (self.root/'00-总库导航.md').read_text(encoding='utf-8').replace('%E7%9F%A5%E8%AF%86%E6%B2%89%E6%B7%80', '知识沉淀'))

    def test_detect_current_library_without_mutating_old_marker(self):
        marker = self.root/k.CONTROL
        marker.write_text(json.dumps({'schema':2,'type':'personal','owner':'已确认'}), encoding='utf-8')
        before = marker.read_bytes()
        result = k.layout(NS(root=str(self.root)))
        self.assertTrue(result['storage']['detected'])
        self.assertEqual(marker.read_bytes(), before)

    def test_unspecified_source_type_is_not_guessed_in_new_layout(self):
        result = self.record(publication_status='formal')
        self.assertIn('来源类型: 待确认',Path(result['card']).read_text(encoding='utf-8'))

    def test_business_index_does_not_create_empty_knowledge_artifact(self):
        report = c.index(NS(root=str(self.root), scope='业务资料', apply=True))
        self.assertFalse(report['written'])
        self.assertFalse((self.root/'业务资料/知识卡片目录.md').exists())
        self.assertFalse(c.audit(NS(root=str(self.root), scope='业务资料'))['issues'])

    def test_feedback_does_not_promote_candidate_into_formal_knowledge(self):
        result = self.record(content_origin='model')
        card = Path(result['card']); rel = card.relative_to(self.root).as_posix()
        request = self.request(dict(result='一次满意评价', evidence='合成对话反馈', state='待验证', apply_state=True))
        k.feedback(NS(root=str(self.root), card=rel, input=request))
        self.assertIn('沉淀身份: candidate', card.read_text(encoding='utf-8'))
        self.assertFalse(self.search('先补问')['matches'])

    def test_explicit_candidate_is_respected_in_legacy_library(self):
        other = self.work/'old'
        k.init(NS(root=str(other),confirmed_root=str(other),type='personal',owner=None,profile=None,storage_layout='legacy'))
        request=self.request(dict(title='旧库新候选',summary='不能自动正式化',source='合成反馈',publication_status='candidate'))
        result=k.record(NS(root=str(other),input=request,partition=None))
        self.assertEqual(Path(result['card']).parent.name,'00-收件箱')
        self.assertFalse(c.search(NS(root=str(other),scope='',query='不能自动正式化'))['matches'])

    def test_team_topics_and_common_mapping_use_both_areas(self):
        other=self.work/'team'
        k.init(NS(root=str(other),confirmed_root=str(other),type='team',owner='总库维护人',common_owner='通用维护人',profile=None))
        k.partition(NS(root=str(other),name='交付部',owner='部门维护人',parent=None,layout='standard'))
        topic=k.partition(NS(root=str(other),name='验收',owner=None,parent='01-交付部',layout='standard'))
        self.assertIn('部门维护人',(Path(topic['partition'])/'知识地图.md').read_text(encoding='utf-8'))
        self.assertTrue(Path(topic['business_partition']).is_dir())
        common=other/'知识沉淀/00-公司通用/知识地图.md'
        request=self.request(dict(agent='合成专家',nodes=[dict(node='查通用',partitions=['00-公司通用'],documents=[common.relative_to(other).as_posix()])]))
        mapping=k.mapping(NS(root=str(other),input=request))
        self.assertIn('知识地图.md',Path(mapping['mapping']).read_text(encoding='utf-8'))
        self.assertNotIn('分区不存在',Path(mapping['mapping']).read_text(encoding='utf-8'))

    def test_existing_business_master_is_referenced_once(self):
        document = self.root/'业务资料/客户方案.md'; document.write_text('方案主文件', encoding='utf-8')
        before = document.read_bytes()
        first = self.feed(document, document_role='project_output', content_origin='model')
        again = self.feed(document, document_role='project_output', content_origin='model')
        self.assertEqual(first['storage_mode'], 'reference')
        self.assertEqual(document.read_bytes(), before)
        self.assertEqual(len(list((self.root/'业务资料').rglob('*.md'))), 1)
        self.assertFalse(again['role_event_written'])
        with self.assertRaises(ValueError): self.feed(document, storage_mode='copy')

    def test_external_original_is_copied_and_classified_only_after_registration(self):
        source = self.work/'原件.md'; source.write_text('原始条件Q17', encoding='utf-8')
        result = self.feed(source, document_role='original', content_origin='external')
        self.assertTrue(Path(result['document']).is_relative_to(self.root/'业务资料'))
        self.assertEqual(source.read_bytes(), Path(result['document']).read_bytes())
        match = self.search('原始条件Q17', intent='verify')['matches'][0]
        self.assertEqual(match['kind'], 'original')
        Path(result['document']).write_text('原始条件Q17已修改', encoding='utf-8')
        changed = self.search('原始条件Q17', intent='verify')
        self.assertEqual(changed['matches'][0]['kind'], 'source_candidate')
        self.assertTrue(changed['warnings'])

    def test_candidate_and_formal_are_distinct_and_plain_experience_is_searchable(self):
        pending = self.record(content_origin='model')
        self.assertTrue(Path(pending['card']).is_relative_to(self.root/'90-收件与待核实'))
        self.assertFalse(self.search('先补问')['matches'])
        formal = self.record(publication_status='formal', record_type='experience',
                             verification_state='原文核对', evidence='合成文件已读')
        self.assertEqual(Path(formal['card']).parent.name, '经验规律')
        self.assertEqual(self.search('先补问')['matches'][0]['kind'], 'card')
        self.assertEqual(self.record(publication_status='formal', record_type='experience',
                                     verification_state='原文核对', evidence='合成文件已读')['status'], 'already_present')

    def test_model_output_is_never_original_or_formal_self_evidence(self):
        source = self.work/'output.md'; source.write_text('模型答案Z32', encoding='utf-8')
        with self.assertRaises(ValueError): self.feed(source, document_role='original', content_origin='model')
        with self.assertRaises(ValueError): self.record(publication_status='formal', content_origin='model')
        result = self.feed(source, document_role='project_output', content_origin='model')
        match = self.search('模型答案Z32', intent='project')['matches'][0]
        self.assertEqual(match['kind'], 'project_output')
        self.assertNotEqual(match['kind'], 'original')

    def test_project_lookup_is_not_hidden_by_existing_knowledge_card(self):
        self.record(publication_status='formal')
        source = self.root/'业务资料/项目报告.md'; source.write_text('先补问 项目过程', encoding='utf-8')
        self.feed(source, document_role='project_output', content_origin='model')
        self.assertEqual(self.search('先补问')['matches'][0]['kind'], 'card')
        self.assertEqual(self.search('先补问', intent='project')['matches'][0]['kind'], 'project_output')

    def test_custom_storage_paths_and_scope(self):
        other = self.work/'custom'
        k.init(NS(root=str(other), confirmed_root=str(other), type='personal', owner=None, profile=None,
                  business_dir='工作', knowledge_dir='提炼'))
        result = k.partition(NS(root=str(other), name='售后', parent=None, owner=None, layout='standard'))
        business = Path(result['business_partition'])
        document = business/'记录.md'; document.write_text('本项目独有K90', encoding='utf-8')
        k.feed(NS(root=str(other),input=self.request(dict(file=str(document),document_role='work_document')), partition='01-售后'))
        self.assertTrue(c.search(NS(root=str(other),scope='工作',query='本项目独有K90',intent='project'))['matches'])
        self.assertFalse(c.search(NS(root=str(other),scope='提炼',query='本项目独有K90',intent='project'))['matches'])
        self.assertEqual(k.partition_path(other, '提炼/01-售后', area='business'), business)
        with self.assertRaises(ValueError): storage.config(other, {'storage':dict(storage.DEFAULTS,knowledge_dir='业务资料/卡片')})
        with self.assertRaises(ValueError): k.partition_path(other,'../outside')

    def test_source_update_preserves_card_and_reports_impact(self):
        flow = importlib.import_module('knowledge_flow')
        source = self.root/'业务资料/依据.md'; source.write_text('条件第一版', encoding='utf-8')
        result = self.record(publication_status='formal', record_type='knowledge_card')
        page = Path(result['card']); before = page.read_bytes()
        data = dict(task_id='synthetic-source-page',stage='compiled',sources=['业务资料/依据.md'],pages=[page.relative_to(self.root).as_posix()])
        flow.progress(NS(root=str(self.root),input=self.request(data),apply=True))
        source.write_text('条件第二版', encoding='utf-8')
        self.assertTrue(flow.impact(NS(root=str(self.root)))['affected'])
        self.assertEqual(page.read_bytes(), before)


if __name__ == '__main__': unittest.main()
