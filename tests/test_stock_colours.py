"""Spools of one preset in several colours, the selected printer, and request fields."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import склад as stock  # noqa: E402
from test_stock import B_PETG, B_PLA, PREFIX, Printer, at, job  # noqa: E402

RED, BLUE, DARK_RED = '#D02020', '#2040D0', '#A01818'


def plate(grams, presets, colours=()):
    return {'по_слотам': list(grams), 'всего': round(sum(grams), 2), 'пресеты': list(presets),
            'цвета': list(colours), 'принтер': None}


def stock_with(tmp_path, *spools, printer='moonraker'):
    s = stock.Склад(str(tmp_path), сейчас=lambda: at(10 ** 6))
    for plastic, colour, name in spools:
        s.создать(plastic, цвет=colour, название_цвета=name, дата='2000-01-01')
    if printer == 'moonraker':
        s.задать_принтер(имя='Main', тип='moonraker', адрес='http://printer.test')
    elif printer == 'нет':
        s.задать_принтер(имя='Bench', тип='нет')
    return s


def coloured_job(job_id, names, weights, colours, **kw):
    record = job(job_id, names, weights, **kw)
    record['metadata']['filament_colors'] = list(colours)
    return record


# ── цвета ────────────────────────────────────────────────────────────────────

def test_colours_are_read_and_normalised():
    assert stock.склад_цвета('#ff8800;#00FF00AA;red; 0a0b0c') == ['#FF8800', '#00FF00', None, '#0A0B0C']
    assert stock.склад_цвета('["#123456", "x"]') == ['#123456', None]
    assert stock.склад_цвета(None) == [] and stock.склад_цвета('') == []
    text = ('; filament used [g] = 1.00, 2.00\n; CONFIG_BLOCK_START\n'
            '; filament_colour = #d02020;#2040D0\n; CONFIG_BLOCK_END\n')
    assert stock.склад_разобрать_плиту(text)['цвета'] == [RED, BLUE]
    assert stock.склад_разница_цветов(RED, RED) == 0
    assert stock.склад_разница_цветов(RED, DARK_RED) < 25 < stock.склад_разница_цветов(RED, BLUE)


def test_two_colours_of_one_preset_are_told_apart(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'), (B_PETG, BLUE, 'Blue'))
    red, blue = s.д['катушки']
    job_ = s.записать_задание(plate([10.0, 4.0], [PREFIX + B_PETG] * 2, ['#C82828', '#2848C8']), 'two.gcode',
                              дата=at(0))
    assert [(с['катушка'], с['варианты']) for с in job_['слоты']] == [(red['id'], []), (blue['id'], [])]
    # The printer reports the same colours: grams go to the matching spool.
    printer = Printer(jobs=[coloured_job('000001', [PREFIX + B_PETG, PREFIX + B_PETG], [3.0, 7.0],
                                         [BLUE, RED], filename='other.gcode')])
    s.синхронизировать(получить=printer.get)
    assert sorted((w['катушка'], w['г']) for w in s.д['списания']) == [(red['id'], 7.0), (blue['id'], 3.0)]
    # The plate weight check picks the spool of the first slot's colour.
    weight = s.вес_плиты(plate([12.0], [PREFIX + B_PETG], [BLUE]))
    assert (weight['катушка'], weight['цвет'], weight['варианты']) == (blue['id'], BLUE, [])


def test_no_colour_match_or_two_close_colours_wait_for_a_choice(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'), (B_PETG, DARK_RED, 'Dark red'), (B_PETG, BLUE, 'Blue'),
                   printer='нет')
    red, dark, blue = (к['id'] for к in s.д['катушки'])
    job_ = s.записать_задание(plate([10.0, 5.0], [PREFIX + B_PETG] * 2, ['#A81A1A', '#20C040']), 'a.gcode',
                              дата=at(0))
    slots = s.вид()['ожидают'][0]['слоты']
    assert [(с['катушка'], с['варианты'], с['цвет']) for с in slots[:1]] == [
        (None, [dark, red], '#A81A1A')]           # both reds are close: nearest first
    green = slots[1]                              # no spool is close: all open ones, nearest first
    assert green['катушка'] is None and sorted(green['варианты']) == [red, dark, blue]
    distances = [stock.склад_разница_цветов('#20C040', s.найти(к)['цвет']) for к in green['варианты']]
    assert distances == sorted(distances)
    # Orca's "print finished" does not guess: the job keeps waiting for the panel.
    s.отметить_отправку(момент=at(60))
    assert s.печать_завершена(момент=at(3600)) is None and job_['статус'] == 'ожидает'
    with pytest.raises(stock.ОтказСклада):
        s.подтвердить(job_['id'], катушки={'0': 'k-0099'})
    stock.склад_обработать({'действие': 'задание_подтвердить', 'задание': job_['id'],
                            'катушки': {'0': red, '1': blue}}, str(tmp_path))
    s = stock.Склад(str(tmp_path))
    assert sorted((w['катушка'], w['г']) for w in s.д['списания']) == [(red, 10.0), (blue, 5.0)]


def test_unresolved_printer_slot_lists_the_candidates(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'), (B_PETG, DARK_RED, 'Dark red'))
    printer = Printer(jobs=[coloured_job('000001', PREFIX + B_PETG, [6.0], ['#B01A1A'])])
    s.синхронизировать(получить=printer.get)
    [waiting] = s.вид()['без_катушки']
    assert waiting['код'] == 'несколько_открытых' and waiting['варианты'] == ['k-0002', 'k-0001']
    assert waiting['цвет'] == '#B01A1A'


@pytest.mark.parametrize('task_colour', ['#F4F4F2', '#F4F4F0'])
def test_nearly_exact_light_colour_wins_over_beige_and_clear(tmp_path, task_colour):
    s = stock_with(tmp_path, (B_PETG, '#D8C7A8', 'Beige'), (B_PETG, '#DCE3E8', 'Clear'),
                   (B_PETG, '#F4F4F2', 'White'))
    printer = Printer(jobs=[coloured_job('000001', PREFIX + B_PETG, [78.46], [task_colour])])
    s.синхронизировать(получить=printer.get)
    [written] = s.д['списания']
    assert written['катушка'] == 'k-0003' and written['г'] == 78.46
    assert s.д['задачи_без_катушки'] == []


def test_identical_colours_on_two_spools_still_wait_for_a_choice(tmp_path):
    s = stock_with(tmp_path, (B_PETG, '#F4F4F2', 'White 1'), (B_PETG, '#F4F4F2', 'White 2'))
    result = s.подобрать(B_PETG, '#F4F4F2')
    assert result['катушка'] is None and result['код'] == 'несколько_открытых'


def test_one_open_spool_is_used_whatever_the_colour(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'))
    job_ = s.записать_задание(plate([10.0], [PREFIX + B_PETG], [BLUE]), 'blue.gcode', дата=at(0))
    assert job_['слоты'][0]['катушка'] == 'k-0001' and job_['слоты'][0]['цвет_далеко'] is True
    s.синхронизировать(получить=Printer(jobs=[coloured_job('000001', PREFIX + B_PETG, [9.0], [BLUE],
                                                            filename='blue.gcode')]).get)
    [w] = s.д['списания']
    assert (w['катушка'], w['г'], w['цвет_задачи'], w['цвет_далеко']) == ('k-0001', 9.0, BLUE, True)


def test_plain_user_preset_finds_its_spool_and_colour_still_decides(tmp_path):
    # A calibration preset saved as an ordinary user preset has no Filament Lab prefix.
    s = stock_with(tmp_path, ('My PETG', RED, 'Red'), ('My PETG', BLUE, 'Blue'), ('Other PLA', RED, 'Red'))
    red, blue, other = (к['id'] for к in s.д['катушки'])
    jobs = [coloured_job('000001', ['my petg @0.4 nozzle', 'My PETG'], [4.0, 6.0], [BLUE, RED]),
            coloured_job('000002', PREFIX + 'Other PLA', [2.0], [BLUE]),
            coloured_job('000003', 'Generic PETG @System', [1.0], [RED])]
    s.синхронизировать(получить=Printer(jobs=jobs).get)
    assert sorted((w['задача'], w['слот'], w['катушка']) for w in s.д['списания']) == [
        ('000001', 0, blue), ('000001', 1, red), ('000002', 0, other)]
    [foreign] = s.д['задачи_без_катушки']
    assert foreign['задача'] == '000003' and foreign['код'] == 'не_filament_lab' and 'варианты' not in foreign


def test_spool_view_carries_preset_colour_and_colour_name(tmp_path):
    s = stock_with(tmp_path, (B_PLA, '#ffffff', 'White'), printer=None)
    [spool] = s.вид()['катушки']
    assert (spool['пластик'], spool['цвет'], spool['название_цвета']) == (B_PLA, '#FFFFFF', 'White')


# ── выбранный принтер ────────────────────────────────────────────────────────

def test_new_printer_becomes_active_and_can_be_switched(tmp_path):
    s = stock_with(tmp_path, printer=None)
    folder = str(tmp_path)
    first = stock.склад_обработать({'действие': 'склад_принтер', 'имя': 'Klipper', 'тип': 'moonraker',
                                    'адрес': 'klipper.test'}, folder)
    second = stock.склад_обработать({'действие': 'склад_принтер', 'имя': 'Bench', 'тип': 'нет'}, folder)
    assert [(п['id'], п['активный']) for п in second['склад']['принтеры']] == [('p-1', False), ('p-2', True)]
    with pytest.raises(stock.ОтказСклада) as refused:
        stock.склад_обработать({'действие': 'склад_синхронизировать'}, folder, Printer(jobs=[]).get)
    assert 'Bench' in str(refused.value) and 'без подключения' in str(refused.value)
    picked = stock.склад_обработать({'действие': 'склад_принтер', 'принтер': first['принтер'], 'активный': True},
                                    folder)
    assert [п['активный'] for п in picked['склад']['принтеры']] == [True, False]
    assert stock.Склад(folder).принтер('p-1')['имя'] == 'Klipper'          # selecting does not edit
    synced = stock.склад_обработать({'действие': 'склад_синхронизировать'}, folder,
                                    Printer(jobs=[job('000001', PREFIX + B_PLA, [1.0])]).get)
    assert synced['синхронизация']['принтер'] == 'p-1' and set(synced['синхронизации']) == {'p-1'}
    with pytest.raises(stock.ОтказСклада):
        stock.склад_обработать({'действие': 'склад_принтер', 'принтер': 'p-9', 'активный': True}, folder)


def test_sync_without_printers_is_refused_in_plain_words(tmp_path):
    stock_with(tmp_path, printer=None)
    with pytest.raises(stock.ОтказСклада) as refused:
        stock.склад_обработать({'действие': 'склад_синхронизировать'}, str(tmp_path))
    assert 'ещё не добавлен' in str(refused.value)


def test_migrated_printer_is_active(tmp_path):
    (tmp_path / 'Склад.json').write_text('{"версия": 1, "принтер": "http://old.test"}', encoding='utf-8')
    [printer] = stock.Склад(str(tmp_path)).вид()['принтеры']
    assert printer['id'] == 'p-1' and printer['активный'] is True


# ── поля запросов ────────────────────────────────────────────────────────────

class Message(dict):
    """A page message that remembers which fields the stock read."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.read = set()

    def __getitem__(self, key):
        self.read.add(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self.read.add(key)
        return super().get(key, default)

    def __contains__(self, key):
        self.read.add(key)
        return super().__contains__(key)


def test_no_stock_action_reads_the_bridge_message_id(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'))
    s.записать_задание(plate([5.0], [PREFIX + B_PETG]), 'a.gcode', дата=at(0))
    s.записать_задание(plate([6.0], [PREFIX + B_PLA]), 'b.gcode', дата=at(5000))
    fields = {'катушка': 'k-0001', 'задание': 'o-0001', 'принтер': 'p-1', 'пластик': B_PLA, 'задача': '000001',
              'путь': '.thumbs/a-144x144.png', 'брутто_г': 900, 'остаток_г': 500, 'доля': 0.5,
              'производитель': 'Brand', 'тара_г': 200}
    for action in stock.СКЛАД_ДЕЙСТВИЯ:
        message = Message(fields, действие=action, id=987654)
        try:
            stock.склад_обработать(message, str(tmp_path), Printer(jobs=[]).get)
        except stock.ОтказСклада:
            pass
        assert 'id' not in message.read, action


def test_clear_colour_leader_outside_normal_threshold(tmp_path):
    name = 'eSUN PLA+'
    s = stock_with(tmp_path, (name, '#9E3B33', 'Brick'), (name, '#E5C97B', 'Almond'),
                   (name, '#F2B5A7', 'Peach'))
    assert stock.склад_разница_цветов('#F6A1CF', '#F2B5A7') == pytest.approx(31.71, abs=.01)
    assert s.подобрать(name, '#F6A1CF')['катушка']['название_цвета'] == 'Peach'


@pytest.mark.parametrize('colour,first,second', [
    ('#F6A1CF', '#F2B5A7', '#F3B5A7'),
    ('#F6A1CF', '#BBBBBB', '#000000'),
    ('#BBBBBB', '#F6A1CF', '#000000'),
    ('#FFFFFF', '#F6A1CF', '#000000'),
])
def test_ambiguous_or_neutral_mismatch_needs_manual_choice(tmp_path, colour, first, second):
    s = stock_with(tmp_path, (B_PLA, first, 'A'), (B_PLA, second, 'B'))
    assert s.подобрать(B_PLA, colour)['катушка'] is None


def test_manual_choice_overrides_next_colour_match_only_in_selected_slot(tmp_path):
    s = stock_with(tmp_path, (B_PETG, RED, 'Red'), (B_PETG, BLUE, 'Blue'))
    red, blue = s.д['катушки']
    record = coloured_job('000001', [PREFIX + B_PETG] * 2, [3, 7], [RED, None], status='in_progress')
    printer = Printer(jobs=[record])
    first, second = s.синхронизировать(получить=printer.get)['печатается']
    assert first['катушка'] == red['id'] and second['катушка'] is None
    s.назначить_активной_печати(second['принтер'], second['задача'], 1, blue['id'])
    record = printer.jobs[0]
    record['metadata']['filament_colors'] = [RED, RED]
    result = s.синхронизировать(получить=printer.get)
    assert [p['катушка'] for p in result['печатается']] == [red['id'], blue['id']]
    record.update(status='completed', end_time=record['start_time'] + 600)
    result = s.синхронизировать(получить=printer.get)
    assert [(w['катушка'], w['г']) for w in result['списано']] == [(red['id'], 3), (blue['id'], 7)]
