# Copyright (C) 2026 Ningqi Wang (0xf3cd) <https://github.com/0xf3cd>

from datetime import date, datetime

import pytest

from bazi.bazi import Bazi
from bazi.bazi_chart import BaziChart
from bazi.context_matching import (
  ContextResult, evaluate_context, NatalObservation, TransitObservation,
  YearCoordinate, MonthCoordinate, DateCoordinate, MomentCoordinate,
)
from bazi.analyzer.relationship import RelationshipEvidence
from bazi.defines import Tiangan, DizhiRelation
from bazi.defines import Dizhi as _Dizhi
from bazi.knowledge import KnowledgeBase
from bazi.school import BaziConfig, BaziSchool, PeiouXingDef
from bazi.transits import TransitKind, TransitSet
from bazi.defines import Ganzhi

from matching_samples import PALACE, TOUGAN, RELATED_PALACE, RELATED_TOUGAN, rel_match, chart_from
from matching_samples import relationship_evidence, obtained_transits


def test_month_and_date_coordinates_render() -> None:
  c = chart_from('2000-01-01 12:00', 'male')
  observation = TransitObservation(
    (TransitKind.DAYUN, TransitKind.LIUNIAN),
    MonthCoordinate(ganzhi_year=2024, ganzhi_month=_Dizhi.辰),
  )
  result = evaluate_context(c, criterion_id=TOUGAN, observation=observation)
  assert result.observation == observation and isinstance(result.evidence, RelationshipEvidence)
  assert result.reference_ids == (RELATED_TOUGAN,)
  evidence = relationship_evidence(result)
  assert evidence.star_target.tiangan is Tiangan.癸 and evidence.star_target.dizhi == (_Dizhi.子,)
  assert evidence.transits == TransitSet(dayun=Ganzhi.from_str('甲戌'), liunian=Ganzhi.from_str('甲辰'))
  assert '范围：原局与所选流运；坐标=按月；干支年=2024；干支月=辰；' in result.render()
  assert '请求种类=大运、流年；取得种类=大运、流年；未取得种类=无' in result.render()
  at_date = evaluate_context(c, criterion_id=TOUGAN, observation=TransitObservation(
    (TransitKind.LIUNIAN, TransitKind.LIUYUE, TransitKind.LIURI),
    DateCoordinate(solar_date=date(2024, 4, 10)),
  ))
  assert at_date.criterion.scope_complete is True
  assert relationship_evidence(at_date).transits is not None
  assert '坐标=按日；公历日=2024-04-10' in at_date.render()


def test_coordinate_year_displays_as_integer() -> None:
  for coordinate in (YearCoordinate(True), MonthCoordinate(True, _Dizhi.辰)):
    result = rel_match(observation=TransitObservation((TransitKind.LIUNIAN,), coordinate))
    assert '干支年=1；' in result.render()


def test_palace_verdict_matches_observations() -> None:
  # 宫刑冲: the male chart with 子午冲＋午午自刑 is SATISFIED; the 丙寅 day chart without 刑 or 冲 is NOT_SATISFIED.
  satisfied = rel_match()
  assert satisfied.criterion.status == 'SATISFIED' and satisfied.criterion.reason == 'premise_satisfied'
  assert satisfied.criterion.scope_complete is True
  assert dict(satisfied.criterion.observations) == {'day_pillar_in_chong': True, 'day_pillar_in_xing': True}
  assert '已知观察：日柱地支是否参与冲：是；日柱地支是否参与刑：是' in satisfied.render()
  unsatisfied = rel_match(birth='2000-01-09 12:00')
  assert unsatisfied.criterion.status == 'NOT_SATISFIED' and unsatisfied.criterion.reason == 'required_classification_absent'
  assert '事实判别：不满足；缺少所需事实；范围完整' in unsatisfied.render().splitlines()
  assert dict(unsatisfied.criterion.observations) == {'day_pillar_in_chong': False, 'day_pillar_in_xing': False}
  assert '已知观察：日柱地支是否参与冲：否；日柱地支是否参与刑：否' in unsatisfied.render()
  for result in (satisfied, unsatisfied):
    assert isinstance(result.evidence, RelationshipEvidence)


