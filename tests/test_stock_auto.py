"""The automatic side of the stock: background sync on Orca events, plate weight, thumbnails."""
import io
import json
import sys
import threading
import time
import urllib.error
import zipfile
from pathlib import Path

import pytest

if sys.version_info < (3, 10):
    pytest.skip('the OrcaSlicer plugin requires Python 3.10+', allow_module_level=True)
for _module in ('trimesh', 'numpy', 'shapely', 'mapbox_earcut', 'DracoPy', 'scipy'):
    pytest.importorskip(_module)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalibrovka as plugin  # noqa: E402
import склад as stock  # noqa: E402
from test_stock import B_PETG, B_PLA, PREFIX, Printer, at, job  # noqa: E402

ADDRESS = 'http://printer.test'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64


class Ctx:
    """Stands in for orca.LifecycleEventContext: plain attributes, `code` is an enum-like value."""

    def __init__(self, msg='', name='', code='LifecycleEvtCode.Ok', **more):
        self.msg, self.name, self.code = msg, name, code
        for key, value in more.items():
            setattr(self, key, value)


class Posts(list):
    """A page's post_message: records what the plugin sent, from any thread."""

    def __init__(self):
        super().__init__()
        self.threads = []

    def __call__(self, data):
        self.threads.append(threading.current_thread())
        self.append(json.loads(json.dumps(data)))       # the host serialises the same way

    def events(self, name):
        return [p for p in self if p.get('событие') == name]


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, 'ДАННЫЕ', str(tmp_path))
    stock._СКЛАД_НЕТ_МИНИАТЮРЫ.clear()
    return tmp_path


def make_stock(folder, address=ADDRESS, spools=(B_PETG,)):
    s = stock.Склад(str(folder))
    for plastic in spools:
        s.создать(plastic, дата='2000-01-01')
    if address:
        s.задать_принтер(адрес=address)
    s.сохранить()
    return s


def worker(folder, printer, posts, delay=0.0):
    w = plugin.ФоновыйСклад(папка=lambda: str(folder), отправить=posts, получить=printer.get)
    w.ЗАДЕРЖКА, w.ПЕРЕРЫВ = delay, 0.0
    return w


def history_calls(printer):
    return [url for url, _ in printer.calls if '/server/history/list' in url]


# ── синхронизация по событиям ────────────────────────────────────────────────

def test_print_finished_syncs_off_the_calling_thread_and_posts_the_new_stock(data):
    make_stock(data)
    printer, posts = Printer(), Posts()
    seen_threads = []
    original = printer.get

    def get(url, headers=None):
        seen_threads.append(threading.current_thread())
        return original(url, headers)

    printer.get = get
    w = worker(data, printer, posts, delay=0.2)
    started = time.monotonic()
    assert plugin.событие_orca('PrintJobFinished', Ctx(name='project', source='print_job'), w) == 'синхронизация'
    assert time.monotonic() - started < 0.15 and printer.calls == []      # Orca is not kept waiting
    assert w.дождаться()
    assert seen_threads and all(t is not threading.current_thread() for t in seen_threads)

    [changed] = posts.events('СкладИзменён')
    assert set(changed) == {'событие', 'склад'}
    spool = changed['склад']['катушки'][0]
    assert spool['пластик'] == B_PETG and spool['списано_г'] > 500
    assert changed['склад']['синхронизация']['в_сети'] is True


def test_a_burst_of_events_makes_one_sync(data):
    make_stock(data)
    printer, posts = Printer(), Posts()
    w = worker(data, printer, posts, delay=0.2)
    plugin.событие_orca('PrintJobFinished', Ctx(), w)
    plugin.событие_orca('PrintStateChanged', Ctx(msg='complete', name='device'), w)
    plugin.событие_orca('PrintStateChanged', Ctx(msg='Finished', name='device'), w)
    assert w.дождаться()
    assert len(history_calls(printer)) == 2         # one sync: two pages of the captured history
    assert len(posts.events('СкладИзменён')) == 1


def test_events_while_a_sync_runs_are_not_lost(data):
    make_stock(data)
    printer, posts = Printer(), Posts()
    gate, original = threading.Event(), printer.get

    def slow(url, headers=None):
        gate.wait(5)
        return original(url, headers)

    printer.get = slow
    w = worker(data, printer, posts)
    plugin.событие_orca('PrintJobFinished', Ctx(), w)
    time.sleep(0.1)                                 # the first sync is now waiting on the printer
    printer.jobs.append(job('0000BA', PREFIX + B_PETG, [10.0]))
    plugin.событие_orca('PrintStateChanged', Ctx(msg='cancelled'), w)
    gate.set()
    assert w.дождаться()
    assert len(posts.events('СкладИзменён')) == 2
    assert any(wo['задача'] == '0000BA' for wo in stock.Склад(str(data)).д['списания'])


@pytest.mark.parametrize('state', ['paused', 'preparing', ''])
def test_intermediate_print_state_does_not_sync(data, state):
    make_stock(data)
    printer, posts = Printer(), Posts()
    w = worker(data, printer, posts)
    assert plugin.событие_orca('PrintStateChanged', Ctx(msg=state), w) is None
    assert w.дождаться() and printer.calls == [] and posts == []


@pytest.mark.parametrize('state', ['complete', 'cancelled', 'error', 'Failed', 'standby/idle'])
def test_print_state_that_ends_a_print_syncs(data, state):
    make_stock(data)
    w = worker(data, Printer(), Posts())
    assert plugin.событие_orca('PrintStateChanged', Ctx(msg=state), w) == 'синхронизация'
    assert w.дождаться()


def test_offline_printer_goes_to_the_diagnostics_log_not_to_the_page(data):
    make_stock(data)
    posts = Posts()
    w = worker(data, Printer(offline=True), posts)
    plugin._ЖУРНАЛ_СКЛАДА.clear()
    plugin.событие_orca('PrintJobFinished', Ctx(), w)
    assert w.дождаться()
    assert posts == []
    assert any('не удалась' in line and 'Принтер не ответил' in line for line in plugin._ЖУРНАЛ_СКЛАДА)
    assert plugin.host_info()['журнал_склада'][-1] == plugin._ЖУРНАЛ_СКЛАДА[-1]


