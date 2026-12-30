# Copyright (C) 2026 Ningqi Wang (0xf3cd) <https://github.com/0xf3cd>

import json
import platform
import shutil
import sys
from pathlib import Path

import pytest

from bazi import cli
from bazi.knowledge import DEFAULT_SOURCE_PATH, KnowledgeBase

from cli_runner import ROOT, KNOWLEDGE_BASE, MATCH_ARGS, run_cli, run_guarded_script, assert_cli_error


def test_query_needs_no_birth_input_or_writes(tmp_path: Path) -> None:
  result = run_guarded_script(tmp_path, (
    'knowledge', '丁', '--topic', '历史象', '--source', 'yuanhai_ziping_stem_symbols_p70', '--show-sources',
  ))
  assert result.returncode == 0, result.stderr
  for text in ('tiangan.ding.lamp_symbol', '丁火有烛灯之象。', '第 70 页', '支持范围：', '来源说明：'):
    assert text in result.stdout
  assert '出生时刻：' not in result.stdout and '丁为阴火。' not in result.stdout
  assert list(tmp_path.iterdir()) == []


def test_open_premises_survive_default_reading(tmp_path: Path) -> None:
  result = run_cli(tmp_path, 'knowledge', '庚', '--topic', '性格')
  assert result.returncode == 0, result.stderr
  for text in ('后天有教养', '盘外前提', '有制有化尚未定义'):
    assert text in result.stdout
  ding = run_cli(tmp_path, 'knowledge', '丁')
  assert ding.returncode == 0 and '丁为阴火。' in ding.stdout and '丁火有烛灯之象。' in ding.stdout


def test_validation_and_empty_query(tmp_path: Path) -> None:
  result = run_cli(tmp_path, 'knowledge', '--validate-knowledge')
  assert result.returncode == 0 and result.stdout == '校验通过：347 条目，58 对象，41 来源。\n'
  empty = run_cli(tmp_path, 'knowledge', 'wuxing.tu')
  assert empty.returncode == 0 and empty.stdout == '无匹配条目。可改用 --search 按关键词查找。\n'
  assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('args', [('--all',), ('--search', '甲')])
def test_empty_library_needs_no_query_hint(
  tmp_path: Path, args: tuple[str, ...], capsys: pytest.CaptureFixture[str],
) -> None:
  source = tmp_path / 'empty.json'
  source.write_text('{"schema_version": 4, "objects": [], "sources": [], "entries": []}', encoding='utf-8')
  assert cli.main(['knowledge', *args, '--knowledge-source', str(source)]) == 0
  captured = capsys.readouterr()
  assert captured.out == '知识库中没有条目。\n' and captured.err == ''


def test_edit_validate_reload_cycle(tmp_path: Path) -> None:
  data = json.loads(DEFAULT_SOURCE_PATH.read_text(encoding='utf-8'))
  next(e for e in data['entries'] if e['claim_id'] == 'tiangan.ding.lamp_symbol')['limits'] = ['本次编辑的限度。']
  source = tmp_path / 'source.json'
  source.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
  result = run_cli(tmp_path, 'knowledge', '丁', '--knowledge-source', str(source), '--validate-knowledge')
  assert result.returncode == 0, result.stderr
  restored = KnowledgeBase.load(source)
  assert result.stdout == '校验通过：347 条目，58 对象，41 来源。\n' + ''.join(
    restored.render(entry) + '\n\n' for entry in restored.query('丁')
  )
  assert '本次编辑的限度。' in result.stdout
  assert restored.sources == KNOWLEDGE_BASE.sources
  assert set(tmp_path.iterdir()) == {source}


def test_minimal_source_and_ambiguous_name(tmp_path: Path) -> None:
  source = tmp_path / 'custom.json'
  objects = [{'object_id': 'custom.ding', 'kind': 'tiangan', 'name': '丁'}]
  data = {
    'schema_version': 4,
    'objects': objects,
    'sources': [],
    'entries': [{'claim_id': 'custom', 'objects': ['custom.ding'], 'text': '自定义文字。'}],
  }
  source.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
  result = run_cli(tmp_path, 'knowledge', '丁', '--knowledge-source', str(source))
  assert result.returncode == 0 and result.stdout == '条目：custom\n自定义文字。\n\n'
  objects.append({'object_id': 'other.ding', 'kind': 'concept', 'name': '丁'})
  source.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
  result = run_cli(tmp_path, 'knowledge', '丁', '--knowledge-source', str(source))
  assert result.returncode == 2 and 'custom.ding, other.ding' in result.stderr


