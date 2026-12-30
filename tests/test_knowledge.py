# Copyright (C) 2026 Ningqi Wang (0xf3cd) <https://github.com/0xf3cd>

import json
import re
from dataclasses import FrozenInstanceError, asdict, fields, replace
from pathlib import Path
from typing import Any, get_args

import pytest

from bazi.defines import Dizhi, Shishen, Tiangan, Wuxing
from bazi.knowledge import (
  DEFAULT_SOURCE_PATH, KnowledgeBase, KnowledgeEntry, KnowledgeObject, KnowledgeSource,
  SourceState, _SOURCE_STATE_LABELS,
)


def _data() -> dict[str, Any]:
  return {
    'schema_version': 4,
    'objects': [
      {'object_id': 'stem.ding', 'name': '丁', 'kind': 'tiangan'},
      {'object_id': 'other.ding', 'name': '丁', 'kind': 'concept'},
      {'object_id': 'wuxing.mu', 'name': '木', 'kind': 'wuxing'},
    ],
    'sources': [{'source_id': 'source', 'work': '出处'}],
    'entries': [{'claim_id': 'entry', 'objects': ['stem.ding', 'wuxing.mu'], 'text': '甲生丁。'}],
  }


def _load(data: Any, tmp_path: Path) -> KnowledgeBase:
  path = tmp_path / 'knowledge.json'
  path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
  return KnowledgeBase.load(path)


def test_minimal_edit_query_reload(tmp_path: Path) -> None:
  data = _data()
  knowledge = _load(data, tmp_path)
  entry = KnowledgeEntry('entry', ('stem.ding', 'wuxing.mu'), '甲生丁。')
  assert knowledge.query() == (entry,)
  assert knowledge.query(Tiangan.丁) == knowledge.query('stem.ding') == knowledge.query(Wuxing.木)
  assert knowledge.render(entry) == '条目：entry\n甲生丁。'
  assert knowledge.sources['source'] == KnowledgeSource('source', '出处')
  data['entries'][0]['text'] = '修改后的正文。'
  edited = _load(data, tmp_path)
  assert edited.entry('entry').text == '修改后的正文。'
  assert knowledge.entry('entry') == entry and edited != knowledge
  assert hash(knowledge) == hash(_load(_data(), tmp_path))


def test_names_enums_and_ambiguity(tmp_path: Path) -> None:
  knowledge = _load(_data(), tmp_path)
  assert tuple(obj.object_id for obj in knowledge.find_objects('丁')) == ('stem.ding', 'other.ding')
  assert knowledge.find_objects('丁 ') == () and knowledge.find_objects('不存在') == ()
  with pytest.raises(ValueError, match='stem.ding, other.ding'):
    knowledge.query('丁')
  data = _data()
  data['objects'].append({'object_id': 'second.stem', 'name': '丁', 'kind': 'tiangan'})
  with pytest.raises(ValueError, match='stem.ding, second.stem'):
    _load(data, tmp_path).query(Tiangan.丁)
  bundled = KnowledgeBase.load()
  for subject in (*Tiangan, *Shishen, Wuxing.木, Wuxing.火):
    assert bundled.query(subject) == bundled.query(str(subject))
  assert bundled.query(Tiangan.JIA) == bundled.query(Tiangan.甲)
  assert bundled.query(Wuxing.WOOD) == bundled.query('wuxing.mu')


@pytest.mark.parametrize('subject,viewpoint,claim_id', [
  ('文昌', 'wenchang_def=XIN_XU', 'shensha.wenchang.xin_xu'),
  ('文昌', 'wenchang_def=XIN_ZI', 'shensha.wenchang.lookup'),
  ('天乙贵人', 'tianyi_def=GENG_WITH_XIN', 'shensha.tianyi.geng_with_xin'),
  ('国印贵人', 'guoyin_def=MODERN', 'shensha.guoyin.modern'),
  ('国印贵人', 'guoyin_def=WUXING_JINGJI', 'shensha.guoyin.wuxing_jingji'),
  ('胎元', '三百日', 'concept.taiyuan.three_hundred_days'),
  ('命宫', '其他月界', 'concept.minggong.month_boundary_candidates'),
])
def test_bundled_viewpoints_name_the_reading(subject: str, viewpoint: str, claim_id: str) -> None:
  bundled = KnowledgeBase.load()
  assert bundled.query(subject, viewpoint=viewpoint) == (bundled.entry(claim_id),)