def test_tougan_verdict_matches_observations() -> None:
  # 透干: a visible 辛明干 is SATISFIED; 藏干 only record facts and never satisfy 「透」.
  visible = rel_match(TOUGAN, birth='2000-01-29 06:00')
  assert visible.criterion.status == 'SATISFIED'
  assert dict(visible.criterion.observations) == {'target_stem_visible': True, 'target_stem_hidden': True}
  hidden_only = rel_match(TOUGAN, birth='2000-01-01 12:00') # 丑 hides 辛; no 辛 in 明干.
  assert hidden_only.criterion.status == 'NOT_SATISFIED'
  assert dict(hidden_only.criterion.observations) == {'target_stem_visible': False, 'target_stem_hidden': True}
  for result in (visible, hidden_only):
    assert isinstance(result.evidence, RelationshipEvidence)


def test_relationship_scope_missing_data_paths() -> None:
  c = chart_from('2000-01-01 12:00', 'male') # born 2000-01-01, 干支年 1999.
  # Missing query coordinate: kinds stay explicitly non-empty; UNKNOWN/missing_transit_coordinate with transits None.
  no_coordinate = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN, TransitKind.DAYUN),
  ))
  assert no_coordinate.criterion.status == 'UNKNOWN' and no_coordinate.criterion.reason == 'missing_transit_coordinate'
  assert no_coordinate.criterion.scope_complete is False
  assert relationship_evidence(no_coordinate).transits is None
  # Before birth: the entry returns None → transit_unavailable.
  before_birth = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN,), YearCoordinate(ganzhi_year=1998),
  ))
  assert before_birth.criterion.reason == 'transit_unavailable'
  assert relationship_evidence(before_birth).transits is None
  # A DAY-precision at_moment entry is unavailable → transit_unavailable.
  day_precision = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN,), MomentCoordinate(solar_moment=datetime(2024, 4, 10, 12)),
  ))
  assert day_precision.criterion.reason == 'transit_unavailable'
  for result in (no_coordinate, before_birth, day_precision):
    rendered = result.render()
    assert '请求种类=' in rendered and '未取得种类=' in rendered


def test_partial_kinds_keep_obtained_evidence() -> None:
  c = chart_from('2000-01-01 12:00', 'male')
  # No 小运 after adulthood: requesting {小运, 大运} obtains only 大运 → UNKNOWN/transit_unavailable, evidence of obtained kinds kept.
  partial = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.XIAOYUN, TransitKind.DAYUN), YearCoordinate(ganzhi_year=2024),
  ))
  assert partial.criterion.reason == 'transit_unavailable' and partial.criterion.scope_complete is False
  assert tuple(obtained_transits(partial)) == (TransitKind.DAYUN,)
  assert isinstance(partial.observation, TransitObservation) and partial.observation.kinds == (TransitKind.XIAOYUN, TransitKind.DAYUN)
  assert '请求种类=小运、大运；取得种类=大运；未取得种类=小运' in partial.render()
  assert '  宫·半合：日柱 戊午、大运 甲戌' in partial.render().splitlines()


def test_missing_kinds_return_no_transits() -> None:
  c = chart_from('2000-01-01 12:00', 'male')
  # Fully missing: only 小运 requested and none that year → empty intersection, transits None; the underlying select exception is not raised.
  all_missing = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.XIAOYUN,), YearCoordinate(ganzhi_year=2024),
  ))
  assert all_missing.criterion.reason == 'transit_unavailable'
  assert relationship_evidence(all_missing).transits is None
  assert isinstance(all_missing.observation, TransitObservation) and all_missing.observation.kinds == (TransitKind.XIAOYUN,)


def test_complete_kinds_keep_fixed_order() -> None:
  c = chart_from('2000-01-01 12:00', 'male')
  # All requested kinds obtained: verdict per the criterion, obtained set in fixed order.
  complete = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN, TransitKind.DAYUN), YearCoordinate(ganzhi_year=2024),
  ))
  assert complete.criterion.status == 'SATISFIED' and complete.criterion.scope_complete is True
  assert tuple(kind for kind, _ in obtained_transits(complete).items) == (TransitKind.DAYUN, TransitKind.LIUNIAN)
  assert isinstance(complete.observation, TransitObservation) and complete.observation.kinds == (TransitKind.DAYUN, TransitKind.LIUNIAN)


