"""Test texts come from the built-in scales; numbers stay from the user's file."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

if sys.version_info < (3, 10):
    pytest.skip('the OrcaSlicer plugin requires Python 3.10+', allow_module_level=True)
for _module in ('trimesh', 'numpy', 'shapely', 'mapbox_earcut', 'DracoPy', 'scipy'):
    pytest.importorskip(_module)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
import kalibrovka as plugin  # noqa: E402

BUILT_IN = json.loads((Path(plugin.__file__).parent / 'шкалы.json').read_text(encoding='utf-8'))


def find_test(material, key, scales):
    return next(t for t in scales['материалы'][material]['тесты'] if t['ключ'] == key)


def old_user_file():
    """A version 1 data file: chatty texts, own numbers, a material of the user's own."""
    user = copy.deepcopy(BUILT_IN)
    user['версия'] = 1
    user['комментарий'] = 'старый комментарий'
    for test in user['материалы']['PLA']['тесты']:
        test['смотреть'] = 'Найди лучший блок.'
        test['подсказка'] = 'смотри внимательно'
        if 'шаги' in test:
            test['шаги'] = ['в Orca: меню Калибровка → Откат']
    flow = find_test('PLA', 'макс_расход', user)
    flow['параметры'] = {'старт': 6.0, 'шаг_на_мм': 0.6, 'запас': 0.85, 'конец': 30.0}
    flow['границы'] = [2, 40]
    temp = find_test('PLA', 'температура', user)
    temp['параметры']['старт'] = 225
    user['материалы']['PLA']['сушка'] = {'температура': 50, 'часы': 4, 'комментарий': 'моя сушка'}
    user['материалы']['PLA']['тесты'].append({
        'ключ': 'свой', 'порядок': 9, 'ввод': 'прямое', 'режим': 'плита', 'поля': [],
        'параметры': {}, 'вопрос': 'Свой вопрос', 'смотреть': 'Свой текст'})
    user['материалы']['PEEK'] = {
        'комментарий': 'мой материал',
        'тесты': [{'ключ': 'температура', 'порядок': 1, 'ввод': 'прямое', 'режим': 'плита',
                   'поля': ['nozzle_temperature'], 'параметры': {'старт': 400, 'конец': 360, 'шаг': -10},
                   'вопрос': 'Температура, подписанная на лучшем блоке, °C',
                   'смотреть': 'Выбери блок, где мосты ровные.'}]}
    return user


@pytest.fixture
def user_scales(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'шкалы.json').write_text(json.dumps(old_user_file(), ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(plugin, 'ДАННЫЕ', str(data))
    monkeypatch.setattr(plugin, 'DEFAULT_SCALES', copy.deepcopy(BUILT_IN))
    return plugin._шкалы()


def test_built_in_texts_replace_old_ones(user_scales):
    assert user_scales['комментарий'] == BUILT_IN['комментарий']
    for key in ('температура', 'поток', 'pa', 'макс_расход', 'ретракт'):
        merged, built_in = find_test('PLA', key, user_scales), find_test('PLA', key, BUILT_IN)
        for field in plugin.ТЕКСТЫ_ТЕСТА:
            assert merged.get(field) == built_in.get(field), (key, field)
    assert user_scales['материалы']['PLA']['сушка']['комментарий'] == \
        BUILT_IN['материалы']['PLA']['сушка']['комментарий']


def test_user_numbers_are_kept(user_scales):
    flow = find_test('PLA', 'макс_расход', user_scales)
    assert flow['параметры'] == {'старт': 6.0, 'шаг_на_мм': 0.6, 'запас': 0.85, 'конец': 30.0}
    assert flow['границы'] == [2, 40]
    assert find_test('PLA', 'температура', user_scales)['параметры']['старт'] == 225
    assert user_scales['версия'] == 1
    dry = user_scales['материалы']['PLA']['сушка']
    assert (dry['температура'], dry['часы']) == (50, 4)


def test_user_only_material_and_test_keep_their_texts(user_scales):
    own = old_user_file()
    assert user_scales['материалы']['PEEK'] == own['материалы']['PEEK']
    assert find_test('PLA', 'свой', user_scales) == find_test('PLA', 'свой', own)


def test_texts_show_the_user_numbers(user_scales):
    tests = {t['ключ']: t for t in plugin._тесты_катушки(user_scales['материалы']['PLA'], 1)}
    hint = tests['макс_расход']['подсказка']
    assert 'от 6 до 30 мм³/с' in hint and 'на 0.6 мм³/с' in hint and '85%' in hint
    assert '225 °C внизу' in tests['температура']['печатать']
    assert '«Начальная длина отката» 0,2 мм' in tests['ретракт']['шаги'][1]
    for test in tests.values():
        for field in plugin.ТЕКСТЫ_ТЕСТА:
            assert '{' not in json.dumps(test.get(field), ensure_ascii=False), (test['ключ'], field)


def test_old_pa_strip_becomes_a_tower_with_its_texts():
    pla = copy.deepcopy(BUILT_IN['материалы']['PLA'])
    pa = find_test('PLA', 'pa', {'материалы': {'PLA': pla}})
    pa.update(ввод='прямое', режим='мастер', параметры={'старт': 0.0, 'конец': 0.06, 'шаг': 0.002},
              вопрос='PA лучшей полоски', смотреть='Смотри на полоски.')
    tower = next(t for t in plugin._тесты_катушки(pla, 1) if t['ключ'] == 'pa')
    assert tower['ввод'] == 'высота_непрерывно'
    assert tower['вопрос'] == 'Высота с самыми чёткими углами, мм'
    assert '0 у стола, 0.06 на высоте 50 мм' in tower['подсказка']


def test_every_built_in_text_is_filled_and_addresses_the_user_formally():
    informal = re.compile(r'\b(ты|твой|твоим|твоя|твоё|Найди|найди|Смотри|смотри|Выбери|Измерь|'
                          r'измерь|Дай|введи|Введи|пропусти|Суди|Ищи)\b')
    for material, description in BUILT_IN['материалы'].items():
        for test in plugin._тесты_катушки(description, BUILT_IN['версия']):
            text = json.dumps({f: test.get(f) for f in plugin.ТЕКСТЫ_ТЕСТА}, ensure_ascii=False)
            for field in plugin.ТЕКСТЫ_ТЕСТА:
                assert '{' not in json.dumps(test.get(field), ensure_ascii=False), (material, field)
            assert not informal.search(text), (material, test['ключ'], informal.search(text))
            for field in ('печатать', 'вопрос', 'смотреть', 'подсказка'):
                assert test.get(field), (material, test['ключ'], field)
            assert not test['вопрос'].endswith('.')