def test_legacy_attribution_is_not_a_viewpoint() -> None:
  bundled = KnowledgeBase.load()
  entry = bundled.entry('legacy.shishen.SH-001')
  assert entry.viewpoint == ''
  assert entry.attribution == '旧语料，出处未核'
  assert '旧语料（未核）' not in bundled.filter_values('viewpoint')


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase')
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('name', ['另一个对象', '丁'])
def test_ids_cannot_name_other_objects(tmp_path: Path, reverse: bool, name: str) -> None:
  data = _data()
  data['objects'].append({'object_id': '丁', 'kind': 'concept', 'name': name})
  if reverse:
    data['objects'].reverse()
  with pytest.raises(ValueError, match='Object ID conflicts with name: ID 丁'):
    _load(data, tmp_path)


def test_object_id_can_equal_its_own_name(tmp_path: Path) -> None:
  data = {
    'schema_version': 4,
    'objects': [{'object_id': '丁', 'kind': 'tiangan', 'name': '丁'}],
    'sources': [],
    'entries': [{'claim_id': 'entry', 'objects': ['丁'], 'text': '丁的资料。'}],
  }
  knowledge = _load(data, tmp_path)
  assert knowledge.query('丁') == knowledge.query(Tiangan.丁) == (knowledge.entry('entry'),)


def test_intersection_and_literal_search(tmp_path: Path) -> None:
  data = _data()
  data['entries'][0].update(
    premise='前提文字', viewpoint='CaseFold', topics=['主题', 'A'], attribution='署名',
    limits=['必要限度'], sources=['source'],
  )
  data['sources'][0]['excerpt'] = '不参与搜索的引文'
  knowledge = _load(data, tmp_path)
  for keyword in ('甲生丁', '前提', 'casefold', '主题', '署名', '必要', '木'):
    assert knowledge.search(keyword) == knowledge.query()
  for keyword in ('entry', 'stem.ding', '不参与搜索的引文', '枭印', '甲.*丁', ' 甲'):
    assert knowledge.search(keyword) == ()
  assert knowledge.search('丁', subject=Wuxing.木, topic='主题', viewpoint='CaseFold', source_id='source') == knowledge.query()
  assert knowledge.query('other.ding', topic='主题') == ()
  assert knowledge.filter_values('object_id') == ('other.ding', 'stem.ding', 'wuxing.mu')
  assert knowledge.filter_values('topic') == ('A', '主题')
  assert knowledge.filter_values('viewpoint') == ('CaseFold',)
  assert knowledge.filter_values('source_id') == ('source',)
  assert KnowledgeBase((), (), ()).filter_values('topic') == ()


def test_mixed_sources_and_render_limits(tmp_path: Path) -> None:
  data = _data()
  data['sources'][0].update(
    state='witnessed', limitations='夹注，不能当正文。', excerpt='原文：甲,丁.',
    edition='甲本', locator='第六页', url='https://example.org', supports='只支持一格', attribution='某人',
  )
  data['sources'].append({'source_id': 'unverified', 'work': '待核作品', 'state': 'unverified'})
  data['entries'][0].update(
    premise='须结合命盘', limits=['不推断事件'], viewpoint='读法一', attribution='作者',
    topics=['定义'], sources=['source', 'unverified'],
  )
  knowledge = _load(data, tmp_path)
  entry = knowledge.entry('entry')
  short = knowledge.render(entry)
  detailed = knowledge.render(entry, show_sources=True)
  for text in ('须结合命盘', '不推断事件', '读法一', '作者', '夹注，不能当正文。', 'unverified', '出处'):
    assert text in short and text in detailed
  assert [line for line in short.splitlines() if line.startswith('来源状态：')] == [
    '来源状态：原文出处已核', '来源状态：来源未核实',
  ]
  assert knowledge.sources['source'].state == 'witnessed'
  assert knowledge.sources['unverified'].state == 'unverified'
  assert '原文：甲,丁.' not in short and '原文：甲,丁.' in detailed
  for text in ('来源署名：某人', '版本：甲本', '定位：第六页', '链接：https://example.org',
               '引文／记录：原文：甲,丁.', '支持范围：只支持一格', '来源说明：夹注，不能当正文。'):
    assert text in detailed.splitlines()
  assert '原文：甲,丁.' == knowledge.sources['source'].excerpt


