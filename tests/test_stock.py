"""Spool stock: data layer and printer sync, tested against a real captured history."""
import copy
import http.server
import json
import socket
import sys
import threading
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
import склад as stock  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / 'data' / 'moonraker_history.json').read_text(encoding='utf-8'))
JOBS = FIXTURE['result']['jobs']
PREFIX = '_local/kalibrovka/'
B_PETG, B_PLA = 'Brand B Rapid PETG', 'Brand B Matte PLA'
LAST_END = max(j['end_time'] for j in JOBS if j['end_time'])


def at(seconds_after_last_job):
    return stock._склад_время(LAST_END + seconds_after_last_job)


class Printer:
    """Stands in for Moonraker. It only answers GET: `get` has no way to send anything else."""

    def __init__(self, jobs=None, files=None, offline=False):
        self.jobs = copy.deepcopy(JOBS if jobs is None else jobs)
        self.files = files or {}
        self.offline = offline
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append((url, headers))
        if self.offline:
            raise urllib.error.URLError('printer is off')
        parts = urllib.parse.urlsplit(url)
        if parts.path == '/server/history/list':
            query = urllib.parse.parse_qs(parts.query)
            limit, start = int(query['limit'][0]), int(query['start'][0])
            ordered = sorted(self.jobs, key=lambda j: int(j['job_id'], 16), reverse=True)
            page = {'result': {'count': len(ordered), 'jobs': ordered[start:start + limit]}}
            return 200, json.dumps(page).encode('utf-8')
        if parts.path.startswith('/server/files/gcodes/'):
            name = urllib.parse.unquote(parts.path[len('/server/files/gcodes/'):])
            if name not in self.files:
                raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
            return 206, self.files[name]
        raise AssertionError('unexpected request ' + url)


def job(job_id, names, weights, status='completed', total=1000.0, used=None, seconds=3600, filename=None):
    """A synthetic history record shaped like the captured ones."""
    return {'job_id': job_id, 'filename': filename or 'model-{}.gcode'.format(job_id), 'status': status,
            'start_time': LAST_END + seconds - 600, 'end_time': None if status == 'in_progress' else LAST_END + seconds,
            'filament_used': total if used is None else used, 'exists': True,
            'metadata': {'filament_name': names if isinstance(names, str) else json.dumps(names),
                         'filament_total': total, 'filament_weights': weights, 'thumbnails': []}}


def fixture_grams(plastic, since=None):
    """What the formula says about the captured history for one plastic, computed independently."""
    total = 0.0
    for j in JOBS:
        if j['status'] == 'in_progress' or (since and (j['end_time'] or j['start_time']) < since):
            continue
        meta = j['metadata']
        names = json.loads(meta['filament_name']) if meta['filament_name'].startswith('[') else [meta['filament_name']]
        ratio = 1.0 if j['status'] == 'completed' else min(1.0, j['filament_used'] / meta['filament_total'])
        if len(names) == len(meta['filament_weights']):
            # With or without the Filament Lab prefix: the preset name is the plastic's name.
            total += sum(w * ratio for n, w in zip(names, meta['filament_weights'])
                         if n in (PREFIX + plastic, plastic))
    return total


def new_stock(tmp_path, now=None):
    return stock.Склад(str(tmp_path), сейчас=lambda: now or at(10 ** 6))


def pointer(s):
    """The last job the default printer has seen, or None before the first sync."""
    printer = s.принтер()
    return printer and printer['последняя_задача']


def open_spool(s, plastic, **kw):
    return s.создать(plastic, дата=kw.pop('дата', '2000-01-01'), **kw)


def spool_writeoffs(s, spool):
    return [w for w in s.д['списания'] if w['катушка'] == spool['id']]


# ── формула и сопоставление ───────────────────────────────────────────────────

def test_sync_writes_off_by_formula_and_is_idempotent(tmp_path):
    printer = Printer()
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG)
    first = s.синхронизировать('http://printer', printer.get)
    assert first['в_сети'] is True
    expected = fixture_grams(B_PETG)
    assert expected > 500
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - expected, abs=0.5)
    count = len(s.д['списания'])

    again = s.синхронизировать('http://printer', printer.get)
    assert again['списано'] == [] and len(s.д['списания']) == count

    # Even a lost "last job" pointer cannot double the write-offs: the job id is the key.
    s.принтер()['последняя_задача'] = None
    s.синхронизировать('http://printer', printer.get)
    assert len(s.д['списания']) == count
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - expected, abs=0.5)
    reloaded = stock.Склад(str(tmp_path))
    assert len(reloaded.д['списания']) == count