def test_broken_post_message_is_logged_and_the_worker_keeps_going(data):
    make_stock(data)

    def broken(_):
        raise RuntimeError('page is gone')

    printer = Printer()
    w = plugin.ФоновыйСклад(папка=lambda: str(data), отправить=broken, получить=printer.get)
    w.ЗАДЕРЖКА = w.ПЕРЕРЫВ = 0.0
    plugin._ЖУРНАЛ_СКЛАДА.clear()
    w.синхронизировать('test')
    assert w.дождаться()
    assert any('page is gone' in line for line in plugin._ЖУРНАЛ_СКЛАДА)
    w.синхронизировать('test again')
    assert w.дождаться() and len(history_calls(printer)) == 3


def test_startup_sync_runs_once_and_only_with_an_address(data, tmp_path_factory):
    printer, posts = Printer(), Posts()
    empty = tmp_path_factory.mktemp('empty')
    w = worker(empty, printer, posts)
    assert w.при_старте() is False and printer.calls == []

    make_stock(data)
    w = worker(data, printer, posts)
    assert w.при_старте() is True
    assert w.дождаться() and len(posts.events('СкладИзменён')) == 1
    assert w.при_старте() is False


def test_job_still_printing_is_checked_again_later(data):
    make_stock(data, spools=(B_PLA,))
    printer, posts = Printer(), Posts()              # the captured history ends with a job in progress
    w = worker(data, printer, posts)
    w.ПОКА_ПЕЧАТАЕТ = 0.3
    w.синхронизировать('test')

    def wait_for(condition):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not condition():
            time.sleep(0.02)
        return condition()

    assert wait_for(lambda: posts.events('СкладИзменён'))
    assert posts.events('СкладИзменён')[0]['склад']['печатается']
    done = next(j for j in printer.jobs if j['job_id'] == '0000B9')
    done.update(status='completed', end_time=done['start_time'] + 4000, filament_used=8443.71)
    assert wait_for(lambda: posts.events('СкладИзменён')[-1]['склад']['печатается'] == [])
    assert w.дождаться()                                          # and then it stops checking
    calls = len(history_calls(printer))
    time.sleep(0.5)
    assert len(history_calls(printer)) == calls
    assert any(wo['задача'] == '0000B9' for wo in stock.Склад(str(data)).д['списания'])


# ── синхронизация со страницы ────────────────────────────────────────────────

def test_page_sync_is_answered_from_the_worker_with_the_same_id(data):
    make_stock(data)
    posts = Posts()
    w = worker(data, Printer(), posts, delay=5)      # a page request does not wait for the debounce
    assert w.принять({'id': 7, 'действие': 'склад_синхронизировать'}) is True
    assert w.дождаться()
    [reply] = [p for p in posts if p.get('id') == 7]
    assert reply['ок'] is True and reply['действие'] == 'склад_синхронизировать'
    assert reply['синхронизация']['в_сети'] is True and reply['склад']['катушки']


def test_page_sync_with_a_bad_address_is_refused_at_once(data):
    posts = Posts()
    w = worker(data, Printer(), posts)
    assert w.принять({'id': 3, 'действие': 'склад_синхронизировать', 'адрес': 'ftp://x'}) is True
    assert posts[0]['id'] == 3 and posts[0]['ок'] is False and 'http://' in posts[0]['ошибка']
    assert w.принять({'id': 4, 'действие': 'склад_синхронизировать'}) is True
    assert posts[1]['ок'] is False and 'адрес' in posts[1]['ошибка']
    assert w.принять({'id': 5, 'действие': 'склад'}) is False      # everything else goes to handle()


def test_page_sync_remembers_a_new_address(data):
    make_stock(data, address=None)
    printer, posts = Printer(), Posts()
    w = worker(data, printer, posts)
    w.принять({'id': 1, 'действие': 'склад_синхронизировать', 'адрес': 'printer.test/'})
    assert w.дождаться() and posts[-2]['ок'] is True
    assert stock.Склад(str(data)).принтер()['адрес'] == ADDRESS
    assert history_calls(printer)[0].startswith(ADDRESS + '/server/history/list')


def test_resync_through_the_worker_is_idempotent(data):
    make_stock(data, spools=(B_PETG, B_PLA))
    printer, posts = Printer(), Posts()
    w = worker(data, printer, posts)
    w.синхронизировать('first')
    assert w.дождаться()
    before = stock.Склад(str(data)).д
    w.синхронизировать('second')
    assert w.дождаться()
    s = stock.Склад(str(data))
    s.принтер()['последняя_задача'] = None                   # even a lost pointer cannot double anything
    s.сохранить()
    w.синхронизировать('third')
    assert w.дождаться()
    after = stock.Склад(str(data)).д
    assert after['списания'] == before['списания']
    assert after['задачи_без_катушки'] == before['задачи_без_катушки']
    assert len(posts.events('СкладИзменён')) == 3


# ── вес плиты перед печатью ──────────────────────────────────────────────────

def gcode(grams, presets, header_total=None, total=True, moves=2000, printer='Example Printer 0.4 nozzle'):
    """A file shaped like an OrcaSlicer 2.5 export: header, moves, config block, totals at the end."""
    head = '; HEADER_BLOCK_START\n; generated by OrcaSlicer\n'
    if header_total is not None:
        head += '; total filament weight [g] : {}\n'.format(header_total)
    head += '; HEADER_BLOCK_END\n'
    body = 'G1 X1 Y1 E0.1\n' * moves
    config = ('; CONFIG_BLOCK_START\n; filament_settings_id = {}\n; filament_type = PETG\n'
              '; printer_settings_id = "{}"\n; CONFIG_BLOCK_END\n').format(
        ';'.join('"{}"'.format(p) for p in presets), printer)
    tail = ''
    if grams is not None:
        tail += '; filament used [mm] = 1.0\n; filament used [g] = {}\n'.format(', '.join('%.2f' % g for g in grams))
        if total:
            tail += '; total filament used [g] = {:.2f}\n'.format(sum(grams))
    return (head + body + config + tail).encode('utf-8')