def test_source_state_labels_are_complete() -> None:
  assert set(_SOURCE_STATE_LABELS) == set(get_args(SourceState))


@pytest.mark.parametrize('state,label', [
  ('witnessed', '原文出处已核'), ('editorial', '原创说明'),
  ('unverified', '来源未核实'), ('repository_attributed', '仓内实现归属'),
  ('WITNESSED', 'WITNESSED'),
])
def test_source_state_display(state: str, label: str) -> None:
  class Text(str):
    def __eq__(self, other: object) -> bool:
      return isinstance(other, str) and self.casefold() == other.casefold()

  source = KnowledgeSource('source', '出处', state=Text(state)) # type: ignore[arg-type] # Accepted by the runtime check.
  entry = KnowledgeEntry('entry', ('stem.ding',), '正文', sources=('source',))
  knowledge = KnowledgeBase((KnowledgeObject('stem.ding', 'tiangan', '丁'),), (source,), (entry,))
  assert f'来源状态：{label}' in knowledge.render(entry).splitlines()
  assert str(source.state) == state


def test_result_order_and_immutability() -> None:
  knowledge = KnowledgeBase.load()
  reverse = KnowledgeBase(tuple(knowledge.objects.values()), tuple(knowledge.sources.values()), tuple(reversed(tuple(knowledge.entries.values()))))
  assert reverse != knowledge and knowledge != object()
  assert reverse.query('丁') == tuple(reversed(knowledge.query('丁')))
  rendered = reverse.render_subject('丁')
  positions = [rendered.index('条目：' + entry.claim_id) for entry in reverse.query('丁')]
  assert positions == sorted(positions)
  entry = knowledge.entry('legacy.shishen.SH-052')
  for identifier in entry.objects:
    assert entry in knowledge.query(identifier)
    assert entry.text in knowledge.render_subject(identifier)
  assert KnowledgeBase(tuple(knowledge.objects.values()), (), ()).render_subject('丁') == ''
  with pytest.raises(FrozenInstanceError):
    entry.text = 'changed' # type: ignore[misc]
  with pytest.raises(TypeError):
    knowledge.entries[entry.claim_id] = entry # type: ignore[index]


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.entry KnowledgeBase.find_objects KnowledgeBase.filter_values KnowledgeBase.search KnowledgeBase.render_subject KnowledgeBase.query KnowledgeBase.load')
@pytest.mark.parametrize('bad', [None, 0, True, (), [], {}, Dizhi.子])
def test_text_inputs_reject_wrong_types(bad: Any) -> None:
  knowledge = KnowledgeBase.load()
  for call in (knowledge.entry, knowledge.find_objects, knowledge.filter_values, knowledge.search, knowledge.render_subject):
    with pytest.raises(TypeError):
      call(bad)
  if bad is not None:
    with pytest.raises(TypeError):
      knowledge.query(bad)
    with pytest.raises(TypeError):
      knowledge.query(topic=bad)
    with pytest.raises(TypeError):
      KnowledgeBase.load(bad)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.entry KnowledgeBase.find_objects KnowledgeBase.filter_values KnowledgeBase.search KnowledgeBase.render_subject KnowledgeBase.query')
@pytest.mark.parametrize('bad', ['', ' ', '\t\n'])
def test_blank_names_fail(bad: str) -> None:
  knowledge = KnowledgeBase.load()
  for call in (knowledge.entry, knowledge.find_objects, knowledge.filter_values, knowledge.search, knowledge.query, knowledge.render_subject):
    with pytest.raises(ValueError, match='non-empty'):
      call(bad)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.entry KnowledgeBase.query KnowledgeBase.search KnowledgeBase.filter_values KnowledgeBase.render KnowledgeBase.render_subject')
