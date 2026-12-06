"""Stock for any printer: the Orca job journal, printer adapters, merging and several printers."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import склад as stock  # noqa: E402
from test_stock import B_PETG, B_PLA, PREFIX, Printer, at, job  # noqa: E402

ADDRESS = 'http://printer.test'
PROFILE = 'Example Printer 0.4 nozzle'


def plate(grams, presets, printer=PROFILE):
    return {'по_слотам': list(grams), 'всего': round(sum(grams), 2), 'пресеты': list(presets), 'принтер': printer}


def new_stock(tmp_path, printer_type='moonraker', spools=(B_PETG, B_PLA)):
    s = stock.Склад(str(tmp_path), сейчас=lambda: at(10 ** 6))
    for plastic in spools:
        s.создать(plastic, дата='2000-01-01')
    if printer_type == 'moonraker':
        s.задать_принтер(имя='Main', тип='moonraker', адрес=ADDRESS)
    elif printer_type == 'нет':
        s.задать_принтер(имя='Offline', тип='нет')
    return s


def spool_of(s, plastic):
    return next(к for к in s.д['катушки'] if к['пластик'] == plastic)


def grams_by_spool(s):
    totals = {}
    for w in s.д['списания']:
        totals[w['катушка']] = round(totals.get(w['катушка'], 0) + w['г'], 2)
    return totals


# ── журнал заданий Orca ──────────────────────────────────────────────────────

def test_export_records_a_waiting_job_with_spools_per_slot(tmp_path):
    s = new_stock(tmp_path)
    job_ = s.записать_задание(plate([12.5, 0.0, 3.0], [PREFIX + B_PETG + ' @0.6 nozzle', 'Generic PLA @System',
                                                         PREFIX + B_PLA]), r'C:\out\Cube.gcode', дата=at(0))
    assert job_['id'] == 'o-0001' and job_['статус'] == 'ожидает' and job_['файл'] == 'Cube.gcode'
    assert job_['принтер'] == 'p-1' and job_['профиль_принтера'] == PROFILE
    assert job_['слоты'] == [
        {'слот': 0, 'пресет': PREFIX + B_PETG + ' @0.6 nozzle', 'пластик': B_PETG, 'цвет': None,
         'катушка': spool_of(s, B_PETG)['id'], 'варианты': [], 'цвет_далеко': False, 'г': 12.5},
        {'слот': 2, 'пресет': PREFIX + B_PLA, 'пластик': B_PLA, 'цвет': None, 'катушка': spool_of(s, B_PLA)['id'],
         'варианты': [], 'цвет_далеко': False, 'г': 3.0}]
    [waiting] = s.вид()['ожидают']
    assert waiting == {'id': 'o-0001', 'файл': 'Cube.gcode', 'дата': at(0), 'принтер': 'p-1', 'источник': 'экспорт',
                       'отправлено': None,
                       'слоты': [{'слот': 0, 'пластик': B_PETG, 'цвет': None, 'катушка': 'k-0001', 'варианты': [],
                                  'г': 12.5},
                                 {'слот': 2, 'пластик': B_PLA, 'цвет': None, 'катушка': 'k-0002', 'варианты': [],
                                  'г': 3.0}]}
    assert s.записать_задание(plate([], []), 'empty.gcode') is None


def test_export_then_send_of_the_same_plate_is_one_job(tmp_path):
    s = new_stock(tmp_path)
    first = s.записать_задание(plate([20.0], [PREFIX + B_PETG]), r'C:\out\Cube.gcode', дата=at(0))
    # Orca exports again to its temp folder to send the plate: other name, same plate.
    again = s.записать_задание(plate([20.0], [PREFIX + B_PETG]), r'C:\Temp\orca\.15432.0.gcode', дата=at(120))
    assert again is first and len(s.д['задания']) == 1
    assert first['файл'] == 'Cube.gcode' and first['файлы'] == ['Cube.gcode', '.15432.0.gcode']
    sent = s.отметить_отправку('dev-1', момент=at(130))
    assert sent is first and first['источник'] == 'отправка' and first['отправлено'] == at(130)
    # Re-sliced with the same file name: still one job, with the new grams.
    resliced = s.записать_задание(plate([25.0], [PREFIX + B_PETG]), r'C:\out\Cube.gcode', дата=at(600))
    assert resliced is first and first['слоты'][0]['г'] == 25.0 and len(s.д['задания']) == 1


def test_different_plates_or_later_exports_are_separate_jobs(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([20.0], [PREFIX + B_PETG]), 'Cube.gcode', дата=at(0))
    s.записать_задание(plate([7.0], [PREFIX + B_PLA]), 'Bracket.gcode', дата=at(60))
    s.записать_задание(plate([20.0], [PREFIX + B_PETG]), 'Cube.gcode', дата=at(4000))     # an hour later
    assert [з['id'] for з in s.д['задания']] == ['o-0001', 'o-0002', 'o-0003']
    s.подтвердить('o-0003')
    s.записать_задание(plate([20.0], [PREFIX + B_PETG]), 'Cube.gcode', дата=at(4100))     # printed: a new copy
    assert len(s.д['задания']) == 4
    assert s.отметить_отправку(момент=at(10 ** 5)) is None                                # nothing fresh to mark


# ── сопоставление с задачами принтера ────────────────────────────────────────

def test_printer_job_closes_the_orca_job_with_printer_grams(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0, 10.0], [PREFIX + B_PETG, PREFIX + B_PLA]), 'cube.gcode', дата=at(2000))
    printer = Printer(jobs=[job('000001', [PREFIX + B_PETG, PREFIX + B_PLA], [29.5, 10.2], filename='Cube.gcode')])
    result = s.синхронизировать(получить=printer.get)
    assert result['в_сети'] and result['списано_г'] == 39.7
    orca = s.задание('o-0001')
    assert orca['статус'] == 'списано' and orca['задача'] == '000001' and orca['доля'] == 1.0
    assert [(w['задача'], w['слот'], w['г'], w['задание'], w['принтер']) for w in s.д['списания']] == [
        ('000001', 0, 29.5, 'o-0001', 'p-1'), ('000001', 1, 10.2, 'o-0001', 'p-1')]
    assert s.вид()['ожидают'] == []
    s.синхронизировать(получить=printer.get)
    s.принтер()['последняя_задача'] = None
    s.синхронизировать(получить=printer.get)
    assert len(s.д['списания']) == 2 and grams_by_spool(s) == {'k-0001': 29.5, 'k-0002': 10.2}


def test_cancelled_job_without_slot_weights_uses_the_plate_grams_times_the_fraction(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0, 10.0], [PREFIX + B_PETG, PREFIX + B_PLA]), 'cube.gcode', дата=at(2000))
    # The printer knows only the total and has no footer to read: the Orca job knows the slots.
    printer = Printer(jobs=[job('000001', [PREFIX + B_PETG, PREFIX + B_PLA], [40.0], status='cancelled',
                                total=1000, used=250, filename='cube.gcode')])
    s.синхронизировать(получить=printer.get)
    assert grams_by_spool(s) == {'k-0001': 7.5, 'k-0002': 2.5}
    assert s.задание('o-0001')['доля'] == 0.25 and s.д['задачи_без_катушки'] == []


def test_cancelled_job_with_slot_weights_uses_the_printer_grams(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), 'cube.gcode', дата=at(2000))
    printer = Printer(jobs=[job('000001', PREFIX + B_PETG, [31.0], status='cancelled', total=1000, used=500,
                                filename='cube.gcode')])
    s.синхронизировать(получить=printer.get)
    assert grams_by_spool(s) == {'k-0001': 15.5}


def test_confirmed_orca_job_is_replaced_by_the_printer_report_not_doubled(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), 'cube.gcode', дата=at(2000))
    s.подтвердить('o-0001', дата=at(2500))
    assert grams_by_spool(s) == {'k-0001': 30.0}
    printer = Printer(jobs=[job('000001', PREFIX + B_PETG, [28.0], filename='cube.gcode')])
    s.синхронизировать(получить=printer.get)
    assert grams_by_spool(s) == {'k-0001': 28.0}
    assert [w['задача'] for w in s.д['списания']] == ['000001']
    with pytest.raises(stock.ОтказСклада):
        s.отменить('o-0001')                    # tied to a printer job now


def test_sent_job_matches_by_time_and_weight_when_the_name_differs(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), r'C:\Temp\.1234.0.gcode', дата=at(2900))
    s.отметить_отправку(момент=at(2950))
    other = job('000001', PREFIX + B_PETG, [30.2], filename='Cube_PETG_1h.gcode')       # starts at at(3000)
    s.синхронизировать(получить=Printer(jobs=[other]).get)
    assert s.задание('o-0001')['задача'] == '000001'


def test_printer_job_matches_any_name_the_plate_was_exported_under(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), r'C:\out\Cube.gcode', дата=at(2000))
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), r'C:\Temp\.77.0.gcode', дата=at(2100))
    s.синхронизировать(получить=Printer(jobs=[job('000001', PREFIX + B_PETG, [12.0], filename='.77.0.gcode')]).get)
    assert s.задание('o-0001')['задача'] == '000001'


def test_unrelated_jobs_do_not_steal_an_orca_job(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), 'cube.gcode', дата=at(2000))
    printer = Printer(jobs=[job('000001', PREFIX + B_PETG, [30.0], filename='other.gcode'),
                            job('000002', PREFIX + B_PETG, [30.0], filename='cube.gcode', seconds=-10 ** 5),
                            job('000003', 'Generic PLA @System', [5.0], filename='plain.gcode')])
    s.синхронизировать(получить=printer.get)
    assert s.задание('o-0001')['статус'] == 'ожидает'          # other name; and a print older than the slicing
    assert {w['задача'] for w in s.д['списания']} == {'000001', '000002'}
    [plain] = s.д['задачи_без_катушки']
    assert plain['задача'] == '000003' and plain['код'] == 'не_filament_lab' and plain['принтер'] == 'p-1'


def test_job_in_progress_shows_the_orca_spools(tmp_path):
    s = new_stock(tmp_path)
    s.записать_задание(plate([30.0, 10.0], [PREFIX + B_PETG, PREFIX + B_PLA]), 'cube.gcode', дата=at(2000))
    printer = Printer(jobs=[job('000001', [PREFIX + B_PETG, PREFIX + B_PLA], [40.0], status='in_progress',
                                filename='cube.gcode')])
    s.синхронизировать(получить=printer.get)
    assert [(п['катушка'], п['ожидаемо_г']) for п in s.вид()['печатается']] == [('k-0001', 30.0), ('k-0002', 10.0)]
    assert s.задание('o-0001')['статус'] == 'ожидает'


# ── принтер без подключения ──────────────────────────────────────────────────

def test_no_adapter_printer_is_written_off_when_orca_reports_the_print_finished(tmp_path):
    s = new_stock(tmp_path, printer_type='нет')
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), 'cube.gcode', дата=at(0))
    assert s.печать_завершена(момент=at(100)) is None          # exported but never sent: nothing to close
    s.отметить_отправку('dev', момент=at(60))
    assert s.печать_завершена(False, момент=at(3000)) is None  # failed or cancelled: the user decides
    assert s.задание('o-0001')['статус'] == 'ожидает'
    done = s.печать_завершена(True, 'dev', момент=at(3600))
    assert done['id'] == 'o-0001' and done['статус'] == 'списано'
    [w] = s.д['списания']
    assert (w['задача'], w['г'], w['дата'], w['статус'], w['принтер']) == ('o-0001', 30.0, at(3600), 'completed', 'p-1')
    assert s.синхронизировать(принтер='p-1')['в_сети'] is False  # nothing to ask such a printer
    with pytest.raises(stock.ОтказСклада):
        s.синхронизировать()                                     # no connected printer at all


def test_waiting_job_is_confirmed_by_hand_with_a_fraction_or_cancelled(tmp_path):
    s = new_stock(tmp_path, printer_type='нет')
    s.записать_задание(plate([30.0, 10.0], [PREFIX + B_PETG, 'Generic PLA @System']), 'a.gcode', дата=at(0))
    s.записать_задание(plate([8.0], [PREFIX + B_PLA]), 'b.gcode', дата=at(5000))
    reply = stock.склад_обработать({'действие': 'задание_подтвердить', 'задание': 'o-0001', 'доля': 0.4}, str(tmp_path))
    assert reply['задание'] == 'o-0001'
    s = stock.Склад(str(tmp_path))
    assert grams_by_spool(s) == {'k-0001': 12.0}
    [foreign] = s.д['задачи_без_катушки']
    assert (foreign['задача'], foreign['г'], foreign['код'], foreign['статус']) == ('o-0001', 4.0, 'не_filament_lab',
                                                                                  'cancelled')
    assert [з['id'] for з in reply['склад']['ожидают']] == ['o-0002']
    with pytest.raises(stock.ОтказСклада):
        s.подтвердить('o-0001')
    with pytest.raises(stock.ОтказСклада):
        s.подтвердить('o-0002', 1.5)

    # Written off by mistake: cancelling takes the grams back.
    reply = stock.склад_обработать({'действие': 'задание_отменить', 'задание': 'o-0001'}, str(tmp_path))
    s = stock.Склад(str(tmp_path))
    assert s.д['списания'] == [] and s.д['задачи_без_катушки'] == []
    assert s.задание('o-0001')['статус'] == 'отменено'
    stock.склад_обработать({'действие': 'задание_отменить', 'задание': 'o-0002'}, str(tmp_path))
    assert stock.склад_обработать({'действие': 'склад'}, str(tmp_path))['склад']['ожидают'] == []
    with pytest.raises(stock.ОтказСклада):
        stock.склад_обработать({'действие': 'задание_подтвердить', 'задание': 'o-0009'}, str(tmp_path))


# ── несколько принтеров ──────────────────────────────────────────────────────

def test_printers_are_added_edited_and_validated(tmp_path):
    s = new_stock(tmp_path, printer_type=None)
    reply = stock.склад_обработать({'действие': 'склад_принтер', 'имя': 'Bench', 'тип': 'нет'}, str(tmp_path))
    assert reply['принтер'] == 'p-1'
    reply = stock.склад_обработать({'действие': 'склад_принтер', 'имя': 'Klipper', 'тип': 'moonraker',
                                    'адрес': 'klipper.test:7125', 'профиль': PROFILE}, str(tmp_path))
    assert reply['принтер'] == 'p-2'
    assert reply['склад']['принтеры'] == [
        {'id': 'p-1', 'имя': 'Bench', 'тип': 'нет', 'адрес': None, 'профиль': None, 'синхронизация': None,
         'последняя_задача': None, 'активный': False},
        {'id': 'p-2', 'имя': 'Klipper', 'тип': 'moonraker', 'адрес': 'http://klipper.test:7125', 'профиль': PROFILE,
         'синхронизация': None, 'последняя_задача': None, 'активный': True}]
    assert reply['склад']['принтер'] == 'http://klipper.test:7125'
    stock.склад_обработать({'действие': 'склад_принтер', 'принтер': 'p-1', 'имя': 'Bench 2'}, str(tmp_path))
    assert stock.Склад(str(tmp_path)).принтер('p-1')['имя'] == 'Bench 2'
    for bad in ({'тип': 'octoprint', 'адрес': 'x.test'}, {'тип': 'moonraker'}, {'принтер': 'p-9', 'имя': 'x'},
                {'имя': 'Copy', 'тип': 'moonraker', 'адрес': 'http://klipper.test:7125'}):
        with pytest.raises(stock.ОтказСклада):
            stock.склад_обработать(dict(bad, действие='склад_принтер'), str(tmp_path))
    # The old page sends only an address: it updates the one connected printer.
    stock.склад_обработать({'действие': 'склад_принтер', 'адрес': 'klipper2.test'}, str(tmp_path))
    assert [п['адрес'] for п in stock.Склад(str(tmp_path)).д['принтеры']] == [None, 'http://klipper2.test']


def test_two_printers_with_the_same_job_numbers_keep_separate_write_offs(tmp_path):
    s = new_stock(tmp_path, printer_type=None)
    a = s.задать_принтер(имя='A', тип='moonraker', адрес='http://a.test', профиль='Printer A')
    b = s.задать_принтер(имя='B', тип='moonraker', адрес='http://b.test', профиль='Printer B')
    s.записать_задание(plate([30.0], [PREFIX + B_PETG], printer='Printer B'), 'same.gcode', дата=at(2000))
    assert s.задание('o-0001')['принтер'] == b['id']
    jobs = [job('000001', PREFIX + B_PETG, [30.0], filename='same.gcode')]
    s.синхронизировать(получить=Printer(jobs=jobs).get, принтер=a['id'])
    s.синхронизировать(получить=Printer(jobs=jobs).get, принтер=b['id'])
    assert sorted((w['принтер'], w['задача'], w.get('задание')) for w in s.д['списания']) == [
        ('p-1', '000001', None), ('p-2', '000001', 'o-0001')]
    assert grams_by_spool(s) == {'k-0001': 60.0}
    totals = s.синхронизировать_все(Printer(jobs=jobs).get)
    assert set(totals) == {'p-1', 'p-2'} and all(r['новых_задач'] == 0 for r in totals.values())


def test_orca_job_learns_its_printer_profile_from_the_first_match(tmp_path):
    s = new_stock(tmp_path)
    s.задать_принтер(имя='Bench', тип='нет')                   # two printers: the profile decides
    s.записать_задание(plate([30.0], [PREFIX + B_PETG]), 'cube.gcode', дата=at(2000))
    assert s.задание('o-0001')['принтер'] is None
    s.синхронизировать(получить=Printer(jobs=[job('000001', PREFIX + B_PETG, [30.0], filename='cube.gcode')]).get,
                       принтер='p-1')
    assert s.принтер('p-1')['профиль'] == PROFILE and s.задание('o-0001')['принтер'] == 'p-1'
    s.записать_задание(plate([5.0], [PREFIX + B_PLA]), 'next.gcode', дата=at(9000))
    assert s.задание('o-0002')['принтер'] == 'p-1'


# ── перенос файла первой версии ──────────────────────────────────────────────

def test_version_one_file_moves_its_printer_into_the_list(tmp_path):
    old = {'версия': 1, 'катушки': [], 'принтер': 'http://old.test:7125', 'последняя_задача': '0000B8',
           'синхронизация': {'дата': '2026-12-01T10:00:00', 'в_сети': True},
           'печатается': [{'задача': '0000B9', 'файл': 'x.gcode', 'слот': 0, 'пластик': None, 'катушка': None,
                           'ожидаемо_г': 5.0}],
           'списания': [{'задача': '0000B7', 'слот': 0, 'катушка': 'k-0001', 'г': 10.0, 'дата': '2026-12-01T09:00:00',
                         'файл': 'a.gcode', 'статус': 'completed', 'миниатюра': None}],
           'задачи_без_катушки': [{'задача': '0000B6', 'слот': 0, 'пресет': 'X', 'пластик': None, 'г': 1.0,
                                   'дата': '2026-12-01T08:00:00', 'файл': 'b.gcode', 'статус': 'completed',
                                   'миниатюра': None, 'код': 'не_filament_lab', 'причина': '…'}],
           'пропущенные': ['0000B5#0'], 'тары': {}}
    (tmp_path / 'Склад.json').write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    s = stock.Склад(str(tmp_path))
    assert s.д['версия'] == 2
    assert not {'принтер', 'последняя_задача', 'синхронизация', 'печатается'} & set(s.д)
    [printer] = s.д['принтеры']
    assert printer == {'id': 'p-1', 'имя': 'old.test', 'тип': 'moonraker', 'адрес': 'http://old.test:7125',
                       'профиль': None, 'последняя_задача': '0000B8',
                       'синхронизация': {'дата': '2026-12-01T10:00:00', 'в_сети': True},
                       'печатается': [dict(old['печатается'][0], принтер='p-1')]}
    assert s.д['списания'][0]['принтер'] == 'p-1' and s.д['задачи_без_катушки'][0]['принтер'] == 'p-1'
    assert s.д['пропущенные'] == ['p-1/0000B5#0']
    view = s.вид()
    assert view['принтер'] == 'http://old.test:7125' and view['последняя_задача'] == '0000B8'
    assert view['печатается'][0]['принтер'] == 'p-1' and view['ожидают'] == []
    # The migrated keys still stop the same jobs from coming back.
    jobs = [job(i, PREFIX + B_PETG, [10.0]) for i in ('0000B5', '0000B6', '0000B7')]
    s.принтер()['последняя_задача'] = None
    s.синхронизировать(получить=Printer(jobs=jobs).get)
    assert len(s.д['списания']) == 1 and len(s.д['задачи_без_катушки']) == 1
    s.сохранить()
    assert 'принтер' not in json.loads((tmp_path / 'Склад.json').read_text(encoding='utf-8'))


def test_adapters_share_one_interface(tmp_path):
    printer = {'id': 'p-1', 'тип': 'moonraker', 'адрес': ADDRESS}
    jobs = stock.СкладИсточникMoonraker(printer, Printer(jobs=[job('000001', PREFIX + B_PETG, [10.0],
                                                                   status='cancelled', used=500)]).get).список_задач(None)
    assert {к: jobs[0][к] for к in ('ключ', 'файл', 'статус', 'доля', 'граммы_по_слотам', 'пресеты')} == {
        'ключ': '000001', 'файл': 'model-000001.gcode', 'статус': 'cancelled', 'доля': 0.5,
        'граммы_по_слотам': [5.0], 'пресеты': [PREFIX + B_PETG]}
    assert jobs[0]['начало'] < jobs[0]['конец']
    assert stock.СкладИсточникНет({'id': 'p-2', 'тип': 'нет'}).список_задач(None) == []
    assert set(stock.СКЛАД_ИСТОЧНИКИ) == {'moonraker', 'нет'}