def test_footer_with_one_filament():
    plate = stock.склад_разобрать_плиту(gcode([27.76], [PREFIX + B_PETG]).decode())
    assert plate == {'по_слотам': [27.76], 'всего': 27.76, 'пресеты': [PREFIX + B_PETG], 'цвета': [],
                     'принтер': 'Example Printer 0.4 nozzle'}


def test_footer_with_several_filaments_and_quoted_names():
    text = gcode([12.5, 0.0, 3.25], [PREFIX + 'A; B', 'Generic PLA @System', PREFIX + B_PLA]).decode()
    plate = stock.склад_разобрать_плиту(text)
    assert plate['по_слотам'] == [12.5, 0.0, 3.25] and plate['всего'] == 15.75
    assert plate['пресеты'] == [PREFIX + 'A; B', 'Generic PLA @System', PREFIX + B_PLA]


def test_footer_falls_back_to_the_header_total():
    plate = stock.склад_разобрать_плиту(gcode(None, [PREFIX + B_PETG], header_total='41.5').decode())
    assert plate == {'по_слотам': [], 'всего': 41.5, 'пресеты': [PREFIX + B_PETG], 'цвета': [],
                     'принтер': 'Example Printer 0.4 nozzle'}
    plate = stock.склад_разобрать_плиту(gcode([3.0, 4.0], ['a', 'b'], total=False).decode())
    assert plate['всего'] == 7.0


def test_footer_without_weights():
    assert stock.склад_разобрать_плиту('G1 X1\n') == {'по_слотам': [], 'всего': None, 'пресеты': [], 'цвета': [],
                                                                 'принтер': None}


def test_reading_a_big_gcode_and_a_gcode_3mf(tmp_path):
    big = tmp_path / 'plate.gcode'
    big.write_bytes(gcode([10.0], ['x'], header_total='10', moves=100000))     # ~1.4 MB
    text = stock.склад_прочитать_плиту(str(big))
    assert len(text) < big.stat().st_size and stock.склад_разобрать_плиту(text)['по_слотам'] == [10.0]

    packed = tmp_path / 'plate.gcode.3mf'
    with zipfile.ZipFile(packed, 'w') as archive:
        archive.writestr('Metadata/plate_1.gcode', gcode([5.5], ['y']))
        archive.writestr('3D/3dmodel.model', '<model/>')
    assert stock.склад_разобрать_плиту(stock.склад_прочитать_плиту(str(packed)))['по_слотам'] == [5.5]


@pytest.mark.parametrize('ctx, expected', [
    (Ctx(msg=r'C:\Exports\plate_1.gcode'), r'C:\Exports\plate_1.gcode'),
    (Ctx(msg='/home/someone/plate.gcode.3mf'), '/home/someone/plate.gcode.3mf'),
    (Ctx(msg=r'Exported to D:\out\a b.gcode'), r'D:\out\a b.gcode'),
    (Ctx(msg='', name=r'C:\x\plate.gcode'), r'C:\x\plate.gcode'),
    ({'msg': r'C:\x\from-dict.gcode'}, r'C:\x\from-dict.gcode'),
    (Ctx(msg='export ok', name='Project'), None),
])
def test_export_path_comes_from_the_context(ctx, expected):
    assert plugin.путь_экспорта(ctx) == expected


@pytest.mark.parametrize('path', [
    r'C:\Temp\orcaslicer_model\Mon_Jan_01\12_00_00\Metadata\plate_1.gcode',
    'C:/Temp/ORCASLICER_MODEL/Mon_Jan_01/12_00_00/Metadata/plate_1.gcode',
    '/tmp/orcaslicer_model/Mon_Jan_01/12_00_00/Metadata/plate_1.gcode',
    r'D:\Cache\orcaslicer_model\plate.gcode.3mf',
])
def test_orca_internal_temporary_plate_is_recognised(path):
    assert plugin._временная_плита_orca(path) is True


@pytest.mark.parametrize('path', [
    r'C:\Exports\plate.gcode',
    r'C:\Exports\orcaslicer_model_backup\plate.gcode',
    '/home/someone/models/plate.gcode.3mf',
])
def test_regular_export_is_not_mistaken_for_a_temporary_plate(path):
    assert plugin._временная_плита_orca(path) is False


def test_orca_temporary_export_is_never_queued_or_read(data, monkeypatch):
    path = data / 'orcaslicer_model' / 'Mon_Jan_01' / '12_00_00' / 'Metadata' / 'plate_1.gcode'
    path.parent.mkdir(parents=True)
    path.write_bytes(gcode([20.0], [PREFIX + B_PETG]))
    posts = Posts()
    w = worker(data, Printer(), posts)

    def forbidden_read(_):
        raise AssertionError('the internal Orca preview must not be opened')

    monkeypatch.setattr(plugin, 'склад_прочитать_плиту', forbidden_read)
    assert plugin.событие_orca('GCodeExportFinished', Ctx(msg=str(path)), w) is None
    assert w._нить is None and w.дождаться() and posts == []


def export(data, posts, grams, presets, selected=None, **ctx):
    path = data / 'export.gcode'
    path.write_bytes(gcode(grams, presets))
    w = worker(data, Printer(), posts)
    plugin._host['первый_слот'] = selected
    result = plugin.событие_orca('GCodeExportFinished', Ctx(msg=str(path), **ctx), w)
    assert w.дождаться()
    return result