def test_first_sync_pages_through_the_whole_history(tmp_path):
    printer = Printer()
    new_stock(tmp_path).синхронизировать('http://printer', printer.get)
    starts = [urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)['start'][0]
              for u, _ in printer.calls if '/history/list' in u]
    assert starts == ['0', '100']


def test_later_sync_asks_only_for_the_newest_page(tmp_path):
    printer = Printer()
    s = new_stock(tmp_path)
    s.синхронизировать('http://printer', printer.get)
    printer.calls.clear()
    printer.jobs.append(job('0000BA', _local(B_PETG), [10.0]))
    result = s.синхронизировать('http://printer', printer.get)
    assert len([c for c in printer.calls if '/history/list' in c[0]]) == 1
    assert result['новых_задач'] == 2     # the unfinished job from before and the new one


def _local(name):
    return PREFIX + name


def test_cancelled_job_is_written_off_by_actual_length(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG)
    s.синхронизировать('http://printer', Printer().get)
    # 0000AA: 50.59 g estimated, 13317 of 16563 mm actually extruded.
    written = next(w for w in spool_writeoffs(s, spool) if w['задача'] == '0000AA')
    assert written['г'] == pytest.approx(50.59 * 13317.38 / 16562.81, abs=0.01)
    assert written['статус'] == 'cancelled'


def test_klippy_shutdown_counts_like_a_cancelled_job(tmp_path):
    s = new_stock(tmp_path)
    printer = Printer(jobs=[job('000001', _local(B_PETG), [100.0], status='klippy_shutdown', total=1000, used=250)])
    spool = open_spool(s, B_PETG)
    s.синхронизировать('http://printer', printer.get)
    assert spool_writeoffs(s, spool)[0]['г'] == 25.0
    # A job that extruded more than the estimate never writes off more than the estimate.
    printer.jobs.append(job('000002', _local(B_PETG), [100.0], status='cancelled', total=1000, used=1500))
    s.синхронизировать('http://printer', printer.get)
    assert [w['г'] for w in spool_writeoffs(s, spool)] == [25.0, 100.0]


def test_cancelled_job_that_extruded_nothing_leaves_no_record(tmp_path):
    s = new_stock(tmp_path)
    printer = Printer(jobs=[job('000001', _local(B_PETG), [100.0], status='cancelled', total=1000, used=0)])
    open_spool(s, B_PETG)
    s.синхронизировать('http://printer', printer.get)
    assert s.д['списания'] == [] and s.д['задачи_без_катушки'] == []
    assert pointer(s) == '000001'


def test_plain_preset_with_the_spool_name_finds_the_spool(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, 'Brand C CR-PETG')
    s.синхронизировать('http://printer', Printer().get)
    [plain] = [w for w in s.д['списания'] if w['задача'] == '00008F']
    assert plain['катушка'] == spool['id'] and plain['г'] == pytest.approx(8.53)
    # The same plastic through a Filament Lab preset finds it too.
    assert any(w['задача'] == '0000B3' for w in s.д['списания'])
    # A preset that names no spool on the shelf is someone else's plastic.
    # Other presets: someone else's plastic, or a spool that is not open yet.
    assert {з['код'] for з in s.д['задачи_без_катушки']} == {'не_filament_lab', 'нет_открытой'}
    assert all(stock._склад_ключ_пластика(stock._склад_имя_пресета(з['пресет'])) != 'brand c cr-petg'
               for з in s.д['задачи_без_катушки'])


def test_no_open_spool_means_no_spool_job(tmp_path):
    s = new_stock(tmp_path)
    s.создать(B_PETG, запас=True)                 # in the box, not opened
    s.синхронизировать('http://printer', Printer().get)
    reasons = {з['код'] for з in s.д['задачи_без_катушки'] if з['пластик'] == B_PETG}
    assert reasons == {'нет_открытой'} and s.д['списания'] == []


