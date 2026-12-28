"""Finishing a print with another spool: overflow transfer, tare and sync idempotency."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import склад as stock  # noqa: E402
from test_stock import B_PETG, PREFIX, Printer, at, job  # noqa: E402

ADDRESS = 'http://printer.test'
NOW = at(10000)
PAGE = (Path(__file__).resolve().parents[1] / 'plugin' / 'страница.html').read_text(encoding='utf-8')


def make_overflow(tmp_path, used=112.34):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    source = s.создать(B_PETG, номинал_г=100, дата='2000-01-01')
    printed = job('0000F1', PREFIX + B_PETG, [used])
    printer = Printer(jobs=[printed])
    s.синхронизировать(ADDRESS, printer.get)
    return s, source, printer


def add_target(s, reserve=False, date='2000-01-01'):
    return s.создать(B_PETG, запас=reserve, дата=date)


def make_active(tmp_path, expected=115.0, reserve=False):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    source = s.создать(B_PETG, номинал_г=100, дата='2000-01-01')
    printed = job('0000F1', PREFIX + B_PETG, [expected], status='in_progress')
    printer = Printer(jobs=[printed])
    s.синхронизировать(ADDRESS, printer.get)
    target = add_target(s, reserve=reserve)
    return s, source, target, printer


def finish_active(printer, status='completed', used=1000.0):
    printed = printer.jobs[0]
    printed.update(status=status, end_time=printed['start_time'] + 600, filament_used=used)


def view_spool(s, spool):
    return next(k for k in s.вид()['катушки'] if k['id'] == spool['id'])


def original_writeoff(s):
    return next(w for w in s.д['списания'] if w['задача'] == '0000F1')


def test_view_reports_overflow_and_the_last_writeoff(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    shown = view_spool(s, source)
    assert shown['расчётный_г'] == -12.3
    assert shown['перерасход_г'] == 12.3
    assert shown['последнее_списание'] == {
        'файл': 'model-0000F1.gcode', 'г': 112.34, 'дата': original_writeoff(s)['дата']}


@pytest.mark.parametrize('used', [100.4])
def test_view_ignores_a_rounding_size_minus(tmp_path, used):
    s, source, _ = make_overflow(tmp_path, used=used)
    shown = view_spool(s, source)
    assert shown['расчётный_г'] == -0.4
    assert shown['перерасход_г'] == 0.0 and shown['последнее_списание'] is None


def test_view_does_not_round_049_up_to_an_overflow_warning(tmp_path):
    s, source, _ = make_overflow(tmp_path, used=100.49)
    shown = view_spool(s, source)
    assert shown['расчётный_г'] == -0.5
    assert shown['перерасход_г'] == 0.0 and shown['последнее_списание'] is None


@pytest.mark.parametrize('state', ['закончилась', 'не_учитывать'])
def test_view_hides_overflow_from_closed_and_untracked_spools(tmp_path, state):
    s, source, _ = make_overflow(tmp_path)
    if state == 'закончилась':
        s.закончить(source['id'])
    else:
        s.не_учитывать(source['id'])
    shown = view_spool(s, source)
    assert shown['перерасход_г'] == 0.0 and shown['последнее_списание'] is None


def test_transfer_to_an_open_spool_moves_exactly_the_overflow(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    result = s.добить_другой(source['id'], target['id'])

    assert result['источник'] == source['id'] and result['цель'] == target['id']
    assert result['перенесено_г'] == 12.3
    assert source['состояние'] == 'закончилась'
    assert s.остаток(target)['остаток_г'] == 987.7
    assert original_writeoff(s)['г'] == 100.04

    moved = result['списание']
    assert moved['задача'] == '0000F1:добор' and moved['слот'] == 0
    assert moved['катушка'] == target['id'] and moved['г'] == 12.3
    assert moved['перенос_с'] == source['id'] and moved['вручную'] is True
    assert moved['файл'] == 'model-0000F1.gcode'
    assert moved['принтер'] == original_writeoff(s)['принтер']
    reloaded = stock.Склад(str(tmp_path))
    assert reloaded.остаток(reloaded.найти(target['id']))['остаток_г'] == 987.7


def test_transfer_spreads_the_overflow_over_several_prints_newest_first(tmp_path):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    source = s.создать(B_PETG, номинал_г=100, дата='2000-01-01')
    printer = Printer(jobs=[job('0000F0', PREFIX + B_PETG, [110.0], seconds=3600),
                            job('0000F1', PREFIX + B_PETG, [5.0], seconds=7200)])
    s.синхронизировать(ADDRESS, printer.get)
    target = add_target(s)

    result = s.добить_другой(source['id'], target['id'])
    assert result['перенесено_г'] == 15.0
    by_job = {w['задача']: w['г'] for w in s.д['списания']}
    assert by_job == {'0000F0': 100.0, '0000F1': 0.0, '0000F1:добор': 15.0}
    assert sum(by_job.values()) == 115.0
    assert s.остаток(target)['остаток_г'] == 985.0


def test_transfer_to_reserve_opens_it_before_the_transferred_writeoff(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s, reserve=True, date='2000-01-01')
    saved, real_save = [], s.сохранить

    def save_once():
        saved.append(True)
        real_save()

    s.сохранить = save_once
    result = s.добить_другой(source['id'], target['id'])

    assert len(saved) == 1
    assert target['состояние'] == 'открыта'
    assert target['точка']['дата'] == at(9999)
    assert result['списание']['дата'] == NOW
    assert result['списание']['дата'] > target['точка']['дата']
    assert s.остаток(target)['остаток_г'] == 987.7


@pytest.mark.parametrize('weigh', [False, True])
def test_transfer_is_strictly_later_than_a_fresh_target_anchor(tmp_path, weigh):
    s, source, _ = make_overflow(tmp_path)
    target = s.создать(B_PETG, дата=NOW)
    if weigh:
        s.взвесить(target['id'], 1170, тара_г=170, дата=NOW)
    assert target['точка']['дата'] == NOW

    result = s.добить_другой(source['id'], target['id'])
    assert result['списание']['дата'] == at(10001)
    assert result['списание']['дата'] > target['точка']['дата']
    assert s.остаток(target)['остаток_г'] == 987.7


def test_transfer_accepts_explicit_grams_and_remembers_the_empty_bobbin(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    result = s.добить_другой(source['id'], target['id'], пустая_г=157, г='8.25')

    assert result['перенесено_г'] == 8.25
    assert s.остаток(target)['остаток_г'] == 991.8 and s.остаток(target)['списано_г'] == 8.25
    assert original_writeoff(s)['г'] == 104.09
    assert source['тара_г'] == 157 and s.д['тары']['Brand'] == 157
    assert s.тара_для(source['пластик']) == 157


def test_repeated_moonraker_sync_does_not_duplicate_the_job(tmp_path):
    s, source, printer = make_overflow(tmp_path)
    target = add_target(s)
    s.добить_другой(source['id'], target['id'])
    before = copy.deepcopy(s.д['списания'])

    s.принтер()['последняя_задача'] = None
    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['списано'] == [] and result['без_катушки'] == []
    assert s.д['списания'] == before
    assert len([w for w in s.д['списания'] if w['задача'] == '0000F1']) == 1
    assert len([w for w in s.д['списания'] if w['задача'] == '0000F1:добор']) == 1
    assert s.остаток(target)['остаток_г'] == 987.7


def test_late_moonraker_sync_replaces_orca_confirmation_and_its_transfer(tmp_path):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    source = s.создать(B_PETG, номинал_г=100, дата='2000-01-01')
    plate = {'по_слотам': [115.0], 'пресеты': [PREFIX + B_PETG], 'цвета': [], 'принтер': None}
    task = s.записать_задание(plate, 'model-0000F1.gcode', дата=at(3000))
    s.подтвердить(task['id'], дата=at(3600))
    target = add_target(s)
    transferred = s.добить_другой(source['id'], target['id'])
    assert transferred['списание']['задание'] == task['id']

    printer = Printer(jobs=[job('0000F1', PREFIX + B_PETG, [115.0], seconds=3600)])
    s.синхронизировать(ADDRESS, printer.get)
    assert [(w['задача'], w['катушка'], w['г']) for w in s.д['списания']] == [
        ('0000F1', target['id'], 115.0)]
    assert task['задача'] == '0000F1'
    assert s.остаток(target)['остаток_г'] == 885.0

    s.принтер()['последняя_задача'] = None
    s.синхронизировать(ADDRESS, printer.get)
    assert len(s.д['списания']) == 1 and s.остаток(target)['остаток_г'] == 885.0


def test_enough_zeroes_the_anchor_and_clears_the_overflow(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    s.поправить(source['id'], 0)
    shown = view_spool(s, source)
    assert source['состояние'] == 'открыта'
    assert shown['точка']['остаток_г'] == 0.0 and shown['точка']['как'] == 'вручную'
    assert shown['перерасход_г'] == 0.0 and shown['последнее_списание'] is None


def test_transfer_rejects_the_same_or_an_unavailable_target(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    with pytest.raises(stock.ОтказСклада, match='другую катушку'):
        s.добить_другой(source['id'], source['id'])
    s.закончить(target['id'])
    with pytest.raises(stock.ОтказСклада, match='открытую катушку или катушку из запаса'):
        s.добить_другой(source['id'], target['id'])


def test_transfer_requires_an_open_source_with_overflow(tmp_path):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    source = s.создать(B_PETG, дата='2000-01-01')
    target = add_target(s)
    with pytest.raises(stock.ОтказСклада, match='нет перерасхода'):
        s.добить_другой(source['id'], target['id'])

    s2, source2, _ = make_overflow(tmp_path / 'closed')
    target2 = add_target(s2)
    s2.закончить(source2['id'])
    with pytest.raises(stock.ОтказСклада, match='только с открытой катушки'):
        s2.добить_другой(source2['id'], target2['id'])


@pytest.mark.parametrize('grams', [0, -1, 30001, 'abc'])
def test_transfer_validates_explicit_grams(tmp_path, grams):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    with pytest.raises(stock.ОтказСклада):
        s.добить_другой(source['id'], target['id'], г=grams)
    assert source['состояние'] == 'открыта' and s.остаток(target)['остаток_г'] == 1000


def test_invalid_empty_bobbin_leaves_a_reserve_target_untouched(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s, reserve=True)
    before = copy.deepcopy(s.д)

    with pytest.raises(stock.ОтказСклада, match='вес пустой бобины'):
        s.добить_другой(source['id'], target['id'], пустая_г=5)
    assert s.д == before
    assert target['состояние'] == 'запас'
    assert stock.Склад(str(tmp_path)).д == before


def test_stock_action_accepts_source_id_and_returns_the_fresh_view(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    s.сохранить()
    reply = stock.склад_обработать(
        {'действие': 'катушка_добить_другой', 'id': source['id'], 'цель': target['id']}, str(tmp_path))

    assert reply['источник'] == source['id'] and reply['цель'] == target['id']
    assert reply['перенесено_г'] == 12.3
    by_id = {k['id']: k for k in reply['склад']['катушки']}
    assert by_id[source['id']]['состояние'] == 'закончилась'
    assert by_id[target['id']]['остаток_г'] == 987.7


def test_view_reports_active_print_shortage_and_planned_target(tmp_path):
    s, source, target, _ = make_active(tmp_path)
    shown = view_spool(s, source)
    assert shown['нехватка_г'] == 15.0
    assert shown['печать_задача'] == {'принтер': 'p-1', 'задача': '0000F1', 'слот': 0,
                                      'файл': 'model-0000F1.gcode', 'ожидаемо_г': 115.0}
    assert shown['переход'] is None

    plan = s.запланировать_переход(source['id'], target['id'])
    assert plan == {'принтер': 'p-1', 'задача': '0000F1', 'слот': 0,
                    'источник': source['id'], 'цель': target['id'], 'дата': NOW}
    shown = view_spool(s, source)
    assert shown['переход'] == {'принтер': 'p-1', 'задача': '0000F1', 'слот': 0, 'цель': target['id'],
                                'цель_пластик': B_PETG, 'цель_цвет': '#808080',
                                'цель_название_цвета': '', 'цель_состояние': 'открыта'}
    assert view_spool(s, target)['печать_задача'] is None


def test_view_does_not_round_049_shortage_up_to_a_warning(tmp_path):
    s, source, _, _ = make_active(tmp_path, expected=100.49)
    shown = view_spool(s, source)
    assert shown['ожидаемо_г'] == 100.49 and shown['остаток_г'] == 100.0
    assert shown['нехватка_г'] == 0.0 and shown['переход'] is None


@pytest.mark.parametrize('reserve', [False, True])
def test_planned_transition_runs_once_when_print_completes(tmp_path, reserve):
    s, source, target, printer = make_active(tmp_path, reserve=reserve)
    s.запланировать_переход(source['id'], target['id'])
    finish_active(printer)

    result = s.синхронизировать(ADDRESS, printer.get)
    assert len(result['переходы']) == 1
    assert result['переходы'][0]['перенесено_г'] == 15.0
    assert source['состояние'] == 'закончилась' and target['состояние'] == 'открыта'
    assert s.остаток(target)['остаток_г'] == 985.0
    assert s.д['переходы'] == []
    amounts = {(w['задача'], w['катушка']): w['г'] for w in s.д['списания']}
    assert amounts == {('0000F1', source['id']): 100.0, ('0000F1:добор', target['id']): 15.0}

    before = copy.deepcopy(s.д['списания'])
    s.принтер()['последняя_задача'] = None
    again = s.синхронизировать(ADDRESS, printer.get)
    assert again['переходы'] == [] and s.д['списания'] == before
    assert s.остаток(target)['остаток_г'] == 985.0


def test_batch_early_cancel_does_not_use_the_next_print_to_trigger_a_transition(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    finish_active(printer, status='cancelled', used=400.0)
    printer.jobs.append(job('0000F2', PREFIX + B_PETG, [70.0], seconds=7200))

    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['переходы'] == []
    assert source['состояние'] == 'открыта'
    assert s.остаток(source)['остаток_г'] == 54.0
    assert s.остаток(target)['остаток_г'] == 1000.0
    assert s.д['переходы'] == [] and not any(w['задача'].endswith(':добор') for w in s.д['списания'])


def test_batch_completed_transition_charges_the_next_print_to_the_target(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    finish_active(printer)
    printer.jobs.append(job('0000F2', PREFIX + B_PETG, [70.0], seconds=7200))

    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['списано_г'] == 185.0
    assert result['переходы'][0]['перенесено_г'] == 15.0
    amounts = {(w['задача'], w['катушка']): w['г'] for w in s.д['списания']}
    assert amounts == {('0000F1', source['id']): 100.0,
                       ('0000F1:добор', target['id']): 15.0,
                       ('0000F2', target['id']): 70.0}
    assert source['состояние'] == 'закончилась'
    assert s.остаток(target)['остаток_г'] == 915.0 and s.д['переходы'] == []


def test_early_cancel_removes_plan_without_finishing_either_spool(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    finish_active(printer, status='cancelled', used=400.0)

    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['переходы'] == [] and result['списано_г'] == 46.0
    assert source['состояние'] == 'открыта' and target['состояние'] == 'открыта'
    assert s.остаток(source)['остаток_г'] == 54.0 and s.остаток(target)['остаток_г'] == 1000.0
    assert s.д['переходы'] == [] and not any(w['задача'].endswith(':добор') for w in s.д['списания'])


def test_late_cancel_transfers_the_actual_overflow(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    finish_active(printer, status='cancelled', used=900.0)

    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['переходы'][0]['перенесено_г'] == 3.5
    assert source['состояние'] == 'закончилась'
    assert s.остаток(target)['остаток_г'] == 996.5
    assert s.д['переходы'] == []
    amounts = {w['задача']: w['г'] for w in s.д['списания']}
    assert amounts == {'0000F1': 100.0, '0000F1:добор': 3.5}


def test_planned_target_can_be_changed_or_cancelled(tmp_path):
    s, source, first, printer = make_active(tmp_path)
    second = add_target(s)
    s.запланировать_переход(source['id'], first['id'])
    plan = s.запланировать_переход(source['id'], second['id'])
    assert len(s.д['переходы']) == 1 and plan['цель'] == second['id']
    s.синхронизировать(ADDRESS, printer.get)
    shown = view_spool(s, source)
    assert shown['переход']['цель'] == second['id'] and shown['печать_задача']['задача'] == '0000F1'

    removed = s.отменить_переход(источник_id=source['id'])
    assert removed == [plan] and s.д['переходы'] == []
    assert view_spool(s, source)['переход'] is None


def test_invalid_or_missing_target_hides_and_cleans_the_plan(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    target['состояние'] = 'закончилась'                 # старый файл мог сохранить такой план
    assert view_spool(s, source)['переход'] is None
    s.закончить(target['id'])
    assert s.д['переходы'] == []

    missing = add_target(s)
    s.запланировать_переход(source['id'], missing['id'])
    s.д['катушки'].remove(missing)                    # удаления катушки из старого файла
    assert view_spool(s, source)['переход'] is None
    printer.jobs.clear()
    s.синхронизировать(ADDRESS, printer.get)
    assert s.д['переходы'] == []


def test_valid_plan_stays_visible_after_manual_correction_clears_the_shortage(tmp_path):
    s, source, target, _ = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    s.поправить(source['id'], 200)
    shown = view_spool(s, source)
    assert shown['нехватка_г'] == 0.0 and shown['переход']['цель'] == target['id']
    assert '(tr||k.нехватка_г>0)&&!k.перерасход_г' in PAGE


def test_stale_plan_is_removed_when_its_job_is_already_behind_the_pointer(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    s.запланировать_переход(source['id'], target['id'])
    s.принтер()['последняя_задача'] = '0000F1'
    printer.jobs.clear()

    s.синхронизировать(ADDRESS, printer.get)
    assert s.д['переходы'] == [] and s.д['списания'] == []
    assert source['состояние'] == 'открыта' and target['состояние'] == 'открыта'


def test_transition_validation_requires_an_active_print_and_valid_target(tmp_path):
    s, source, _ = make_overflow(tmp_path)
    target = add_target(s)
    with pytest.raises(stock.ОтказСклада, match='печать не идёт'):
        s.запланировать_переход(source['id'], target['id'])

    s, source, target, _ = make_active(tmp_path / 'active')
    with pytest.raises(stock.ОтказСклада, match='другую катушку'):
        s.запланировать_переход(source['id'], source['id'])
    s.закончить(target['id'])
    with pytest.raises(stock.ОтказСклада, match='открытая катушка или катушка из запаса'):
        s.запланировать_переход(source['id'], target['id'])


def test_old_stock_file_is_normalized_with_an_empty_transition_list(tmp_path):
    s, _, _, _ = make_active(tmp_path)
    del s.д['переходы']
    s.сохранить()
    assert stock.Склад(str(tmp_path)).д['переходы'] == []


def test_page_has_the_overflow_actions_and_ordered_target_form():
    assert 'Ушла в минус на ${gram(k.перерасход_г)}' in PAGE
    assert "B('overflow','Допечатать другой катушкой',1)" in PAGE
    assert "B('enough','Обнулить остаток')" in PAGE
    assert "run('катушка_добить_другой'" in PAGE
    assert "run('катушка_остаток',{катушка:id,остаток_г:0}" in PAGE
    assert 'Перенести, г' in PAGE and 'Пустая бобина, г' in PAGE
    assert 'Перенести и закрыть' in PAGE and 'из запаса — откроется' in PAGE
    assert "(samePlastic(k.пластик,source.пластик)?0:2)+(k.состояние==='запас'?1:0)" in PAGE


def test_page_has_the_planned_transition_form_and_cancellation():
    assert 'На текущую печать не хватит ~${gram(k.нехватка_г)}' in PAGE
    assert "B('transition','Выбрать катушку для перехода',1)" in PAGE
    assert 'После печати остаток перенесётся на: ${esc(transitionName)}' in PAGE
    assert "B('transition','Изменить')" in PAGE and "B('cancelTransition','Отменить переход')" in PAGE
    assert "run('катушка_запланировать_переход'" in PAGE
    assert "run('катушка_отменить_переход',{источник:id}" in PAGE
    assert 'Запланировать переход' in PAGE and 'из запаса — откроется сама' in PAGE


@pytest.mark.parametrize('transition', [False, True])
def test_manual_active_assignment_survives_reload_and_completion(tmp_path, transition):
    s, source, target, printer = make_active(tmp_path)
    printer.jobs[0]['metadata']['filament_colors'] = ['#f6a1cf']
    p, = s.синхронизировать(ADDRESS, printer.get)['печатается']
    assert p['катушка'] is None and p['цвет'] == '#F6A1CF'
    message = dict(действие='склад_привязать_печать', принтер=p['принтер'], задача=p['задача'],
                   слот=0, катушка=source['id'])
    view = stock.склад_обработать(message, str(tmp_path))['склад']
    assert view['печатается'][0]['катушка'] == source['id']
    assert next(k for k in view['катушки'] if k['id'] == source['id'])['нехватка_г'] == 15
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    if transition:
        s.запланировать_переход(source['id'], target['id'])
    assert s.синхронизировать(ADDRESS, printer.get)['печатается'][0]['катушка'] == source['id']
    finish_active(printer)
    result = s.синхронизировать(ADDRESS, printer.get)
    assert original_writeoff(s)['катушка'] == source['id']
    assert not result['без_катушки'] and not s.принтер()['выбор_печати']
    if transition:
        assert result['переходы'][0]['перенесено_г'] == 15
    assert not s.синхронизировать(ADDRESS, printer.get)['списано']


@pytest.mark.parametrize('closed', [False, True])
def test_active_assignment_validation_and_cleanup(tmp_path, closed):
    s, source, target, printer = make_active(tmp_path, reserve=True)
    p, = s.печатается()
    for args in [('missing', p['задача'], 0, source['id']), (p['принтер'], 'missing', 0, source['id']),
                 (p['принтер'], p['задача'], 1, source['id']), (p['принтер'], p['задача'], 0, target['id'])]:
        with pytest.raises(stock.ОтказСклада):
            s.назначить_активной_печати(*args)
    s.назначить_активной_печати(p['принтер'], p['задача'], 0, source['id'])
    if closed:
        s.закончить(source['id'])
        assert s.печатается()[0]['катушка'] is None
    else:
        printer.jobs.clear()
        s.синхронизировать(ADDRESS, printer.get)
    assert not s.принтер()['выбор_печати']


@pytest.mark.parametrize('weight', [12.5, 0])
def test_manual_active_print_without_metadata(tmp_path, weight):
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    spool = s.создать(B_PETG, номинал_г=100, дата='2000-01-01')
    printer = Printer(jobs=[job('0000F1', [], [weight], status='in_progress')])
    p, = s.синхронизировать(ADDRESS, printer.get)['печатается']
    assert p['пластик'] is None and p['катушка'] is None and p['ожидаемо_г'] == weight
    assert p['причина'] == stock.СКЛАД_ПРИЧИНЫ['нет_данных']
    s.назначить_активной_печати(p['принтер'], p['задача'], p['слот'], spool['id'])
    p, = s.синхронизировать(ADDRESS, printer.get)['печатается']
    assert p['катушка'] == spool['id'] and p['пластик'] == B_PETG
    finish_active(printer)
    result = s.синхронизировать(ADDRESS, printer.get)
    assert not result['без_катушки'] and not result['печатается'] and not s.принтер()['выбор_печати']
    assert s.остаток(spool)['остаток_г'] == 100 - weight
    if weight:
        entry, = result['списано']
        assert entry['катушка'] == spool['id'] and entry['г'] == weight
        assert all(isinstance(entry[key], str) for key in ('задача', 'катушка', 'принтер', 'файл', 'статус'))
    else:
        assert not s.д['списания']


def test_change_active_spool_cancels_previous_transition(tmp_path):
    s, source, target, printer = make_active(tmp_path)
    p, = s.печатается()
    key = (p['принтер'], p['задача'], p['слот'])
    s.назначить_активной_печати(*key, source['id'])
    s.запланировать_переход(source['id'], target['id'])
    assert s.д['переходы']
    s.назначить_активной_печати(*key, target['id'])
    assert not s.д['переходы'] and s.печатается()[0]['катушка'] == target['id']
    assert view_spool(s, source)['ожидаемо_г'] == 0 and view_spool(s, target)['ожидаемо_г'] == 115
    s = stock.Склад(str(tmp_path), сейчас=lambda: NOW)
    result = s.синхронизировать(ADDRESS, printer.get)
    assert result['печатается'][0]['катушка'] == target['id'] and not result['уведомления']
    finish_active(printer)
    result = s.синхронизировать(ADDRESS, printer.get)
    assert not result['переходы'] and not s.принтер()['выбор_печати']
    assert original_writeoff(s)['катушка'] == target['id']
    assert s.остаток(s.найти(source['id']))['остаток_г'] == 100
    assert s.остаток(s.найти(target['id']))['остаток_г'] == 885