def test_plate_weight_fits_on_the_spool(data):
    s = make_stock(data)
    spool = s.д['катушки'][0]
    posts = Posts()
    assert export(data, posts, [146.0], [PREFIX + B_PETG + ' @0.6 nozzle']) == 'вес_плиты'
    assert posts.events('ВесПлиты') == [{'событие': 'ВесПлиты', 'нужно_г': 146.0, 'остаток_г': 1000.0,
                      'катушка': spool['id'], 'имя': B_PETG, 'цвет': None, 'варианты': [],
                      'хватает': True}]


def test_plate_weight_does_not_fit(data):
    s = make_stock(data)
    s.поправить(s.д['катушки'][0]['id'], 120)
    posts = Posts()
    export(data, posts, [146.0, 3.0], [PREFIX + B_PETG, PREFIX + B_PLA])
    [weight] = posts.events('ВесПлиты')
    assert weight['нужно_г'] == 146.0 and weight['остаток_г'] == 120.0 and weight['хватает'] is False


def test_plate_weight_with_a_spool_that_is_not_tracked(data):
    s = make_stock(data)
    s.не_учитывать(s.д['катушки'][0]['id'])
    posts = Posts()
    export(data, posts, [20.0], [PREFIX + B_PETG])
    [weight] = posts.events('ВесПлиты')
    assert weight['катушка'] == 'k-0001' and weight['остаток_г'] is None and weight['хватает'] is None


def test_plate_weight_with_no_spool_for_the_plastic(data):
    make_stock(data)
    posts = Posts()
    export(data, posts, [20.0], ['Generic PLA @System'])
    assert posts.events('ВесПлиты') == [{'событие': 'ВесПлиты', 'нужно_г': 20.0, 'остаток_г': None,
                      'катушка': None, 'имя': 'Generic PLA @System', 'цвет': None,
                      'варианты': [], 'хватает': None}]


def test_plate_weight_uses_the_orca_selection_when_the_gcode_names_nothing(data):
    make_stock(data)
    posts = Posts()
    export(data, posts, [20.0], [], selected=B_PETG)
    [weight] = posts.events('ВесПлиты')
    assert weight['имя'] == B_PETG and weight['катушка'] == 'k-0001' and weight['хватает'] is True


def test_failed_export_and_unreadable_gcode_post_nothing(data):
    make_stock(data)
    posts = Posts()
    assert export(data, posts, [20.0], [PREFIX + B_PETG], code='LifecycleEvtCode.Error') is None
    plugin._ЖУРНАЛ_СКЛАДА.clear()
    w = worker(data, Printer(), posts)
    plugin.событие_orca('GCodeExportFinished', Ctx(msg=str(data / 'missing.gcode')), w)
    assert w.дождаться() and posts == []
    assert any('не прочитан' in line for line in plugin._ЖУРНАЛ_СКЛАДА)


def test_first_export_context_is_written_to_the_log(data):
    make_stock(data)
    plugin._записанные_события.discard('GCodeExportFinished')
    plugin._ЖУРНАЛ_СКЛАДА.clear()
    export(data, Posts(), [1.0], ['x'], id='42', source='plater', index=0)
    line = next(line for line in plugin._ЖУРНАЛ_СКЛАДА if 'Событие GCodeExportFinished' in line)
    assert '"source": "plater"' in line and 'export.gcode' in line


# ── миниатюры ────────────────────────────────────────────────────────────────

class ThumbPrinter:
    def __init__(self, files=None):
        self.files, self.calls = files or {}, []

    def get(self, url, headers=None):
        self.calls.append(url)
        prefix = ADDRESS + '/server/files/gcodes/'
        assert url.startswith(prefix), url
        name = url[len(prefix):]
        if name not in self.files:
            raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
        return 200, self.files[name]


@pytest.mark.parametrize('path', [
    None, '', '../.thumbs/a.png', '.thumbs/../../moonraker.conf', 'a/../.thumbs/x.png', '/.thumbs/a.png',
    'http://evil.test/.thumbs/a.png', '//evil.test/.thumbs/a.png', r'.thumbs\a.png', 'C:/.thumbs/a.png',
    '.thumbs/a.gcode', 'model.png', 'sub/a.png', '.thumbs/a.png?x=1', '.thumbs/a.png#x', '.thumbs/./a.png',
    '.thumbs//a.png', '.thumbs/a.png\x00.jpg', 'x' * 600 + '/.thumbs/a.png', 42,
])
def test_thumbnail_paths_outside_the_gcode_thumbs_are_refused(data, path):
    with pytest.raises(stock.ОтказСклада):
        stock.склад_путь_миниатюры(path)
    make_stock(data)
    reply = plugin.handle({'id': 1, 'действие': 'склад_миниатюра', 'путь': path})
    assert reply['ок'] is False and 'миниатюры' in reply['ошибка']


@pytest.mark.parametrize('path', ['.thumbs/model-0000B9-144x144.png', 'sub dir/.thumbs/a b-32x32.PNG',
                                  '.thumbs/%2e%2e.jpg'])
def test_thumbnail_paths_inside_are_accepted(path):
    assert stock.склад_путь_миниатюры(path) == path


def test_thumbnail_is_fetched_from_the_configured_printer_and_cached(data):
    make_stock(data)
    printer = ThumbPrinter({'sub%20dir/.thumbs/a%20b-144x144.png': PNG, '.thumbs/%252e%252e.png': PNG})
    s = stock.Склад(str(data))
    url = s.миниатюра('sub dir/.thumbs/a b-144x144.png', printer.get)
    assert url.startswith('data:image/png;base64,')
    assert printer.calls == [ADDRESS + '/server/files/gcodes/sub%20dir/.thumbs/a%20b-144x144.png']
    assert stock.Склад(str(data)).миниатюра('sub dir/.thumbs/a b-144x144.png', printer.get) == url
    assert len(printer.calls) == 1                                  # second time from the disk cache
    cached = list((data / 'Миниатюры').iterdir())
    assert len(cached) == 1 and cached[0].read_bytes() == PNG
    # Percent signs are sent escaped: the printer sees the literal name, never "..".
    assert s.миниатюра('.thumbs/%2e%2e.png', printer.get).startswith('data:image/png')