def test_two_open_spools_of_one_preset_leave_jobs_unmatched_until_assigned(tmp_path):
    s = new_stock(tmp_path)
    first = open_spool(s, B_PETG)
    second = open_spool(s, B_PETG)
    s.синхронизировать('http://printer', Printer().get)
    assert s.д['списания'] == []
    unmatched = {з['задача']: з for з in s.д['задачи_без_катушки']}
    assert unmatched['0000A9']['код'] == 'несколько_открытых'

    result = s.назначить('0000A9', second['id'])
    assert result['учтено'] is True and result['списание']['вручную'] is True
    assert s.остаток(second)['остаток_г'] == pytest.approx(1000 - 11.93, abs=0.06)
    assert s.остаток(first)['остаток_г'] == 1000
    assert '0000A9' not in {з['задача'] for з in s.д['задачи_без_катушки']}
    with pytest.raises(stock.ОтказСклада):
        s.назначить('0000A9', second['id'])
    # A later sync must not bring the assigned job back.
    s.синхронизировать('http://printer', Printer().get)
    assert not any(з['задача'] == '0000A9' for з in s.д['задачи_без_катушки'])


def test_assigning_an_old_job_to_a_spool_can_correct_grams(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, 'Spool with another name')
    s.синхронизировать('http://printer', Printer().get)
    result = s.назначить('00008F', spool['id'], г='8')
    assert result['списание']['г'] == 8.0


def test_skipped_job_does_not_return(tmp_path):
    s = new_stock(tmp_path)
    s.синхронизировать('http://printer', Printer().get)
    s.пропустить('00008F')
    s.принтер()['последняя_задача'] = None
    s.синхронизировать('http://printer', Printer().get)
    assert not any(з['задача'] == '00008F' for з in s.д['задачи_без_катушки'])


# ── несколько слотов ──────────────────────────────────────────────────────────

def test_multi_slot_job_with_a_weight_per_slot(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG)
    s.синхронизировать('http://printer', Printer().get)
    # 0000AD: slot 0 is a system preset with no weight, slot 1 is the Filament Lab preset.
    written = [w for w in spool_writeoffs(s, spool) if w['задача'] == '0000AD']
    assert [(w['слот'], w['г']) for w in written] == [(1, 112.1)]


def test_multi_slot_job_with_two_presets_writes_off_each_slot(tmp_path):
    s = new_stock(tmp_path)
    petg, pla = open_spool(s, B_PETG), open_spool(s, B_PLA)
    printer = Printer(jobs=[job('000001', [_local(B_PETG), _local(B_PLA)], [20.0, 10.0])])
    s.синхронизировать('http://printer', printer.get)
    assert [w['г'] for w in spool_writeoffs(s, petg)] == [20.0]
    assert [w['г'] for w in spool_writeoffs(s, pla)] == [10.0]


FOOTER = b'; some gcode\n; filament used [mm] = 6000.00, 3000.00\n; filament used [g] = 20.00, 10.00\n; filament cost = 0\n'


def test_several_names_one_weight_reads_the_gcode_footer(tmp_path):
    s = new_stock(tmp_path)
    petg, pla = open_spool(s, B_PETG), open_spool(s, B_PLA)
    names = [_local(B_PETG), _local(B_PLA)]
    printer = Printer(jobs=[job('000001', names, [30.0], filename='dir/my model.gcode')],
                      files={'dir/my model.gcode': b'x' * 100000 + FOOTER})
    s.синхронизировать('http://printer', printer.get)
    file_calls = [c for c in printer.calls if '/server/files/' in c[0]]
    assert len(file_calls) == 1
    assert file_calls[0][0] == 'http://printer/server/files/gcodes/dir/my%20model.gcode'
    assert file_calls[0][1] == {'Range': 'bytes=-65536'}
    assert [w['г'] for w in spool_writeoffs(s, petg)] == [20.0]
    assert [w['г'] for w in spool_writeoffs(s, pla)] == [10.0]


def test_footer_grams_are_scaled_for_a_cancelled_multi_slot_job(tmp_path):
    s = new_stock(tmp_path)
    petg, pla = open_spool(s, B_PETG), open_spool(s, B_PLA)
    names = [_local(B_PETG), _local(B_PLA)]
    printer = Printer(jobs=[job('000001', names, [30.0], status='cancelled', total=1000, used=500)],
                      files={'model-000001.gcode': FOOTER})
    s.синхронизировать('http://printer', printer.get)
    assert [w['г'] for w in spool_writeoffs(s, petg)] == [10.0]
    assert [w['г'] for w in spool_writeoffs(s, pla)] == [5.0]