def test_unknown_values_and_foreign_entries() -> None:
  knowledge = KnowledgeBase.load()
  for call in (knowledge.entry, knowledge.query, knowledge.filter_values):
    with pytest.raises(ValueError, match='Unknown'):
      call('missing')
  for dimension in ('topic', 'source_id', 'viewpoint'):
    filters = {dimension: '不存在'}
    with pytest.raises(ValueError, match=f'Unknown {dimension}:'):
      knowledge.query(**filters)
    with pytest.raises(ValueError, match=f'Unknown {dimension}:'):
      knowledge.search('missing', **filters)
  entry = knowledge.query()[0]
  with pytest.raises(ValueError, match='Foreign entry'):
    knowledge.render(replace(entry, text='changed'))
  with pytest.raises(TypeError):
    knowledge.render(None) # type: ignore[arg-type]
  for bad in (0, None, 'true'):
    with pytest.raises(TypeError):
      knowledge.render(entry, show_sources=bad) # type: ignore[arg-type]
    with pytest.raises(TypeError):
      knowledge.render_subject('丁', show_sources=bad) # type: ignore[arg-type]


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('registry', ['objects', 'sources', 'entries'])
def test_duplicate_ids_and_value_order(registry: str, tmp_path: Path) -> None:
  data = json.loads(DEFAULT_SOURCE_PATH.read_text(encoding='utf-8'))
  knowledge = _load(data, tmp_path)
  data[registry].reverse()
  assert _load(data, tmp_path) != knowledge
  data[registry].append(data[registry][0])
  with pytest.raises(ValueError, match='Duplicate identifier'):
    _load(data, tmp_path)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('field,value,error', [
  ('objects', [], ValueError), ('objects', ['missing'], ValueError), ('sources', ['missing'], ValueError),
  ('objects', ['stem.ding', 'stem.ding'], ValueError), ('topics', ['同', '同'], ValueError),
  ('sources', ['source', 'source'], ValueError), ('text', '', ValueError), ('text', 42, TypeError),
  ('objects', 'stem.ding', TypeError), ('objects', [None], TypeError),
  ('premise', None, TypeError), ('topics', [1], TypeError), ('limits', [''], ValueError),
  ('unknown', 'value', ValueError),
])
def test_entry_input_validation(field: str, value: Any, error: type[Exception], tmp_path: Path) -> None:
  data = _data()
  data['entries'][0][field] = value
  with pytest.raises(error):
    _load(data, tmp_path)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeObject KnowledgeSource KnowledgeEntry KnowledgeBase')
def test_record_fields_and_typed_registries() -> None:
  records = (KnowledgeObject('object', 'concept', '对象'), KnowledgeSource('source', '作品'), KnowledgeEntry('entry', ('object',), '正文'))
  for record in records:
    for field in fields(record):
      with pytest.raises(TypeError):
        replace(record, **{field.name: object()}) # type: ignore[arg-type]
  with pytest.raises(ValueError):
    KnowledgeObject('object', 'invalid', '对象')
  with pytest.raises(ValueError):
    KnowledgeSource('source', '作品', state='invalid') # type: ignore[arg-type]
  for registry in range(3):
    args: list[Any] = [(), (), ()]
    args[registry] = [records[registry]]
    with pytest.raises(TypeError):
      KnowledgeBase(*args)
    args[registry] = ('wrong type',)
    with pytest.raises(TypeError):
      KnowledgeBase(*args)
  with pytest.raises(TypeError):
    KnowledgeEntry('entry', ['object'], '正文') # type: ignore[arg-type]


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('data,error', [
  ([], TypeError), ({}, ValueError),
  ({**_data(), 'schema_version': True}, ValueError), ({**_data(), 'schema_version': 3}, ValueError),
  ({**_data(), 'schema_version': 4.0}, ValueError),
  ({**_data(), 'objects': {}}, TypeError), ({**_data(), 'objects': [None]}, TypeError),
  ({**_data(), 'entries': [{'objects': ['stem.ding'], 'text': '正文'}]}, ValueError),
])
def test_json_structure(data: Any, error: type[Exception], tmp_path: Path) -> None:
  with pytest.raises(error):
    _load(data, tmp_path)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