def test_missing_wrong_or_huge_thumbnails_give_no_picture(data):
    make_stock(data)
    printer = ThumbPrinter({'.thumbs/html.png': b'<html>not an image</html>',
                            '.thumbs/huge.png': PNG + b'\x00' * (300 * 1024)})
    s = stock.Склад(str(data))
    assert s.миниатюра('.thumbs/gone.png', printer.get) is None
    assert s.миниатюра('.thumbs/gone.png', printer.get) is None
    assert printer.calls.count(ADDRESS + '/server/files/gcodes/.thumbs/gone.png') == 1    # 404 is remembered
    assert s.миниатюра('.thumbs/html.png', printer.get) is None
    assert s.миниатюра('.thumbs/huge.png', printer.get) is None
    assert not (data / 'Миниатюры').exists()
    offline = Printer(offline=True)
    assert s.миниатюра('.thumbs/other.png', offline.get) is None


def test_thumbnail_needs_a_printer_address(data):
    make_stock(data, address=None)
    reply = plugin.handle({'id': 1, 'действие': 'склад_миниатюра', 'путь': '.thumbs/a.png'})
    assert reply == {'id': 1, 'действие': 'склад_миниатюра', 'ок': False, 'ошибка': 'Не указан адрес принтера.'}


def test_thumbnail_action_shape_through_handle(data, monkeypatch):
    make_stock(data)
    printer = ThumbPrinter({'.thumbs/a.png': PNG})
    monkeypatch.setattr(stock, 'склад_получить', lambda url, headers=None, предел=None: printer.get(url, headers))
    reply = plugin.handle({'id': 9, 'действие': 'склад_миниатюра', 'путь': '.thumbs/a.png'})
    assert set(reply) == {'id', 'действие', 'ок', 'данные'} and reply['ок'] is True
    assert reply['данные'].startswith('data:image/png;base64,')


def test_thumbnail_through_the_worker_answers_cached_ones_at_once(data):
    make_stock(data)
    printer, posts = ThumbPrinter({'.thumbs/a.png': PNG}), Posts()
    w = worker(data, printer, posts)
    assert w.принять({'id': 1, 'действие': 'склад_миниатюра', 'путь': '.thumbs/a.png'}) is True
    assert w.дождаться() and posts[-1]['id'] == 1 and posts[-1]['данные'].startswith('data:image/png')
    assert w.принять({'id': 2, 'действие': 'склад_миниатюра', 'путь': '.thumbs/a.png'}) is True
    assert posts[-1]['id'] == 2 and posts[-1]['данные'] == posts[-2]['данные']
    assert posts.threads[-1] is threading.current_thread() and len(printer.calls) == 1
    assert w.принять({'id': 3, 'действие': 'склад_миниатюра', 'путь': '../x.png'}) is True
    assert posts[-1] == {'id': 3, 'действие': 'склад_миниатюра', 'ок': False, 'ошибка': posts[-1]['ошибка']}


def test_real_fetcher_refuses_a_body_over_the_limit(monkeypatch):
    class Response(io.BytesIO):
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(stock.urllib.request, 'urlopen', lambda request, timeout: Response(b'x' * 100))
    assert stock.склад_получить('http://printer.test/a.png', предел=50) == (200, None)
    assert stock.склад_получить('http://printer.test/a.png', предел=100) == (200, b'x' * 100)


# ── сопоставление задач и катушек ────────────────────────────────────────────

def test_nozzle_variants_and_file_safe_names_find_the_spool(tmp_path):
    s = stock.Склад(str(tmp_path))
    petg = s.создать(B_PETG, дата='2000-01-01')
    slashed = s.создать('Brand Z PLA/PHA', дата='2000-01-01')
    jobs = [job('000001', PREFIX + B_PETG + ' @0.6 nozzle', [10.0]),
            job('000002', PREFIX + B_PETG + '(1_температура.3mf)', [5.0]),
            job('000003', PREFIX + 'Brand Z PLA_PHA', [7.0]),
            job('000004', PREFIX + 'brand b rapid petg', [1.0]),
            job('000005', B_PETG + ' @0.6 nozzle', [3.0]),
            job('000006', 'Generic PLA @System', [2.0])]
    s.синхронизировать(ADDRESS, Printer(jobs=jobs).get)
    by_job = {w['задача']: w['катушка'] for w in s.д['списания']}
    assert by_job == {'000001': petg['id'], '000002': petg['id'], '000003': slashed['id'], '000004': petg['id'],
                      '000005': petg['id']}                 # an ordinary preset with the spool's name
    [plain] = s.д['задачи_без_катушки']
    assert plain['задача'] == '000006' and plain['код'] == 'не_filament_lab'


def test_unmatched_history_before_latest_weighing_is_skipped(tmp_path):
    s = stock.Склад(str(tmp_path), сейчас=lambda: at(1000))
    for colour in ('#D02020', '#A01818'):
        spool = s.создать(B_PETG, цвет=colour, дата='2000-01-01')
        s.взвесить(spool['id'], 1000, дата=at(50))
    old = job('000001', PREFIX + B_PETG, [10.0], seconds=10)
    old['metadata']['filament_colors'] = ['#B01A1A']
    foreign = job('000002', 'Other PLA', [5.0], seconds=20)
    recent = job('000003', PREFIX + B_PETG, [15.0], seconds=100)
    recent['metadata']['filament_colors'] = ['#B01A1A']
    printer = Printer(jobs=[old, foreign, recent])

    s.синхронизировать(ADDRESS, printer.get)
    assert [(z['задача'], z['г']) for z in s.д['задачи_без_катушки']] == [('000003', 15.0)]
    assert set(s.д['пропущенные']) == {'p-1/000001#0', 'p-1/000002#0'}

    s.принтер()['последняя_задача'] = None
    s.синхронизировать(ADDRESS, printer.get)
    assert [(z['задача'], z['г']) for z in s.д['задачи_без_катушки']] == [('000003', 15.0)]
    assert len(s.д['пропущенные']) == 2