@pytest.mark.parametrize('files', [{}, {'model-000001.gcode': b'G1 X1\n; no totals here\n'},
                                   {'model-000001.gcode': b'; filament used [g] = 30.00\n'}])
def test_several_names_one_weight_without_a_usable_footer_stays_unmatched(tmp_path, files):
    s = new_stock(tmp_path)
    open_spool(s, B_PETG), open_spool(s, B_PLA)
    names = [_local(B_PETG), _local(B_PLA)]
    printer = Printer(jobs=[job('000001', names, [30.0])], files=files)
    s.синхронизировать('http://printer', printer.get)
    assert s.д['списания'] == []
    [entry] = s.д['задачи_без_катушки']
    assert entry['код'] == 'нет_веса_по_слотам' and entry['г'] == 30.0
    assert 'filament used [g]' in entry['причина']
    assert pointer(s) == '000001'      # not retried forever: the user assigns it


def test_several_slots_of_one_preset_with_one_weight_need_no_footer(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG)
    printer = Printer(jobs=[job('000001', [_local(B_PETG)] * 2, [42.0])])
    s.синхронизировать('http://printer', printer.get)
    assert [w['г'] for w in spool_writeoffs(s, spool)] == [42.0]
    assert not [c for c in printer.calls if '/server/files/' in c[0]]


def test_connection_lost_while_reading_the_footer_loses_nothing(tmp_path):
    s = new_stock(tmp_path)
    open_spool(s, B_PETG), open_spool(s, B_PLA)
    names = [_local(B_PETG), _local(B_PLA)]
    printer = Printer(jobs=[job('000001', names, [30.0])])
    original = printer.get

    def flaky(url, headers=None):
        if '/server/files/' in url:
            raise urllib.error.URLError('connection reset')
        return original(url, headers)

    result = s.синхронизировать('http://printer', flaky)
    assert result['в_сети'] is False and pointer(s) is None
    ok = s.синхронизировать('http://printer', Printer(jobs=printer.jobs, files={'model-000001.gcode': FOOTER}).get)
    assert ok['списано_г'] == 30.0


# ── идущая печать и принтер не в сети ─────────────────────────────────────────

def test_job_in_progress_is_reported_not_written_off(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PLA)
    printer = Printer()
    result = s.синхронизировать('http://printer', printer.get)
    assert result['печатается'] == [{'задача': '0000B9', 'файл': 'model-0000B9.gcode', 'слот': 0,
                                     'пластик': B_PLA, 'катушка': spool['id'], 'ожидаемо_г': 25.39,
                                     'принтер': 'p-1'}]
    assert not any(w['задача'] == '0000B9' for w in s.д['списания'])
    assert pointer(s) == '0000B8'          # we still wait for 0000B9
    assert s.вид()['катушки'][0]['ожидаемо_г'] == 25.39

    # The print finishes; the next sync writes it off and clears the "printing" list.
    done = next(j for j in printer.jobs if j['job_id'] == '0000B9')
    done.update(status='completed', end_time=LAST_END + 4000, filament_used=8443.71)
    after = s.синхронизировать('http://printer', printer.get)
    assert after['печатается'] == [] and after['списано_г'] == 25.39
    assert pointer(s) == '0000B9' and s.печатается() == []


def test_printer_offline_changes_nothing(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG)
    s.синхронизировать('http://printer', Printer().get)
    snapshot = (tmp_path / 'Склад.json').read_bytes()

    offline = s.синхронизировать('http://printer', Printer(offline=True).get)
    assert offline['в_сети'] is False and 'не ответил' in offline['причина']
    assert offline['данные_на'] == s.принтер()['синхронизация']['дата']
    assert (tmp_path / 'Склад.json').read_bytes() == snapshot
    assert s.остаток(spool)['остаток_г'] < 1000


def test_printer_offline_from_the_start_creates_no_file_and_recovers(tmp_path):
    s = new_stock(tmp_path)
    open_spool(s, B_PETG)
    s.сохранить()
    before = pointer(s)
    result = s.синхронизировать('http://printer', Printer(offline=True).get)
    assert result['в_сети'] is False and result['данные_на'] is None and pointer(s) == before
    assert s.синхронизировать('http://printer', Printer().get)['в_сети'] is True