def test_moment_microseconds_equal_but_recorded() -> None:
  c = BaziChart(Bazi.create('2000-01-01 12:00', 'male', BaziConfig.from_values(precision='hour')))
  observation_a = TransitObservation(
    (TransitKind.LIUNIAN, TransitKind.LIUYUE),
    MomentCoordinate(solar_moment=datetime(2024, 4, 10, 12, 30, 0, 500000)),
  )
  observation_b = TransitObservation(
    (TransitKind.LIUNIAN, TransitKind.LIUYUE),
    MomentCoordinate(solar_moment=datetime(2024, 4, 10, 12, 29, 59, 750000)),
  )
  left = evaluate_context(c, criterion_id=PALACE, observation=observation_a)
  right = evaluate_context(c, criterion_id=PALACE, observation=observation_b)
  assert left.criterion == right.criterion and left.evidence == right.evidence
  assert left != right # Results keep the request as given, with no fake sub-second precision.
  assert isinstance(left.observation, TransitObservation) and isinstance(right.observation, TransitObservation)
  assert isinstance(left.observation.coordinate, MomentCoordinate)
  assert left.observation.coordinate.solar_moment.microsecond == 500000
  assert left.observation.coordinate.solar_moment.isoformat() == '2024-04-10T12:30:00.500000'
  assert (
    '范围：原局与所选流运；坐标=按时刻；时刻=2024-04-10T12:30:00.500000；'
    '请求种类=流年、流月；取得种类=流年、流月；未取得种类=无'
  ) in left.render().splitlines()


@pytest.mark.parametrize('criterion_id,claim_id', [(PALACE, RELATED_PALACE), (TOUGAN, RELATED_TOUGAN)])
def test_relationship_reference_matrix(criterion_id: str, claim_id: str) -> None:
  # Reference IDs depend on gender, not the structural verdict.
  male = chart_from('2000-01-01 12:00', 'male')
  female = chart_from('2000-01-01 12:00', 'female')
  # Male × SATISFIED/NOT_SATISFIED/UNKNOWN (two reasons): ID returned.
  for result in (
    evaluate_context(male, criterion_id=criterion_id, observation=NatalObservation()),
    evaluate_context(chart_from('2000-01-29 06:00', 'male'), criterion_id=criterion_id, observation=NatalObservation()),
    evaluate_context(chart_from('2000-01-09 12:00', 'male'), criterion_id=criterion_id, observation=NatalObservation()),
    evaluate_context(male, criterion_id=criterion_id, observation=TransitObservation((TransitKind.LIUNIAN,))),
    evaluate_context(male, criterion_id=criterion_id, observation=TransitObservation(
      (TransitKind.LIUNIAN,), YearCoordinate(ganzhi_year=1998))),
  ):
    assert result.reference_ids == (claim_id,)
    rendered = result.render()
    assert '参考条目：' + claim_id in rendered
    assert KnowledgeBase.load().entry(claim_id).text not in rendered
    # NOT_SATISFIED/UNKNOWN use the same reference wording as SATISFIED; no 「已核结构命中」 appears.
    assert '已核结构命中' not in rendered
    status = {'SATISFIED': '满足', 'NOT_SATISFIED': '不满足', 'UNKNOWN': '无法判断'}
    assert f'事实判别：{status[result.criterion.status]}；' in rendered
    assert '事实判别不表示原文完整条件已满足，也不表示现实事件成立。' in rendered
    assert '前提满足只表示本范围内的原作使用条件满足' not in rendered

  # Female charts keep the structural verdict without the male-only references.
  female_result = evaluate_context(female, criterion_id=criterion_id, observation=NatalObservation())
  assert female_result.reference_ids == () and '参考条目：' not in female_result.render()
  assert female_result.criterion.scope_complete # Female charts are still evaluated by the structural criteria.
  knowledge = KnowledgeBase.load()
  assert knowledge.entry(RELATED_PALACE).text and knowledge.entry(RELATED_TOUGAN).text