@pytest.mark.parametrize('task', [('knowledge', '--validate-knowledge'), ('chart', '--knowledge'), (*MATCH_ARGS, '--knowledge')])
def test_bad_source_is_read_only(tmp_path: Path, task: tuple[str, ...]) -> None:
  source = tmp_path / 'source.json'
  payload = '{"schema_version":4,"schema_version":4}'
  source.write_text(payload, encoding='utf-8')
  result = run_cli(tmp_path, *task, '--knowledge-source', str(source))
  assert result.returncode == 2 and 'Duplicate JSON key' in result.stderr and not result.stdout
  assert source.read_text(encoding='utf-8') == payload and set(tmp_path.iterdir()) == {source}


def test_missing_bundled_source_is_explicit(tmp_path: Path) -> None:
  shutil.copytree(ROOT / 'bazi', tmp_path / 'bazi', ignore=shutil.ignore_patterns('__pycache__'))
  corpus = tmp_path / 'bazi/knowledge_data.json'
  custom = tmp_path / 'custom.json'
  custom.write_bytes(corpus.read_bytes())
  corpus.unlink()
  for task in (('chart', '--seed', '42'), MATCH_ARGS):
    result = run_cli(tmp_path, *task, checkout_root=tmp_path)
    assert result.returncode == 0, result.stderr
  result = run_cli(tmp_path, 'knowledge', '--validate-knowledge', checkout_root=tmp_path)
  assert result.returncode == 2 and 'No such file' in result.stderr
  result = run_cli(tmp_path, 'knowledge', '--validate-knowledge', '--knowledge-source', str(custom), checkout_root=tmp_path)
  assert result.returncode == 0 and '校验通过：' in result.stdout


@pytest.mark.parametrize('source_id', tuple(KNOWLEDGE_BASE.sources))
def test_cli_can_query_every_registered_source(tmp_path: Path, source_id: str) -> None:
  result = run_cli(tmp_path, 'knowledge', '--source', source_id)
  selected = KNOWLEDGE_BASE.query(source_id=source_id)
  expected = (
    ''.join(KNOWLEDGE_BASE.render(entry) + '\n\n' for entry in selected)
    if selected else '无匹配条目。可改用 --search 按关键词查找。\n'
  )
  assert result.returncode == 0 and result.stdout == expected


@pytest.mark.parametrize('bundled', [False, True])
@pytest.mark.parametrize('symlink', [False, True])
def test_chart_output_protects_editing_source(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], bundled: bool, symlink: bool,
) -> None:
  source = tmp_path / 'source.json'
  source.write_bytes(DEFAULT_SOURCE_PATH.read_bytes())
  before = source.read_bytes()
  target = tmp_path / 'output.txt' if symlink else source
  if symlink:
    try:
      target.symlink_to(source)
    except OSError as error:
      pytest.skip(f'Symlink unavailable: {error}')
  if bundled:
    monkeypatch.setattr(cli, 'DEFAULT_SOURCE_PATH', source)
  args = [] if bundled else ['--knowledge', '--knowledge-source', str(source)]
  with pytest.raises(SystemExit) as caught:
    cli.main(['chart', '--output', str(target), *args])
  assert caught.value.code == 2 and '--output 不能覆盖知识编辑源文件' in capsys.readouterr().err
  assert source.read_bytes() == before


def _surrogate_source(tmp_path: Path) -> Path:
  data = json.loads(DEFAULT_SOURCE_PATH.read_text(encoding='utf-8'))
  for entry in data['entries']:
    entry['text'] = '\ud800'
  source = tmp_path / 'surrogate.json'
  source.write_text(json.dumps(data), encoding='utf-8')
  return source


@pytest.mark.optimized
@pytest.mark.parametrize('optimized', [False, True])
@pytest.mark.parametrize('task', [
  ('knowledge', '--all'), ('knowledge', '--all', '--validate-knowledge'),
  ('chart', '--seed', '42', '--knowledge'),
  ('chart', '--seed', '42', '--knowledge', '--output', 'chart.txt'),
  (*MATCH_ARGS, '--knowledge'),
])
def test_selected_surrogates_fail_before_output(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
  optimized: bool, task: tuple[str, ...],
) -> None:
  monkeypatch.chdir(tmp_path)
  source = _surrogate_source(tmp_path)
  before = source.read_bytes()
  export = tmp_path / 'chart.txt'
  export.write_text('previous export', encoding='utf-8')
  args = (*task, '--knowledge-source', str(source))
  with pytest.raises(SystemExit) as caught:
    cli.main(list(args))
  assert caught.value.code == 2
  captured = capsys.readouterr()
  assert captured.out == ''
  reason = captured.err.split(': error: ', 1)[1]
  identifier = next(identifier for identifier in KNOWLEDGE_BASE.entries if repr(identifier) in reason)
  assert reason == f'Unsupported surrogate in text; expected UTF-8 (entry {identifier!r})\n'
  result = run_cli(tmp_path, *args, optimized=optimized, env={'PYTHONIOENCODING': 'utf-8:strict'})
  assert_cli_error(result, task[0], reason.strip())
  assert result.stdout == '' and source.read_bytes() == before
  assert export.read_text(encoding='utf-8') == 'previous export'


