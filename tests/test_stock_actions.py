"""The stock actions as the panel sends them, through the plugin's own entry point."""
import sys
from pathlib import Path

import pytest

# Same gate as the other plugin tests: the plugin needs Python 3.10+ and its mesh libraries.
if sys.version_info < (3, 10):
    pytest.skip('the OrcaSlicer plugin requires Python 3.10+', allow_module_level=True)
for _module in ('trimesh', 'numpy', 'shapely', 'mapbox_earcut', 'DracoPy', 'scipy'):
    pytest.importorskip(_module)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
import build  # noqa: E402
import kalibrovka as plugin  # noqa: E402


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, 'ДАННЫЕ', str(tmp_path))
    return tmp_path


def send(**message):
    return plugin.handle(dict(message, id=1))


def test_stock_actions_end_to_end(data):
    empty = send(действие='склад')
    assert empty['ок'] and empty['склад']['катушки'] == [] and empty['id'] == 1

    added = send(действие='катушка_добавить', пластик='Example PETG', цвет='#ff0000', название_цвета='красный')
    assert added['ок'] and added['катушка'] == 'k-0001' and added['пустая_бобина'] is None
    spool = added['склад']['катушки'][0]
    assert spool['состояние'] == 'открыта' and spool['остаток_г'] == 1000.0 and spool['цвет'] == '#FF0000'

    weighed = send(действие='катушка_взвесить', катушка='k-0001', брутто_г=900, тара_г=150)
    assert weighed['склад']['катушки'][0]['остаток_г'] == 750.0

    onboarding = send(действие='катушка_добавить', пластик='Example PLA', учёт='взвесить', брутто_г=600, тара_г=150)
    assert onboarding['склад']['катушки'][1]['остаток_г'] == 450.0

    edited = send(действие='катушка_изменить', катушка='k-0001', цена=1290, заметка='№2')
    assert edited['склад']['катушки'][0]['цена'] == 1290.0
    assert send(действие='катушка_остаток', катушка='k-0001', остаток_г=700)['склад']['катушки'][0]['остаток_г'] == 700.0
    assert send(действие='катушка_не_учитывать', катушка='k-0002')['склад']['катушки'][1]['остаток_г'] is None
    done = send(действие='катушка_закончилась', катушка='k-0001', пустая_г=155)
    assert done['склад']['катушки'][0]['состояние'] == 'закончилась'
    assert send(действие='тара_задать', производитель='Example', тара_г=140)['склад']['тары']['Example'] == 140.0


def test_stock_errors_come_back_as_messages(data):
    for message in ({'действие': 'катушка_взвесить', 'катушка': 'k-0009', 'брутто_г': 800},
                    {'действие': 'катушка_добавить', 'пластик': ''},
                    {'действие': 'катушка_назначить', 'задача': '0000AA', 'катушка': 'k-0001'},
                    {'действие': 'катушка_взвесить'}):
        reply = send(**message)
        assert reply['ок'] is False and reply['ошибка'] and 'след' not in reply


def test_sync_action_reports_an_unreachable_printer_without_failing(data):
    send(действие='катушка_добавить', пластик='Example PETG')
    reply = send(действие='склад_синхронизировать', адрес='http://127.0.0.1:9')
    assert reply['ок'] is True
    assert reply['синхронизация']['в_сети'] is False and reply['синхронизация']['причина']
    assert reply['склад']['катушки'][0]['остаток_г'] == 1000.0
    missing = send(действие='склад_синхронизировать')
    assert missing['ок'] is False and 'адрес' in missing['ошибка']


def test_stock_module_is_inlined_into_the_built_plugin(tmp_path):
    out = tmp_path / 'kalibrovka.py'
    build.build(out)
    source = out.read_text(encoding='utf-8')
    assert 'class Склад:' in source and 'from склад import' not in source
    compile(source, str(out), 'exec')