def test_garbage_from_the_printer_is_treated_as_offline(tmp_path):
    s = new_stock(tmp_path)
    result = s.синхронизировать('http://printer', lambda url, headers=None: (200, b'<html>not json</html>'))
    assert result['в_сети'] is False and 'непонятный' in result['причина']
    result = s.синхронизировать('http://printer', lambda url, headers=None: (503, b'busy'))
    assert result['в_сети'] is False


def test_address_is_remembered_and_validated(tmp_path):
    s = new_stock(tmp_path)
    s.синхронизировать('printer.local:7125/', Printer().get)
    assert stock.Склад(str(tmp_path)).принтер()['адрес'] == 'http://printer.local:7125'
    with pytest.raises(stock.ОтказСклада):
        stock.склад_адрес('ftp://printer')
    with pytest.raises(stock.ОтказСклада):
        stock.Склад(str(tmp_path / 'other')).синхронизировать(None, Printer().get)


# ── точки отсчёта ─────────────────────────────────────────────────────────────

def test_weighing_re_anchors_and_later_jobs_subtract_from_it(tmp_path):
    s = new_stock(tmp_path, now=at(100))
    spool = open_spool(s, B_PLA)
    printer = Printer()
    s.синхронизировать('http://printer', printer.get)
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - fixture_grams(B_PLA), abs=0.06)
    before = len([w for w in s.д['списания'] if w['катушка'] == spool['id']])

    s.взвесить(spool['id'], брутто_г=800, тара_г=150)            # 650 g on the scale
    assert s.остаток(spool) == {'остаток_г': 650.0, 'списано_г': 0.0, 'расчётный_г': 650.0}
    assert spool['точка']['как'] == 'взвешена' and spool['тара_г'] == 150
    assert len(spool['точки_ранее']) == 1                       # the old anchor is kept

    printer.jobs.append(job('0000BA', _local(B_PLA), [30.0], seconds=7200))
    s.синхронизировать('http://printer', printer.get)
    assert s.остаток(spool)['остаток_г'] == 620.0
    assert len([w for w in s.д['списания'] if w['катушка'] == spool['id']]) == before + 1   # nothing erased


def test_job_that_finished_before_the_weighing_is_not_subtracted_twice(tmp_path):
    s = new_stock(tmp_path, now=at(100))
    spool = open_spool(s, B_PLA)
    printer = Printer(jobs=[job('000001', _local(B_PLA), [50.0], seconds=10)])
    s.взвесить(spool['id'], 700, тара_г=150, дата=at(50))        # weighed after the job ended
    s.синхронизировать('http://printer', printer.get)            # but synced only now
    assert s.остаток(spool)['остаток_г'] == 550.0


def test_weighing_uses_the_manufacturer_tare_table(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, 'Brand C CR-PETG')
    s.д['тары']['Brand C'] = 165
    s.взвесить(spool['id'], 1000)
    assert s.остаток(spool)['остаток_г'] == 835.0
    assert spool['точка']['тара_г'] == 165
    assert s.тара_для('Brand B Whatever') == 170           # unknown maker: the default


def test_default_tare_table():
    assert stock.ТАРЫ_ПО_УМОЛЧАНИЮ['ELEGOO'] == 160 and stock.ТАРЫ_ПО_УМОЛЧАНИЮ['Creality'] == 165
    assert stock.ТАРЫ_ПО_УМОЛЧАНИЮ['DeepLee'] == 150


def test_tare_lookup_matches_the_start_of_the_name_ignoring_case(tmp_path):
    s = new_stock(tmp_path)
    assert s.тара_для('creality CR-PETG') == 165
    assert s.тара_для('Elegoo Rapid PETG') == 160
    assert s.тара_для('My Creality PETG') == 170              # only the start counts


def test_weighing_rejects_impossible_weights(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PLA, тара_г=150)
    for bad in (100, 1500, 0, 'abc', None):
        with pytest.raises(stock.ОтказСклада):
            s.взвесить(spool['id'], bad)
    assert spool['точка']['как'] == 'новая'