def test_thumbnail_in_a_record_is_the_144_px_one_inside_the_files_folder(tmp_path):
    s = stock.Склад(str(tmp_path))
    s.создать(B_PETG, дата='2000-01-01')
    j = job('000001', PREFIX + B_PETG, [10.0], filename='sub/model.gcode')
    j['metadata']['thumbnails'] = [{'width': 32, 'height': 32, 'relative_path': '.thumbs/model-32x32.png'},
                                   {'width': 144, 'height': 144, 'relative_path': '.thumbs/model-144x144.png'},
                                   {'width': 600, 'height': 600, 'relative_path': '.thumbs/model-600x600.png'}]
    s.синхронизировать(ADDRESS, Printer(jobs=[j]).get)
    assert s.д['списания'][0]['миниатюра'] == 'sub/.thumbs/model-144x144.png'
    stock.склад_путь_миниатюры(s.д['списания'][0]['миниатюра'])        # and the page may ask for it


# ── регрессия на полной истории реального принтера ───────────────────────────

FULL = json.loads((Path(__file__).parent / 'data' / 'moonraker_history_full.json').read_text(encoding='utf-8'))
FULL_JOBS = FULL['result']['jobs']


def names_of(meta):
    name = meta['filament_name']
    return json.loads(name) if name.startswith('[') else [name]


def test_full_history_maps_every_filament_lab_slot_and_nothing_else(tmp_path):
    plastics = sorted({stock._склад_пластик(n) for j in FULL_JOBS for n in names_of(j['metadata'])} - {None})
    assert len(plastics) == 4
    s = stock.Склад(str(tmp_path), сейчас=lambda: '2099-01-01T00:00:00')
    spools = {p: s.создать(p, дата='2000-01-01') for p in plastics}
    printer = Printer(jobs=FULL_JOBS)
    first = s.синхронизировать(ADDRESS, printer.get)
    assert first['в_сети'] and first['новых_задач'] == 185 and len(history_calls(printer)) == 2

    # Independent arithmetic: every non-zero Filament Lab slot, by status.
    expected = {}
    for j in FULL_JOBS:
        meta = j['metadata']
        ratio = 1.0 if j['status'] == 'completed' else min(1.0, j['filament_used'] / meta['filament_total'])
        for slot, (name, weight) in enumerate(zip(names_of(meta), meta['filament_weights'])):
            # With or without the prefix: the preset name is matched to the spool's plastic.
            plastic = stock._склад_имя_пресета(name)
            if plastic in spools and round(weight * ratio, 2) >= 0.05:
                expected[(j['job_id'], slot)] = (plastic, round(weight * ratio, 2))
    got = {(w['задача'], w['слот']): (next(p for p, k in spools.items() if k['id'] == w['катушка']), w['г'])
           for w in s.д['списания']}
    assert got == expected and len(got) == 126          # 21 Filament Lab slots, 105 plain presets of the same names
    assert sum(1 for (job_id, slot) in got
               if names_of(next(j for j in FULL_JOBS if j['job_id'] == job_id)['metadata'])[slot].startswith(PREFIX)) == 21
    assert {(w['задача'], w['слот']) for w in s.д['списания'] if w['слот']} == {
        ('000025', 1), ('00002D', 1), ('00002F', 1), ('000031', 1), ('000032', 2), ('000053', 2), ('000056', 2),
        ('000058', 2), ('00005A', 1), ('0000AB', 1), ('0000AC', 1), ('0000AD', 1)}   # later slots of mixed jobs
    assert {'completed', 'cancelled'} <= {w['статус'] for w in s.д['списания']}
    assert {з['код'] for з in s.д['задачи_без_катушки']} == {'не_filament_lab'}
    assert not any(з['пресет'].startswith(PREFIX) for з in s.д['задачи_без_катушки'])
    statuses = {з['статус'] for з in s.д['задачи_без_катушки']}
    assert {'klippy_shutdown', 'cancelled', 'completed'} <= statuses
    every_status = statuses | {w['статус'] for w in s.д['списания']}
    assert 'klippy_disconnect' in every_status
    assert all(w['миниатюра'].endswith('-144x144.png') for w in s.д['списания'] if w['миниатюра'])

    written, unmatched = len(s.д['списания']), len(s.д['задачи_без_катушки'])
    again = s.синхронизировать(ADDRESS, printer.get)
    assert again['новых_задач'] == 0 and again['списано'] == []
    s.принтер()['последняя_задача'] = None
    s.синхронизировать(ADDRESS, printer.get)
    assert (len(s.д['списания']), len(s.д['задачи_без_катушки'])) == (written, unmatched)


# ── списания в виде для страницы ─────────────────────────────────────────────

def test_view_lists_write_offs_newest_first(tmp_path):
    s = stock.Склад(str(tmp_path))
    spool = s.создать(B_PETG, дата='2000-01-01')
    s.синхронизировать(ADDRESS, Printer().get)
    view = s.вид()['списания']
    assert len(view) == len(s.д['списания']) > 5
    dates = [w['дата'] for w in view]
    assert dates == sorted(dates, reverse=True)
    assert {w['задача'] for w in view} == {w['задача'] for w in s.д['списания']}
    first = view[0]
    assert first['катушка'] == spool['id']
    assert {'задача', 'слот', 'катушка', 'г', 'дата', 'файл', 'статус', 'миниатюра'} <= set(first)
    # Same date: the higher job number and slot come first.
    s.д['списания'] = [dict(first, задача='000010', слот=0), dict(first, задача='000011', слот=0),
                       dict(first, задача='000011', слот=1)]
    assert [(w['задача'], w['слот']) for w in s.вид()['списания']] == [('000011', 1), ('000011', 0), ('000010', 0)]


