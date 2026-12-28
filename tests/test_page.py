"""The panel page: build markers, the inlined spool drawing and the stock actions it sends."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1] / 'plugin'
sys.path.insert(0, str(PLUGIN))
import build  # noqa: E402
import склад as stock  # noqa: E402

SOURCE = (PLUGIN / 'страница.html').read_text(encoding='utf-8')
# Actions handled by the Orca bridge or agreed with stock-auto.
CONTRACT_ACTIONS = {'склад_скопировать', 'склад_выбрать_в_orca', 'склад_миниатюра', 'задание_подтвердить', 'задание_отменить'}


@pytest.fixture(scope='module')
def page():
    return build.page_html()


def scripts(html):
    return re.findall(r'<script>(.*?)</script>', html, re.S)


def test_every_page_marker_is_replaced(page):
    assert not re.search(r'@@[^@\s]+@@', page)
    assert '<svg' in page.split('id="title"')[0]  # the header logo


def test_spool_drawing_is_inlined_before_the_panel_script(page):
    spool, panel = scripts(page)
    assert 'FilamentSpool' in spool and 'function drawSpool' in spool and 'function updateSpoolFill' in spool
    assert 'window.FilamentSpool' in panel


def test_a_missing_or_doubled_marker_stops_the_build(tmp_path, monkeypatch):
    for broken in (SOURCE.replace('/* @@КАТУШКА_SVG@@ */', ''),
                   SOURCE.replace('/* @@КАТУШКА_SVG@@ */', '/* @@КАТУШКА_SVG@@ */ /* @@КАТУШКА_SVG@@ */')):
        (tmp_path / 'страница.html').write_text(broken, encoding='utf-8')
        for name in ('icon.svg', 'катушка_svg.js'):
            shutil.copy(PLUGIN / name, tmp_path / name)
        monkeypatch.setattr(build, 'ROOT', tmp_path)
        with pytest.raises(ValueError, match='КАТУШКА_SVG'):
            build.page_html()


def test_built_plugin_carries_the_page_with_the_spool_code(tmp_path):
    out = tmp_path / 'kalibrovka.py'
    build.build(out)
    text = out.read_text(encoding='utf-8')
    assert 'drawSpool' in text and '@@КАТУШКА_SVG@@' not in text and 'PAGE = "@@PAGE@@"' not in text


def test_stock_actions_sent_by_the_page_exist():
    sent = set(re.findall(r"""(?:send|stockDo)\('([^']+)'""", SOURCE))
    stock_sent = {a for a in sent if a.startswith(('склад', 'катушка_', 'задача_', 'задание_', 'тара_'))}
    assert stock_sent, 'the page sends no stock actions'
    unknown = stock_sent - set(stock.СКЛАД_ДЕЙСТВИЯ) - CONTRACT_ACTIONS
    assert not unknown, unknown


def test_no_request_field_named_id():
    """`id` carries the request number the reply is matched by; a payload field with that name
    would make the page wait for an answer that never comes."""
    assert not re.search(r"""(?:send|stockDo)\('[^']+',\s*\{\s*id\s*:""", SOURCE)
    assert 'Object.assign({},extra||{},{id,действие})' in SOURCE


def test_page_handles_the_stock_events():
    assert "'СкладИзменён'" in SOURCE and "'ВесПлиты'" in SOURCE


@pytest.mark.skipif(not shutil.which('node'), reason='node is not installed')
def test_page_scripts_parse(page, tmp_path):
    for i, code in enumerate(scripts(page)):
        path = tmp_path / 'script{}.js'.format(i)
        path.write_text(code, encoding='utf-8')
        result = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not shutil.which('node'), reason='node is not installed')
def test_spool_drawing_runs(tmp_path):
    probe = tmp_path / 'probe.js'
    probe.write_text(
        "const s=require(process.argv[2]);"
        "const a=s.drawSpool({name:'Brand PETG',colors:['#FF0000'],fill:0.4,size:96});"
        "const b=s.drawSpool({name:'Brand PLA',fill:0,size:32,state:'finished'});"
        "if(!a.startsWith('<svg')||!a.includes('data-fill=\"0.4\"')||!b.includes('width=\"32\"'))process.exit(1);",
        encoding='utf-8')
    result = subprocess.run(['node', str(probe), str(PLUGIN / 'катушка_svg.js')], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_copy_follows_the_design_rules():
    visible = re.sub(r'<script>.*?</script>|<style>.*?</style>', '', SOURCE, flags=re.S)
    panel = scripts(SOURCE)[-1]
    # Strings in the panel script: text in quotes and template literals.
    strings = ' '.join(a or b for a, b in re.findall(r"'([^'\n]*)'|`([^`]*)`", panel, re.S))
    for text in (visible, strings):
        assert '·' not in text
        assert not re.search(r'\b(удобно|легко|мощн\w*|умн(ый|ая|ое)|просто|магия|бесшовно|всего лишь)\b', text, re.I)
        assert not re.search(r'[А-Яа-яё]!(\s|$|<)', text)
        assert not re.search(r'\b\d+,\d+\s*г\b', text)  # numbers use a decimal point


def test_plastic_names_match_one_way():
    """A stock spool links to its calibration preset by name; every comparison goes through
    samePlastic, which folds case and file-name characters like followOrcaSpool does."""
    assert not re.search(r'lower\([^)]*\.(пластик|имя)\)===lower', SOURCE)


@pytest.mark.skipif(not shutil.which('node'), reason='node is not installed')
def test_plastic_key_follows_the_stock_rule(tmp_path):
    """Same rule as склад.py: no «(…3mf)» plate tail, no « @0.6 nozzle» variant, no case,
    characters not allowed in file names count as «_»."""
    line = next(l for l in SOURCE.splitlines() if l.startswith('const plasticKey='))
    probe = tmp_path / 'key.js'
    probe.write_text(
        "const lower=s=>String(s||'').toLowerCase();" + line +
        "const same=(a,b)=>plasticKey(a)===plasticKey(b);"
        "const ok=[['Brand PETG','brand petg'],['Brand PETG @0.6 nozzle','Brand PETG'],"
        "['Brand PETG(1_245.3mf)','Brand PETG'],['A/B PLA','A_B PLA'],[' Brand PLA ','Brand PLA']]"
        ".every(([a,b])=>same(a,b))&&!same('Brand PLA','Brand PLA+');"
        "process.exit(ok?0:1);", encoding='utf-8')
    result = subprocess.run(['node', str(probe)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_material_pills_are_gone():
    assert 'material-badge' not in SOURCE and 'materialBadge' not in SOURCE
    assert "presetSpool(k,40,'list')" in SOURCE and "id=\"heroPic\"" in SOURCE


def test_colours_in_stock_show_as_dots_under_the_preset():
    """Option A: material, then one dot per colour in stock; one colour by name, none as
    «нет на складе», more than five as five dots and «+N». Same line in the list and the header."""
    assert "'<small>нет на складе</small>'" in SOURCE and 'list.slice(0,5)' in SOURCE
    assert '${colourLine(k)}' in SOURCE and "$('heroMat').innerHTML=colourLine(c)" in SOURCE
    assert '--dot-ring:inset 0 0 0 1px var(--control)' in SOURCE
    assert re.search(r'\.cdot\{[^}]*box-shadow:var\(--dot-ring\)', SOURCE)