def test_weighing_starts_tracking_a_do_not_track_spool(tmp_path):
    s = new_stock(tmp_path)
    spool = s.создать(B_PETG, учёт='не_учитывать')
    assert spool['состояние'] == 'не_учитывать' and s.остаток(spool)['остаток_г'] is None
    s.взвесить(spool['id'], 700, тара_г=160)
    assert spool['состояние'] == 'открыта' and s.остаток(spool)['остаток_г'] == 540.0


def test_manual_correction_is_an_anchor_too(tmp_path):
    s = new_stock(tmp_path, now=at(100))
    spool = open_spool(s, B_PLA)
    s.поправить(spool['id'], 321.5)
    assert s.остаток(spool)['остаток_г'] == 321.5 and spool['точка']['как'] == 'вручную'


def test_remaining_never_shows_below_zero(tmp_path):
    s = new_stock(tmp_path)
    spool = open_spool(s, B_PETG, номинал_г=100)
    s.синхронизировать('http://printer', Printer().get)
    assert s.остаток(spool)['остаток_г'] == 0.0 and s.остаток(spool)['расчётный_г'] < 0


def test_do_not_track_spool_keeps_history_without_a_remaining_amount(tmp_path):
    s = new_stock(tmp_path)
    spool = s.создать(B_PETG, учёт='не_учитывать', дата='2000-01-01')
    s.синхронизировать('http://printer', Printer().get)
    assert spool_writeoffs(s, spool) and all(w.get('без_учёта') for w in spool_writeoffs(s, spool))
    assert s.остаток(spool)['остаток_г'] is None
    assert not [з for з in s.д['задачи_без_катушки'] if з.get('пластик') == B_PETG]


# ── открыта давно ─────────────────────────────────────────────────────────────

def test_opened_since_date_backfills_from_history(tmp_path):
    s = new_stock(tmp_path, now=at(100))
    printer = Printer()
    s.синхронизировать('http://printer', printer.get)            # no spool yet: everything waits
    before = [з for з in s.д['задачи_без_катушки'] if з['пластик'] == B_PETG]
    assert before and {з['код'] for з in before} == {'нет_открытой'}

    a7 = next(j for j in JOBS if j['job_id'] == '0000A7')
    since = stock._склад_время(a7['end_time'] - 1)
    spool = s.создать(B_PETG, учёт='с_даты', дата=since)
    expected = fixture_grams(B_PETG, since=a7['end_time'] - 1)
    assert 200 < expected < fixture_grams(B_PETG)
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - expected, abs=0.5)
    assert spool['состояние'] == 'открыта' and spool['открыта'] == since
    taken = {w['задача'] for w in spool_writeoffs(s, spool)}
    left = {з['задача'] for з in s.д['задачи_без_катушки'] if з['пластик'] == B_PETG}
    assert {'0000A7', '0000AA', '0000AD'} <= taken and {'0000A5', '0000A6'} == left

    # Syncing again changes nothing, and new jobs keep subtracting.
    s.синхронизировать('http://printer', printer.get)
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - expected, abs=0.5)
    printer.jobs.append(job('0000BA', _local(B_PETG), [40.0], seconds=7200))
    s.синхронизировать('http://printer', printer.get)
    assert s.остаток(spool)['остаток_г'] == pytest.approx(1000 - expected - 40, abs=0.5)


def test_job_older_than_the_opening_goes_to_unmatched(tmp_path):
    s = new_stock(tmp_path)
    spool = s.создать(B_PETG, дата=at(-500))
    printer = Printer(jobs=[job('000001', _local(B_PETG), [10.0], seconds=-1000),
                            job('000002', _local(B_PETG), [20.0], seconds=0)])
    s.синхронизировать('http://printer', printer.get)
    assert [w['задача'] for w in spool_writeoffs(s, spool)] == ['000002']
    assert s.д['задачи_без_катушки'][0]['код'] == 'до_открытия'


def test_replacing_a_spool_finishes_the_old_one_and_remembers_the_empty_bobbin(tmp_path):
    s = new_stock(tmp_path)
    old = open_spool(s, 'Brand C CR-PETG')
    new = s.создать('Brand C CR-PETG', заменяет=old['id'])
    assert old['состояние'] == 'закончилась' and new['состояние'] == 'открыта'
    s.закончить(new['id'], пустая_г=171)
    assert new['тара_г'] == 171 and s.д['тары']['Brand'] == 171
    assert s.тара_для('Brand C CR-PETG') == 171
    with pytest.raises(stock.ОтказСклада):
        s.взвесить(new['id'], 500)