def test_view_caps_write_offs_at_the_last_thousand(tmp_path):
    s = stock.Склад(str(tmp_path))
    spool = s.создать(B_PETG, дата='2000-01-01')
    base = {'слот': 0, 'катушка': spool['id'], 'г': 1.0, 'файл': 'm.gcode', 'статус': 'completed', 'миниатюра': None}
    s.д['списания'] = [dict(base, задача='{:06X}'.format(n),
                            дата=stock._склад_время(1_700_000_000 + n * 60)) for n in range(1, 1201)]
    view = s.вид()['списания']
    assert len(view) == 1000
    assert view[0]['задача'] == '0004B0' and view[-1]['задача'] == '0000C9'     # 1200 … 201
    assert len(s.д['списания']) == 1200                     # the file keeps everything
    assert s.остаток(s.вид()['катушки'][0])['списано_г'] == 1200.0


def test_page_sync_of_a_printer_without_a_connection_is_refused(data):
    s = make_stock(data)
    s.задать_принтер(имя='Bench', тип='нет')                 # added last: now the selected printer
    posts = Posts()
    w = worker(data, Printer(), posts)
    assert w.принять({'id': 9, 'действие': 'склад_синхронизировать'}) is True
    assert posts[-1]['id'] == 9 and posts[-1]['ок'] is False and 'без подключения' in posts[-1]['ошибка']
    assert w.принять({'id': 10, 'действие': 'склад_синхронизировать', 'принтер': 'p-1'}) is True
    assert w.дождаться() and [p for p in posts if p.get('id') == 10][0]['ок'] is True


def test_preset_colour_is_read_from_the_preset_file(tmp_path, monkeypatch):
    users = tmp_path / 'user'
    monkeypatch.setattr(plugin, 'ПРЕСЕТЫ', str(users))
    (users / 'default' / 'filament').mkdir(parents=True)
    presets = {'One': {'filament_colour': ['#d02020']},
               'Many': {'filament_colour': ['#D02020', 'bad', '#2040d0ff']},
               'Joined': {'filament_colour': '#112233;#445566'},
               'None': {}}
    for name, extra in presets.items():
        (users / 'default' / 'filament' / (name + '.json')).write_text(
            json.dumps(dict(extra, name=name)), encoding='utf-8')
    index = plugin._индекс_пользовательских()
    assert plugin.цвет_пресета('One', index) == ['#D02020']
    assert plugin.цвет_пресета('Many', index) == ['#D02020', '#2040D0']
    assert plugin.цвет_пресета('Joined') == ['#112233', '#445566']
    assert plugin.цвет_пресета('None', index) == [] and plugin.цвет_пресета('Missing', index) == []
    # A preset that lives in the plugin's local set is read from there.
    [path] = plugin._пути_набора('Set preset')
    Path(path).parent.mkdir(parents=True)
    Path(path).write_text(json.dumps({'name': 'Set preset', 'filament_colour': ['#00ff00']}), encoding='utf-8')
    assert plugin.цвет_пресета('Set preset', index) == ['#00FF00']


@pytest.mark.parametrize('reserve', [True, False])
def test_stock_selects_first_slot_without_editing_preset(tmp_path, monkeypatch, reserve):
    from types import SimpleNamespace as Obj

    monkeypatch.setattr(plugin, 'ДАННЫЕ', str(tmp_path))
    copied = []
    monkeypatch.setattr(plugin, '_БУФЕР_ОБМЕНА', lambda text: copied.append(text) or False)
    k = stock.Склад(str(tmp_path)).создать(B_PLA, запас=reserve)
    message = dict(действие='склад_выбрать_в_orca', катушка=k['id'])
    monkeypatch.setattr(plugin, 'orca', None)
    assert not plugin.обработать(message)['ок']
    calls = []
    preset = PREFIX + B_PLA
    collection = Obj(preset_names=lambda: [preset], find_preset=lambda name: Obj(is_compatible=True))
    editor = Obj(begin_update=lambda slot, name: calls.append((slot, name)))
    host = Obj(preset=Obj(filament=editor), preset_bundle=lambda: Obj(filaments=collection))
    monkeypatch.setattr(plugin, 'orca', Obj(host=host))
    monkeypatch.setattr(plugin, '_контекст', lambda name: {'папка': str(tmp_path)})
    monkeypatch.setattr(plugin, 'selection', lambda: {'филаменты': [preset] if calls else []})
    result = plugin.обработать(message)
    assert result['ок'] and not result['скопировано']
    assert copied == [k['цвет']]
    assert calls == [(1, preset)]
    assert stock.Склад(str(tmp_path)).найти(k['id'])['состояние'] == k['состояние']
    calls.clear()
    collection.preset_names = lambda: []
    assert not plugin.обработать(message)['ок'] and not calls


@pytest.mark.parametrize('mode', ['unassigned', 'colour', 'single', 'disabled', 'failure'])
def test_start_notifications_are_sent_once_per_active_slot(data, mode, monkeypatch):
    s = make_stock(data, spools=())
    s.создать(B_PLA, цвет='#FF0000', название_цвета='Red', дата='2000-01-01')
    if mode != 'single':
        s.создать(B_PLA, цвет='#0000FF', дата='2000-01-01')
    record = job('0000F1', PREFIX + B_PLA, [12.5], status='in_progress')
    if mode != 'unassigned':
        record['metadata']['filament_colors'] = ['#FF0000']
    if mode == 'disabled':
        assert plugin.обработать(dict(действие='настройка', ключ='склад_уведомления', значение=False))['ок']
    sent, errors = [], []
    monkeypatch.setattr(plugin, 'записать_диагностику', errors.append)

    def notify(title, body):
        sent.append((title, body))
        if mode == 'failure':
            raise TimeoutError()

    printer = Printer(jobs=[record])
    posts = Posts()
    for _ in range(2):
        w = plugin.ФоновыйСклад(папка=lambda: str(data), отправить=posts, получить=printer.get, уведомить=notify)
        w._синхронизация({'ответы': [], 'причины': ['test']})
    assert len(posts.events('СкладИзменён')) == 2
    if mode in ('single', 'disabled'):
        assert not sent
        return
    (title, body), = sent
    assert title == 'Filament Lab' and B_PLA in body and '12.5 г' in body
    assert ('катушка не определена' if mode == 'unassigned' else 'учёт идёт с «Red»') in body
    if mode == 'failure':
        assert any('TimeoutError' in e for e in errors)