def test_duplicate_keys_and_parse_position(tmp_path: Path) -> None:
  path = tmp_path / 'bad.json'
  path.write_text('{"objects": [], "objects": []}', encoding='utf-8')
  with pytest.raises(ValueError, match='Duplicate JSON key'):
    KnowledgeBase.load(path)
  path.write_text('{\n "broken": }', encoding='utf-8')
  with pytest.raises(json.JSONDecodeError) as caught:
    KnowledgeBase.load(path)
  assert caught.value.lineno == 2
  with pytest.raises(FileNotFoundError):
    KnowledgeBase.load(tmp_path / 'missing.json')


def test_optional_fields_round_trip(tmp_path: Path) -> None:
  original = KnowledgeBase.load()
  data = {'schema_version': 4, **{
    name: [asdict(value) for value in getattr(original, name).values()]
    for name in ('objects', 'sources', 'entries')
  }}
  assert _load(data, tmp_path) == original


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('registry,field,identifier', [
  ('objects', 'name', 'stem.ding'), ('sources', 'work', 'source'), ('entries', 'text', 'entry'),
])
@pytest.mark.parametrize('missing,unexpected', [(True, False), (False, True), (True, True)])
def test_field_differences_locate_records(
  tmp_path: Path, registry: str, field: str, identifier: str, missing: bool, unexpected: bool,
) -> None:
  data = _data()
  record = data[registry][0]
  if missing:
    del record[field]
  if unexpected:
    record.update(z_extra=1, a_extra=2)
  with pytest.raises(ValueError) as caught:
    _load(data, tmp_path)
  assert str(caught.value) == (
    f'JSON fields differ: missing={([field] if missing else [])!r}; '
    f'unexpected={(["a_extra", "z_extra"] if unexpected else [])!r} ({registry}[{identifier!r}])'
  )


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('identifier', [None, '', '  ', 1])
def test_missing_ids_use_one_based_positions(tmp_path: Path, identifier: object) -> None:
  data = _data()
  record: dict[str, Any] = {'unknown': 1}
  if identifier is not None:
    record['claim_id'] = identifier
  data['entries'].insert(0, {'claim_id': 'good', 'objects': ['stem.ding'], 'text': '正文'})
  data['entries'].append(record)
  with pytest.raises(ValueError) as caught:
    _load(data, tmp_path)
  assert '(entries[3])' in str(caught.value)
  assert 'missing=' in str(caught.value) and "unexpected=['unknown']" in str(caught.value)


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('registry,key', [
  ('objects', 'object_id'), ('sources', 'source_id'), ('entries', 'claim_id'),
])
@pytest.mark.parametrize('identifier', [None, '', '  ', 1])
def test_invalid_ids_locate_the_array_position(
  tmp_path: Path, registry: str, key: str, identifier: object,
) -> None:
  data = _data()
  data[registry][0][key] = identifier
  error_type = ValueError if isinstance(identifier, str) else TypeError
  with pytest.raises(error_type) as caught:
    _load(data, tmp_path)
  assert str(caught.value).startswith('Expected ')
  assert str(caught.value).endswith(f'; field: {key} ({registry}[1])')


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('registry', ['objects', 'sources', 'entries'])
def test_nonrecords_report_array_position(tmp_path: Path, registry: str) -> None:
  data = _data()
  position = len(data[registry]) + 1
  data[registry].append(None)
  with pytest.raises(TypeError) as caught:
    _load(data, tmp_path)
  assert str(caught.value) == f"Expected JSON object, got <class 'NoneType'> ({registry}[{position}])"


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeObject KnowledgeSource KnowledgeBase.load')
@pytest.mark.parametrize('registry,field,choices', [
  ('objects', 'kind', ('tiangan', 'shishen', 'wuxing', 'shensha', 'concept')),
  ('sources', 'state', ('witnessed', 'editorial', 'unverified', 'repository_attributed')),
])
@pytest.mark.parametrize('value', ['coffee', '', '  ', 1])
def test_fixed_values_name_fields_and_choices(
  tmp_path: Path, registry: str, field: str, choices: tuple[str, ...], value: Any,
) -> None:
  data = _data()
  original = _load(data, tmp_path)
  record = next(iter(original.objects.values())) if registry == 'objects' else next(iter(original.sources.values()))
  data[registry][0][field] = value
  error_type = TypeError if isinstance(value, int) else ValueError
  with pytest.raises(error_type) as direct:
    replace(record, **{field: value})
  with pytest.raises(error_type) as loaded:
    _load(data, tmp_path)
  message = str(direct.value)
  assert message.endswith(f'; field: {field}; expected one of: ' + ', '.join(choices))
  if error_type is TypeError:
    assert message.startswith('Expected str, got ')
  identifier = data[registry][0]['object_id' if registry == 'objects' else 'source_id']
  assert str(loaded.value) == f'{message} ({registry}[{identifier!r}])'


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeSource KnowledgeEntry KnowledgeBase.load')
@pytest.mark.parametrize('registry,field', [
  ('sources', 'attribution'), ('sources', 'edition'), ('sources', 'locator'), ('sources', 'url'),
  ('sources', 'excerpt'), ('sources', 'supports'), ('sources', 'limitations'),
  ('entries', 'premise'), ('entries', 'viewpoint'), ('entries', 'attribution'),
])
@pytest.mark.parametrize('blank', ['   ', '\t\n'])
def test_optional_text_rejects_only_whitespace(tmp_path: Path, registry: str, field: str, blank: str) -> None:
  data = _data()
  original = _load(data, tmp_path)
  record = original.sources['source'] if registry == 'sources' else original.entries['entry']
  identifier = 'source' if registry == 'sources' else 'entry'
  for value in ('', ' 有效文字 \n'):
    data[registry][0][field] = value
    loaded = _load(data, tmp_path)
    assert getattr(getattr(loaded, registry)[identifier], field) == value
    replacement: dict[str, Any] = {field: value}
    assert getattr(replace(record, **replacement), field) == value
  data[registry][0][field] = blank
  replacement = {field: blank}
  with pytest.raises(ValueError) as direct:
    replace(record, **replacement)
  with pytest.raises(ValueError) as loaded_error:
    _load(data, tmp_path)
  message = f'Expected non-empty text; field: {field}'
  assert str(direct.value) == message
  assert str(loaded_error.value) == f'{message} ({registry}[{identifier!r}])'


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
def test_root_differences_are_separate_and_sorted(tmp_path: Path) -> None:
  data = _data()
  del data['objects'], data['entries']
  data.update(z_extra=[], a_extra=[])
  with pytest.raises(ValueError) as caught:
    _load(data, tmp_path)
  assert str(caught.value) == (
    "JSON fields differ: missing=['entries', 'objects']; unexpected=['a_extra', 'z_extra'] (knowledge JSON root)"
  )


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
def test_array_errors_locate_fields(tmp_path: Path) -> None:
  data = _data()
  data['entries'][0]['objects'] = 'stem.ding'
  with pytest.raises(TypeError) as caught:
    _load(data, tmp_path)
  assert str(caught.value) == "Expected JSON array, got <class 'str'>; field: objects (entries['entry'])"
  data['entries'] = {}
  with pytest.raises(TypeError) as caught:
    _load(data, tmp_path)
  assert str(caught.value) == "Expected JSON array, got <class 'dict'>; field: knowledge JSON root.entries"


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase.load')
@pytest.mark.parametrize('registry,field,value', [
  ('entries', 'text', None), ('entries', 'extra', 'unexpected'),
  ('objects', 'kind', 'coffee'), ('entries', 'premise', '  '),
])
def test_guide_minimal_file_locates_edit_errors(
  tmp_path: Path, registry: str, field: str, value: str | None,
) -> None:
  guide = (Path(__file__).parents[1] / 'docs/guides/knowledge.md').read_text(encoding='utf-8')
  block, = re.findall(r'```json\n(.*?)\n```', guide, re.DOTALL)
  data = json.loads(block)
  assert _load(data, tmp_path).entry('my.note').text == '我的阅读笔记。'
  if value is None:
    del data[registry][0][field]
  else:
    data[registry][0][field] = value
  with pytest.raises(ValueError) as caught:
    _load(data, tmp_path)
  message = str(caught.value)
  assert registry in message and field in message
  assert ('my.ding' if registry == 'objects' else 'my.note') in message


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeEntry KnowledgeBase.load')
@pytest.mark.parametrize('field,values,reason', [
  ('objects', [], 'Entries require discussion objects'),
  ('objects', ['stem.ding', 'stem.ding'], "Duplicate reference: ['stem.ding']"),
  ('topics', ['a', 'a', 'b', 'b'], "Duplicate reference: ['a', 'b']"),
  ('sources', ['source', 'source'], "Duplicate reference: ['source']"),
])
def test_container_errors_locate_fields(
  tmp_path: Path, field: str, values: list[str], reason: str,
) -> None:
  data = _data()
  record = _load(data, tmp_path).entry('entry')
  data['entries'][0][field] = values
  replacements: dict[str, Any] = {field: tuple(values)}
  with pytest.raises(ValueError) as direct:
    replace(record, **replacements)
  with pytest.raises(ValueError) as loaded:
    _load(data, tmp_path)
  message = f'{reason}; field: {field}'
  assert str(direct.value) == message
  assert str(loaded.value) == f"{message} (entries['entry'])"


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeBase KnowledgeBase.load')
@pytest.mark.parametrize('registry', ['objects', 'sources', 'entries'])
def test_duplicate_ids_locate_the_registry(tmp_path: Path, registry: str) -> None:
  data = _data()
  original = _load(data, tmp_path)
  identifier = next(iter(getattr(original, registry)))
  records: list[Any] = [
    tuple(original.objects.values()), tuple(original.sources.values()), tuple(original.entries.values()),
  ]
  index = ('objects', 'sources', 'entries').index(registry)
  records[index] += (records[index][0],)
  data[registry].append(data[registry][0])
  for call in (lambda: KnowledgeBase(*records), lambda: _load(data, tmp_path)):
    with pytest.raises(ValueError) as caught:
      call()
    assert str(caught.value) == f'{registry}: Duplicate identifier: {identifier}'


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeObject KnowledgeSource KnowledgeEntry')
@pytest.mark.parametrize('record_type,args', [
  (KnowledgeObject, ('tiangan', '对象')), (KnowledgeSource, ('作品',)),
  (KnowledgeEntry, (('object',), '正文')),
])
def test_id_validation_does_not_call_repr(record_type: type[Any], args: tuple[Any, ...]) -> None:
  class Unprintable:
    def __repr__(self) -> str:
      raise RuntimeError('Unexpected repr call')
  class UnprintableText(str):
    def __repr__(self) -> str:
      raise RuntimeError('Unexpected repr call')
  nested: list[object] = []
  for _ in range(2000):
    nested = [nested]
  id_field = fields(record_type)[0].name
  for value in (10**5000, Unprintable(), nested):
    with pytest.raises(TypeError) as caught:
      record_type(value, *args)
    assert str(caught.value) == f'Expected str, got {type(value)}; field: {id_field}'
  record = record_type(UnprintableText('identifier'), *args)
  assert getattr(record, id_field) == 'identifier'


@pytest.mark.input_contract('bazi.knowledge', 'KnowledgeEntry')
@pytest.mark.parametrize('field', ['objects', 'topics', 'sources'])
def test_duplicate_text_does_not_call_repr(field: str) -> None:
  class UnprintableText(str):
    def __repr__(self) -> str:
      raise RuntimeError('Unexpected repr call')
  value = UnprintableText('reference')
  replacements: dict[str, Any] = {field: (value, value)}
  with pytest.raises(ValueError) as caught:
    replace(KnowledgeEntry('entry', ('object',), '正文'), **replacements)
  assert str(caught.value) == f"Duplicate reference: ['reference']; field: {field}"