@pytest.mark.optimized
def test_clean_entries_do_not_partially_print(
  tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
  source = _surrogate_source(tmp_path)
  data = json.loads(source.read_text())
  data['entries'][0]['text'] = 'A clean first entry.'
  source.write_text(json.dumps(data), encoding='utf-8')
  with pytest.raises(SystemExit) as caught:
    cli.main(['knowledge', '--all', '--validate-knowledge', '--knowledge-source', str(source)])
  assert caught.value.code == 2 and capsys.readouterr().out == ''


@pytest.mark.optimized
def test_filter_values_check_before_printing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
  data = json.loads(DEFAULT_SOURCE_PATH.read_text(encoding='utf-8'))
  data['entries'][0]['topics'] = ['aaa', '\ud800']
  source = tmp_path / 'filter.json'
  source.write_text(json.dumps(data), encoding='utf-8')
  args = ['knowledge', '--list-values', 'topic', '--knowledge-source', str(source)]
  with pytest.raises(SystemExit) as caught:
    cli.main(args)
  assert caught.value.code == 2
  captured = capsys.readouterr()
  assert captured.out == ''
  assert captured.err.endswith('bazi knowledge: error: Unsupported surrogate in text; expected UTF-8 (topic)\n')
  result = run_cli(tmp_path, *args, optimized=True)
  assert result.returncode == 2 and result.stdout == ''
  assert 'expected UTF-8 (topic)' in result.stderr and 'Traceback' not in result.stderr


def test_validation_does_not_render_all_entries(tmp_path: Path) -> None:
  data = {
    'schema_version': 4,
    'objects': [
      {'object_id': 'tiangan.ding', 'kind': 'tiangan', 'name': '丁'},
      {'object_id': 'wuxing.mu', 'kind': 'wuxing', 'name': '木'},
    ],
    'sources': [],
    'entries': [{'claim_id': 'unselected', 'objects': ['wuxing.mu'], 'text': '\ud800'}],
  }
  source = tmp_path / 'unselected.json'
  source.write_text(json.dumps(data), encoding='utf-8')
  knowledge = KnowledgeBase.load(source)
  assert '\ud800' in knowledge.render(knowledge.entry('unselected'))
  for task in (
    ('knowledge', '--validate-knowledge'), ('knowledge', '丁'),
    ('chart', '--seed', '42', '--knowledge'), (*MATCH_ARGS, '--knowledge'),
  ):
    result = run_cli(tmp_path, *task, '--knowledge-source', str(source))
    assert result.returncode == 0, result.stderr
  overview = run_cli(tmp_path, 'knowledge', '--knowledge-source', str(source))
  validated = run_cli(tmp_path, 'knowledge', '--validate-knowledge', '--knowledge-source', str(source))
  assert overview.stdout.splitlines()[0] == '知识库：1 条目，2 对象，0 来源。'
  assert validated.stdout == '校验通过：1 条目，2 对象，0 来源。\n'


@pytest.mark.optimized
@pytest.mark.parametrize('task', [
  ('knowledge', '丁'), ('chart', '--seed', '42', '--knowledge'), (*MATCH_ARGS, '--knowledge'),
])
@pytest.mark.parametrize('error_type', [TypeError, ValueError, OSError, RuntimeError, RecursionError])
def test_knowledge_render_faults_propagate(
  monkeypatch: pytest.MonkeyPatch, task: tuple[str, ...], error_type: type[Exception],
) -> None:
  error = error_type('Internal knowledge rendering failure')
  def fail(*args: object, **kwargs: object) -> str:
    raise error
  monkeypatch.setattr(KnowledgeBase, 'render', fail)
  with pytest.raises(error_type) as caught:
    cli.main(list(task))
  assert caught.value is error


@pytest.mark.optimized
@pytest.mark.parametrize('task', [
  ('knowledge',), ('knowledge', '--all'), ('knowledge', '--list-values', 'topic'),
  ('chart', '--seed', '42', '--knowledge'), (*MATCH_ARGS, '--knowledge'),
])
def test_parser_recursion_uses_fixed_cli_error(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], task: tuple[str, ...],
) -> None:
  source = tmp_path / 'source.json'
  source.write_text('{}', encoding='utf-8')
  error = RecursionError('interpreter-specific details')
  def fail(*args: object, **kwargs: object) -> None:
    raise error
  monkeypatch.setattr(json, 'loads', fail)
  with pytest.raises(RecursionError) as library:
    KnowledgeBase.load(source)
  assert library.value is error
  with pytest.raises(SystemExit) as caught:
    cli.main([*task, '--knowledge-source', str(source)])
  assert caught.value.code == 2
  captured = capsys.readouterr()
  assert captured.out == ''
  assert captured.err.endswith(f'bazi {task[0]}: error: Knowledge JSON nesting exceeds parser limit\n')
  assert 'interpreter-specific details' not in captured.err