def test_windows_notification_passes_text_only_as_data(monkeypatch):
    from types import SimpleNamespace

    calls = []
    fake = SimpleNamespace(run=lambda args, **kw: calls.append((args, kw)), CREATE_NO_WINDOW=123, DEVNULL=-1)
    monkeypatch.setattr(plugin, 'subprocess', fake)
    monkeypatch.setattr(plugin, 'sys', SimpleNamespace(platform='linux'))
    monkeypatch.setenv('SystemRoot', 'system')
    text = 'PETG <x> & "$(test)"'
    plugin._уведомить_windows('Filament Lab', text)
    assert not calls
    plugin.sys.platform = 'win32'
    plugin._уведомить_windows('Filament Lab', text)
    (args, kw), = calls
    assert text not in ' '.join(args) and 'CreateTextNode' in args[-1]
    assert kw['env']['FILAMENT_BODY'] == text and kw['env']['FILAMENT_TITLE'] == 'Filament Lab'
    assert kw['creationflags'] == fake.CREATE_NO_WINDOW and kw['timeout'] == 20 and kw['check']


@pytest.mark.parametrize('state', ['printing', 'in_progress'])
def test_printing_event_checks_every_slot_off_ui_thread(data, state):
    make_stock(data, spools=())
    printer = Printer(jobs=[job('0000F1', [PREFIX + B_PLA, PREFIX + B_PETG], [5, 10], status='in_progress')])
    sent = []
    w = plugin.ФоновыйСклад(папка=lambda: str(data), отправить=Posts(), получить=printer.get,
                            уведомить=lambda title, text: sent.append((threading.current_thread(), text)))
    w.ЗАДЕРЖКА = w.ПЕРЕРЫВ = w.ПРОВЕРОК_ПЕЧАТИ = 0
    for _ in range(2):
        assert plugin.событие_orca('PrintStateChanged', Ctx(msg=state), w) == 'синхронизация'
        assert w.дождаться()
    assert len(sent) == 2 and all(t != threading.current_thread() for t, _ in sent)
    assert B_PLA in sent[0][1] and B_PETG in sent[1][1]


@pytest.mark.parametrize('weight', [None, False, 'unknown', 0])
def test_start_waits_for_metadata_and_survives_temporary_loss(data, weight):
    s = make_stock(data)
    printer = s.принтер()
    p = dict(задача='0000F1', слот=0, файл='part.gcode', катушка=None, пластик=None, ожидаемо_г=weight)
    assert s._уведомления_старта(printer, [p]) == []
    assert not printer['обработанные_старты']
    printer['печатается'] = [p]
    s.сохранить()
    s = stock.Склад(str(data))
    printer = s.принтер()
    ready = dict(p, пластик=B_PETG)
    text, = s._уведомления_старта(printer, [ready])
    assert B_PETG in text and 'катушка не определена' in text
    assert ('≈' in text) == (type(weight) is int)
    assert not s._уведомления_старта(printer, [p])
    assert not s._уведомления_старта(printer, [ready])
    assert not s._уведомления_старта(printer, [])
    assert not printer['обработанные_старты']
    text, = s._уведомления_старта(printer, [dict(p, ожидаемо_г=5)])
    assert 'part.gcode (≈ 5 г)' in text
    assert not s._уведомления_старта(printer, [dict(p, слот=1, ожидаемо_г=5, катушка=s.д['катушки'][0]['id'])])


def test_toast_runs_in_a_separate_daemon_and_logs_errors(monkeypatch):
    from types import SimpleNamespace

    threads, errors = [], []
    logged = threading.Event()

    def slow_sender(title, body):
        threads.append(threading.current_thread())
        raise TimeoutError()

    def log(message):
        errors.append(message)
        logged.set()

    monkeypatch.setattr(plugin, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(plugin, '_уведомить_windows', slow_sender)
    monkeypatch.setattr(plugin, 'записать_диагностику', log)
    plugin._уведомить_в_фоне('Filament Lab', 'test')
    assert logged.wait(2)
    assert threads[0].daemon and threads[0] is not threading.current_thread()
    assert 'TimeoutError' in errors[0]


def test_printing_ticks_share_one_deadline_and_respect_min_interval(monkeypatch):
    clock = [100.0]
    w = plugin.ФоновыйСклад(часы=lambda: clock[0])
    monkeypatch.setattr(w, 'запустить', lambda: True)
    for tick in range(3):
        clock[0] = 100.0 + tick
        plugin.событие_orca('PrintStateChanged', Ctx(msg='printing'), w)
    assert w._синхр['срок'] == 103.0
    clock[0] = 103.0
    assert w._следующее()[0] == 'синхр'
    for tick in range(6):
        clock[0] = 103.0 + tick
        plugin.событие_orca('PrintStateChanged', Ctx(msg='printing'), w)
    assert w._синхр['срок'] == 113.0
    w.синхронизировать('manual', ответ={'id': 1})
    assert w._синхр['срок'] == clock[0]


@pytest.mark.parametrize('enabled', [True, False])
def test_notification_setting_round_trips_as_boolean(data, enabled):
    assert plugin.обработать(dict(действие='настройка', ключ='склад_уведомления', значение=enabled))['ок']
    assert json.loads((data / 'настройки.json').read_text(encoding='utf8'))['склад_уведомления'] is enabled