def test_transits_flip_palace_tougan_verdicts() -> None:
  # Male chart born 2000-01-09 12:00 (己卯丁丑丙寅甲午): the chosen 岁运 really flip the verdict.
  c = chart_from('2000-01-09 12:00', 'male')

  def verdict(criterion_id: str, year: int | None) -> ContextResult:
    observation = NatalObservation() if year is None else TransitObservation(
      (TransitKind.DAYUN, TransitKind.LIUNIAN), YearCoordinate(ganzhi_year=year),
    )
    return evaluate_context(c, criterion_id=criterion_id, observation=observation)

  # 宫刑冲: NOT at birth; SAT in 2016 (乙亥大运、丙申流年, 申寅刑冲); NOT again in 2021／2024.
  assert verdict(PALACE, None).criterion.status == 'NOT_SATISFIED'
  flipped = verdict(PALACE, 2016)
  assert flipped.criterion.status == 'SATISFIED' and flipped.criterion.reason == 'premise_satisfied'
  assert flipped.criterion.scope_complete is True
  assert dict(flipped.criterion.observations) == {'day_pillar_in_chong': True, 'day_pillar_in_xing': True}
  assert obtained_transits(flipped) == TransitSet(dayun=Ganzhi.from_str('乙亥'), liunian=Ganzhi.from_str('丙申'))
  for year in (2021, 2024):
    stayed = verdict(PALACE, year)
    assert stayed.criterion.status == 'NOT_SATISFIED' and stayed.criterion.scope_complete is True
  # 透干: NOT at birth (辛 only hidden in 丑); SAT in 2021 (甲戌大运、辛丑流年, 辛明透); NOT again in 2024.
  assert verdict(TOUGAN, None).criterion.status == 'NOT_SATISFIED'
  assert verdict(TOUGAN, 2021).criterion.status == 'SATISFIED'
  assert verdict(TOUGAN, 2024).criterion.status == 'NOT_SATISFIED'


def test_render_labels_categories_scopes() -> None:
  # Sections and categories asserted by value: a combo in both 宫 and 星 categories is listed with each label, not just the section headers.
  natal = rel_match(PALACE, birth='2000-01-01 12:00')
  rendered = natal.render()
  assert (
    '证据：原局内部\n'
    '  宫·刑：日柱 戊午、时柱 戊午\n'
    '  宫·冲：月柱 丙子、日柱 戊午\n'
    '  宫·破：年柱 己卯、日柱 戊午\n'
    '  宫·生：年柱 己卯、日柱 戊午\n'
    '  宫·克：月柱 丙子、日柱 戊午\n'
    '  星·刑：年柱 己卯、月柱 丙子\n'
    '  星·冲：月柱 丙子、日柱 戊午\n'
    '  星·冲：月柱 丙子、时柱 戊午\n'
    '  星·生：年柱 己卯、月柱 丙子\n'
    '  星·克：月柱 丙子、日柱 戊午\n'
    '  星·克：月柱 丙子、时柱 戊午'
  ) in rendered
  assert '证据：原局×岁运；无' in rendered and '证据：岁运内部；无' in rendered
  # Cross-group combos land in the 原局×岁运 section; the 2016 岁运 flips the 宫刑冲 criterion from NOT to SAT.
  transits = evaluate_context(chart_from('2000-01-09 12:00', 'male'), criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.DAYUN, TransitKind.LIUNIAN), YearCoordinate(ganzhi_year=2016),
  ))
  rendered = transits.render()
  assert (
    '范围：原局与所选流运；坐标=按年；干支年=2016；'
    '请求种类=大运、流年；取得种类=大运、流年；未取得种类=无'
  ) in rendered.splitlines()
  assert (
    '证据：原局×岁运\n'
    '  宫·六合：日柱 丙寅、大运 乙亥\n'
    '  宫·刑：日柱 丙寅、流年 丙申\n'
    '  宫·冲：日柱 丙寅、流年 丙申\n'
    '  宫·破：日柱 丙寅、大运 乙亥\n'
    '  宫·生：日柱 丙寅、大运 乙亥\n'
    '  宫·克：日柱 丙寅、流年 丙申'
  ) in rendered
  # 明干 category: 辛 shows in the 2021 辛丑流年, so transit 明干 combos carry the 「明干」 label; pure-transit combos land in the 岁运内部 section.
  toug = evaluate_context(chart_from('2000-01-09 12:00', 'male'), criterion_id=TOUGAN, observation=TransitObservation(
    (TransitKind.DAYUN, TransitKind.LIUNIAN), YearCoordinate(ganzhi_year=2021),
  ))
  rendered = toug.render()
  assert '证据出现：流年 辛丑；明干；辛' in rendered.splitlines()
  assert '明干·合：日柱 丙寅、流年 辛丑' in rendered
  assert '明干·生：年柱 己卯、流年 辛丑' in rendered
  assert rendered.count('明干·克：') == 4
  assert '证据：岁运内部\n  明干·克：大运 甲戌、流年 辛丑' in rendered