@pytest.mark.optimized
@pytest.mark.skipif(
  sys.version_info[:2] != (3, 11) or platform.python_implementation() != 'CPython',
  reason='Real decoder recursion is exercised on CPython 3.11; newer interpreters use injection.',
)
def test_real_deep_json_uses_recursion_diagnostic(tmp_path: Path) -> None:
  payload = '{"schema_version":4,"objects":' + '[' * 2000 + '0' + ']' * 2000 + ',"sources":[],"entries":[]}'
  with pytest.raises(RecursionError):
    json.loads(payload)
  source = tmp_path / 'deep.json'
  source.write_text(payload, encoding='utf-8')
  for optimized in (False, True):
    result = run_cli(
      tmp_path, 'knowledge', '--validate-knowledge', '--knowledge-source', str(source), optimized=optimized,
    )
    assert_cli_error(result, 'knowledge', 'Knowledge JSON nesting exceeds parser limit')
    assert result.stderr.endswith('bazi knowledge: error: Knowledge JSON nesting exceeds parser limit\n')
    assert result.stdout == ''


@pytest.mark.optimized
def test_non_utf8_stdout_is_not_an_input_error(tmp_path: Path) -> None:
  result = run_cli(tmp_path, 'knowledge', '丁', env={'PYTHONIOENCODING': 'ascii:strict'})
  assert result.returncode == 1 and 'UnicodeEncodeError' in result.stderr and 'Traceback' in result.stderr
  assert 'bazi knowledge: error:' not in result.stderr


@pytest.mark.optimized
def test_export_checks_encoding_before_opening(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
  target = tmp_path / 'existing.txt'
  target.write_text('previous export', encoding='utf-8')
  monkeypatch.setattr(cli, '_get_basic_info', lambda chart: '\ud800')
  with pytest.raises(ValueError, match='^Unsupported surrogate in text; expected UTF-8$'):
    cli.main(['chart', '--seed', '42', '--output', str(target)])
  captured = capsys.readouterr()
  assert captured.out == captured.err == ''
  assert target.read_text(encoding='utf-8') == 'previous export'


@pytest.mark.optimized
@pytest.mark.parametrize('optimized', [False, True])
@pytest.mark.parametrize('exporting', [False, True])
def test_ambiguous_surrogate_ids_use_error_exit(
  tmp_path: Path, capsys: pytest.CaptureFixture[str], optimized: bool, exporting: bool,
) -> None:
  source = tmp_path / 'ambiguous.json'
  source.write_text(json.dumps({
    'schema_version': 4,
    'objects': [
      {'object_id': 'good', 'kind': 'tiangan', 'name': '甲'},
      {'object_id': 'bad\ud800', 'kind': 'tiangan', 'name': '甲'},
    ],
    'sources': [], 'entries': [],
  }), encoding='utf-8')
  target = tmp_path / 'existing.txt'
  target.write_text('previous export', encoding='utf-8')
  args = [
    'chart', '--birth-time', '2024-04-10 12:00', '--gender', 'male',
    '--knowledge', '--knowledge-source', str(source),
    *(['--output', str(target)] if exporting else []),
  ]
  with pytest.raises(SystemExit) as caught:
    cli.main(args)
  assert caught.value.code == 2
  captured = capsys.readouterr()
  assert captured.out == ''
  assert captured.err.endswith('bazi chart: error: Unsupported surrogate in text; expected UTF-8 (object_id)\n')
  result = run_cli(tmp_path, *args, optimized=optimized, env={'PYTHONIOENCODING': 'utf-8:strict'})
  assert_cli_error(result, 'chart', 'expected UTF-8 (object_id)')
  assert result.stdout == '' and target.read_text(encoding='utf-8') == 'previous export'