def test_edit_open_and_validation(tmp_path):
    s = new_stock(tmp_path, now='2026-12-01T10:00:00')
    spool = s.создать(B_PETG, запас=True, цвет='#ffffff', цена=1290)
    assert spool['состояние'] == 'запас' and spool['цвет'] == '#FFFFFF' and spool['id'] == 'k-0001'
    s.изменить(spool['id'], название_цвета='белый', номинал_г=1000, тара_г=155, цена='')
    assert (spool['название_цвета'], spool['тара_г'], spool['цена']) == ('белый', 155.0, None)
    with pytest.raises(stock.ОтказСклада):
        s.изменить(spool['id'], состояние='открыта')
    with pytest.raises(stock.ОтказСклада):
        s.изменить(spool['id'], цвет='red')
    s.открыть(spool['id'])
    assert spool['состояние'] == 'открыта' and spool['открыта'] == '2026-12-01T10:00:00'
    assert s.создать(B_PETG)['id'] == 'k-0002'
    for bad in ({'пластик': ''}, {'пластик': B_PETG, 'номинал_г': -5}, {'пластик': B_PETG, 'учёт': 'как-нибудь'},
                {'пластик': B_PETG, 'дата': 'вчера', 'учёт': 'с_даты'}):
        with pytest.raises(stock.ОтказСклада):
            s.создать(**bad)


# ── файл ──────────────────────────────────────────────────────────────────────

def test_save_is_atomic_and_round_trips(tmp_path):
    s = new_stock(tmp_path / 'new-folder')
    open_spool(s, B_PETG, название_цвета='белый')
    assert sorted(p.name for p in (tmp_path / 'new-folder').iterdir()) == ['Склад.json']
    again = stock.Склад(str(tmp_path / 'new-folder'))
    assert again.д['катушки'][0]['название_цвета'] == 'белый'
    assert again.д['тары']['ELEGOO'] == 160


def test_corrupt_file_is_reported_and_left_alone(tmp_path):
    (tmp_path / 'Склад.json').write_text('{"катушки": [', encoding='utf-8')
    with pytest.raises(stock.ОтказСклада, match='повреждён'):
        stock.Склад(str(tmp_path))
    assert (tmp_path / 'Склад.json').read_text(encoding='utf-8') == '{"катушки": ['


def test_user_tare_table_overrides_defaults_but_keeps_new_ones(tmp_path):
    (tmp_path / 'Склад.json').write_text(json.dumps({'тары': {'Creality': 190}}), encoding='utf-8')
    s = stock.Склад(str(tmp_path))
    assert s.д['тары']['Creality'] == 190 and s.д['тары']['ELEGOO'] == 160


# ── сеть: только GET ──────────────────────────────────────────────────────────

class _Recorder(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        self.seen.append((self.command, self.path, self.headers.get('Range')))
        body = b'tail-of-file'
        self.send_response(206 if self.headers.get('Range') else 200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_real_fetcher_sends_get_with_range_only():
    _Recorder.seen = []
    server = http.server.HTTPServer(('127.0.0.1', 0), _Recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = 'http://127.0.0.1:{}/server/files/gcodes/a.gcode'.format(server.server_port)
        assert stock.склад_получить(url, {'Range': 'bytes=-65536'}) == (206, b'tail-of-file')
        assert stock.склад_получить(url) == (200, b'tail-of-file')
    finally:
        server.shutdown()
    assert _Recorder.seen == [('GET', '/server/files/gcodes/a.gcode', 'bytes=-65536'),
                              ('GET', '/server/files/gcodes/a.gcode', None)]


def test_real_fetcher_times_out_instead_of_hanging(monkeypatch):
    monkeypatch.setattr(stock, '_СКЛАД_ТАЙМАУТ', 0.3)
    silent = socket.socket()            # accepts connections in the backlog, never answers
    silent.bind(('127.0.0.1', 0))
    silent.listen(1)
    try:
        with pytest.raises(OSError):
            stock.склад_получить('http://127.0.0.1:{}/x'.format(silent.getsockname()[1]))
    finally:
        silent.close()