def test_cross_group_gong_precise_participants() -> None:
  # Male chart 戊寅己未甲申甲戌 (1998-08-05 20:00): at_year 2054 (干支年 label, 甲戌流年) queried for real.
  c = chart_from('1998-08-05 20:00', 'male')
  result = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN,), YearCoordinate(ganzhi_year=2054),
  ))
  assert result.criterion.status == 'SATISFIED' and result.criterion.scope_complete is True
  evidence = relationship_evidence(result)
  assert evidence is not None and evidence.transits is not None
  assert evidence.transits == TransitSet(liunian=Ganzhi.from_str('甲戌'))
  # 拱会 is exactly 原局内部 {2,3} and 原局×岁运 {2,4}; index 2 is the day pillar 甲申,
  # index 4 is the 甲戌流年 chosen via the at_year entry (first item of the only requested kind; transit indexes start at 4).
  assert [sorted(o.index for o in combo) for combo in evidence.house_relations[DizhiRelation.拱会]] == [[2, 3], [2, 4]]
  participants = {
    occurrence.index: str(occurrence.ganzhi)
    for combo in evidence.house_relations[DizhiRelation.拱会]
    for occurrence in combo
  }
  assert participants == {2: '甲申', 3: '甲戌', 4: '甲戌'}


def test_yinyanggan_evaluation_input_identity() -> None:
  # Male chart with 乙 day master (2000-01-08 12:00, 己卯丁丑乙丑壬午): the 阴阳干读法 targets 己 (丑、未).
  # The non-default definition remains part of the result's input identity.
  c = BaziChart(Bazi.create('2000-01-08 12:00', 'male', BaziConfig(school=BaziSchool(peiou_xing_def=PeiouXingDef.YINYANGGAN))))
  result = evaluate_context(c, criterion_id=TOUGAN, observation=TransitObservation(
    (TransitKind.LIUNIAN,), YearCoordinate(ganzhi_year=2024),
  ))
  assert result.criterion.status == 'SATISFIED' and result.criterion.reason == 'premise_satisfied'
  evidence = relationship_evidence(result)
  assert evidence is not None
  assert evidence.star_target.tiangan is Tiangan.己 and evidence.star_target.dizhi == (_Dizhi.丑, _Dizhi.未)
  assert result.bazi.config.school.peiou_xing_def is PeiouXingDef.YINYANGGAN
  assert '流派选项=peiou_xing_def=YINYANGGAN' in result.render()


def test_location_chart_evaluation_input() -> None:
  # Location chart (真太阳时) combined with a 婚恋 observation and an at_year query.
  c = BaziChart(Bazi.create(
    '2024-01-01T12:00:00+14:00', 'male',
    BaziConfig.from_values(precision='minute'), longitude=-157.4,
  ))
  result = evaluate_context(c, criterion_id=PALACE, observation=TransitObservation(
    (TransitKind.LIUNIAN,), YearCoordinate(ganzhi_year=2024),
  ))
  assert result.criterion.status == 'SATISFIED' and result.criterion.scope_complete is True
  assert result.bazi == c.bazi and result.bazi.location_time is not None
  assert result.bazi.location_time == c.bazi.location_time
  for value in (
    result.bazi.location_time.canonical_instant.isoformat(), result.bazi.location_time.civil_time.isoformat(),
    str(result.bazi.location_time.longitude), result.bazi.location_time.apparent_time.isoformat(),
  ):
    assert value in result.render()
