"""Exercise the stock page helpers without Orca or a browser."""
import sys
import shutil
import subprocess
from pathlib import Path

import pytest


def test_stock_page():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js required for stock page checks')
    page = (Path(__file__).resolve().parents[1] / 'plugin' / 'страница.html').read_text(encoding='utf8')
    script = page.split('<script>')[-1].split('</script>')[0]
    assert '${spoolLines(k)}' in script and '${spoolLines(k,true)}' in script
    assert 'id="scUse"' in script and 'id="scCopy"' in script
    button = script.split('class="stock-hex-btn" id="scCopy"', 1)[1].split('</button>', 1)[0]
    assert '${hexLabel(k.цвет)}' in button and 'title="Скопировать HEX"' in button
    assert '<svg aria-hidden="true"' in button
    assert 'id="prNotify">Уведомления Windows при старте печати' in script
    assert "ключ:'склад_уведомления',значение:enabled" in script
    helpers = ''.join(script[script.index(start):script.index(end)] for start, end in [
        ('function spoolLines(', 'function renderGrid('),
        ('function stockHex(', 'function renderJobs('),
        ('async function copyStockHex(', 'function sheetSpool('),
    ])
    check = r"""
const assert=require('node:assert/strict');
const S={},calibFor=()=>null,esc=String,gram=n=>n+' г',fileName=String;
const k={id:'a',пластик:'PLA',название_цвета:'Peach',состояние:'запас',цвет:'#f2b5a7'};
for(const compact of [false,true]){
  assert.match(spoolLines(k,compact),/Peach.*В запасе.*Не откалибрована/);
  assert.match(spoolLines({...k,состояние:'открыта',ожидаемо_г:15},compact),/Peach.*Печатается/);
}
let sheet={id:k.id}, feedback={}, select, btn, change, cancel;
const dropEnhance=()=>{}, el={appendChild(){},querySelectorAll:()=>{
  select=el.innerHTML.includes('<select')?{}:null;btn={};change={};cancel={};
  const elements={select,'[data-bind]':btn,'[data-change]':change,'[data-cancel]':cancel};
  return [{querySelector:name=>elements[name]}];
}};
const copyBtn={}, $=id=>id==='scFeedback'?feedback:id==='scCopy'?copyBtn:el;
const p={принтер:'p1',файл:'part.gcode',пластик:'PLA',слот:0,цвет:'#f6a1cf',ожидаемо_г:15};
const W={принтеры:[{id:'p1',имя:'Printer'}],печатается:[p],катушки:[{id:'b',пластик:'ABS',состояние:'открыта'},k,
  {...k,id:'c',состояние:'открыта'}]};
const samePlastic=(a,b)=>a===b,gramText=()=>({t:'100 г'});
renderActive();
assert.match(el.innerHTML,/part.gcode.*[\s\S]*#F6A1CF[\s\S]*15 г[\s\S]*value="c".*value="b"[\s\S]*Привязать/);
assert(!el.innerHTML.includes('value="a"'));
assert.match(el.innerHTML,/<h2 class="warn">Сейчас печатается/);
assert.match(el.innerHTML,/active-job warn[\s\S]*Printer[\s\S]*Катушка не выбрана/);
select.value='c';select.onchange();renderActive();
assert.equal(select.value,'c');assert.equal(btn.disabled,false);
p.слот=1;renderActive();assert.equal(select.value,'');assert(btn.disabled);
select.value='b';select.onchange();W.катушки[0].состояние='запас';renderActive();
assert.equal(select.value,'');assert(btn.disabled);
select.value='c';select.onchange();p.катушка='c';renderActive();
assert(!el.hidden);assert.equal(activePick.size,0);
assert.match(el.innerHTML,/active-spool.*#F2B5A7.*Peach[\s\S]*active-actions.*15 г.*Сменить катушку/);
assert.equal(el.innerHTML.split('PLA').length,2);
assert(!el.innerHTML.includes('active-job warn'));
const savedRows=el.querySelectorAll;
el.querySelectorAll=()=>[];
W.печатается.push({...p,слот:2,катушка:null});renderActive();
assert.match(el.innerHTML,/<h2 class="warn">/);
assert.equal((el.innerHTML.match(/class="active-job warn"/g)||[]).length,1);
assert.equal((el.innerHTML.match(/class="active-job"/g)||[]).length,1);
W.печатается.pop();el.querySelectorAll=savedRows;
p.пластик='PETG';renderActive();assert.match(el.innerHTML,/Peach, PLA/);
p.пластик='PLA';renderActive();
W.катушки[0].состояние='открыта';change.onclick();
assert(!el.innerHTML.includes('value="c"'));assert.match(el.innerHTML,/Сохранить.*Отмена/);
select.value='b';select.onchange();renderActive();
assert.equal(select.value,'b');assert.equal(btn.disabled,false);
cancel.onclick();assert.equal(activeEdit.size,0);assert.equal(activePick.size,0);
change.onclick();assert.equal(select.value,'');
const field={style:{},focus(){},select(){},remove(){this.removed=true}};
const document={createElement:()=>field,execCommand:cmd=>cmd==='copy'};
const navigator={clipboard:{writeText:async()=>{throw Error()}}};
let send, setTimeout, stockDo;
(async()=>{
  select.value='b';select.onchange();
  stockDo=async(action,data)=>{
    assert.equal(action,'склад_привязать_печать');assert.equal(data.катушка,'b');
    p.катушка='b';renderActive();return {ок:true};
  };
  await btn.onclick();assert.equal(activeEdit.size,0);assert.equal(activePick.size,0);
  change.onclick();W.печатается=[];renderActive();assert(el.hidden);assert.equal(activeEdit.size,0);
  W.печатается=[p];p.катушка=null;renderActive();assert.match(el.innerHTML,/Катушка не выбрана/);
  select.value='c';select.onchange();
  stockDo=async()=>null;await btn.onclick();renderActive();assert.equal(select.value,'c');
  stockDo=async()=>({ок:true});await btn.onclick();assert.equal(activePick.size,0);
  assert(await copyStockHex(stockHex(k.цвет)));
  assert.equal(field.value,'#F2B5A7');assert(field.removed);
  let copied;
  navigator.clipboard.writeText=async value=>{copied=value};
  let expire, calls=[], success=true;
  setTimeout=fn=>{expire=fn;return 0};
  send=async(action,data)=>{
    calls.push([action,data]);return {ок:true,скопировано:success};
  };
  bindSpoolColour(k);
  await copyBtn.onclick();
  assert.deepEqual(calls,[['склад_скопировать',{текст:'#F2B5A7'}]]);
  assert.equal(feedback.textContent,'Скопировано #F2B5A7');
  assert.equal(copied,undefined);
  calls=[];
  const pending=el.onclick();
  feedback={};bindSpoolColour(k);
  await pending;
  assert.deepEqual(calls,[['склад_выбрать_в_orca',{катушка:k.id}]]);
  assert.equal(copied,undefined);
  assert.match(feedback.textContent,/1-м слоте.*#F2B5A7/);
  feedback={};bindSpoolColour(k);
  assert.match(feedback.textContent,/1-м слоте.*#F2B5A7/);
  expire();assert.equal(feedback.textContent,'');
  success=false;calls=[];
  await el.onclick();
  assert.deepEqual(calls.map(c=>c[0]),['склад_выбрать_в_orca','склад_скопировать']);
  assert.equal(copied,'#F2B5A7');
  const late=el.onclick();
  sheet={id:'other'};feedback={};bindSpoolColour({...k,id:'other'});
  await late;assert.equal(feedback.textContent,'');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run([node, '--check'], input=script, encoding='utf8', check=True)
    subprocess.run([node], input=helpers + check, encoding='utf8', check=True)


@pytest.fixture
def backend(tmp_path, monkeypatch):
    if sys.version_info < (3, 10):
        pytest.skip('OrcaSlicer requires Python 3.10+')
    for module in ('trimesh', 'numpy', 'shapely', 'mapbox_earcut', 'DracoPy', 'scipy'):
        pytest.importorskip(module)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'plugin'))
    import kalibrovka as plugin

    monkeypatch.setattr(plugin, 'ДАННЫЕ', str(tmp_path))
    monkeypatch.setattr(plugin, '_БУФЕР_ОБМЕНА', lambda text: pytest.fail('Unexpected copy'))
    return plugin


def test_copy_action(backend, monkeypatch):
    def copy(text):
        return backend.обработать(dict(действие='склад_скопировать', текст=text))

    for invalid in (None, 1, '', '   ', 'a\0b', 'x' * 65):
        assert not copy(invalid)['ок']
    calls = []
    monkeypatch.setattr(backend, '_БУФЕР_ОБМЕНА', lambda text: calls.append(text) or True)
    result = copy('#F2B5A7')
    assert result['ок'] and result['скопировано'] is True
    assert calls == ['#F2B5A7']
    monkeypatch.setattr(backend, '_БУФЕР_ОБМЕНА', lambda text: False)
    result = copy('x' * 64)
    assert result['ок'] and result['скопировано'] is False


def test_use_copies_after_selection(backend, monkeypatch):
    spool = backend.Склад(backend.ДАННЫЕ).создать('PLA', цвет='#f2b5a7')
    message = dict(действие='склад_выбрать_в_orca', катушка=spool['id'])
    calls = []
    monkeypatch.setattr(backend, '_БУФЕР_ОБМЕНА', lambda text: calls.append(text) or True)
    monkeypatch.setattr(backend, 'orca', None)
    assert not backend.обработать(message)['ок'] and not calls
    monkeypatch.setattr(backend, 'orca', object())
    monkeypatch.setattr(backend, '_выбрать_катушку', calls.append)
    result = backend.обработать(message)
    assert result['ок'] and result['скопировано'] is True
    assert calls == ['PLA', '#F2B5A7']


@pytest.mark.parametrize('stage', ['busy', 'lock', 'empty', 'publish', 'success'])
def test_win32_clipboard_ownership(backend, monkeypatch, stage):
    import ctypes as ct
    from ctypes import wintypes as wt
    from types import SimpleNamespace
    from unittest.mock import Mock

    user, kernel, move = Mock(), Mock(), Mock()
    monkeypatch.setattr(backend, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(backend, 'time', SimpleNamespace(sleep=Mock()))
    monkeypatch.setattr(ct, 'WinDLL', {'user32': user, 'kernel32': kernel}.__getitem__, raising=False)
    monkeypatch.setattr(ct, 'memmove', move)
    hwnd, handle, addr = (2**40 + i for i in range(3))
    user.CreateWindowExW.return_value = hwnd
    kernel.GlobalAlloc.return_value = handle
    kernel.GlobalLock.return_value = 0 if stage == 'lock' else addr
    user.OpenClipboard.side_effect = [False] * 4 if stage == 'busy' else [False, True]
    user.EmptyClipboard.return_value = stage != 'empty'
    user.SetClipboardData.return_value = 0 if stage == 'publish' else handle
    value = 'Цвет #F2B5A7'
    assert backend._скопировать_в_буфер_windows(value) is (stage == 'success')
    assert kernel.GlobalAlloc.argtypes == (wt.UINT, ct.c_size_t)
    assert kernel.GlobalAlloc.restype is kernel.GlobalLock.restype is ct.c_void_p
    assert user.SetClipboardData.argtypes == (wt.UINT, ct.c_void_p)
    user.DestroyWindow.assert_called_once_with(hwnd)
    if stage == 'success':
        kernel.GlobalFree.assert_not_called()
    else:
        kernel.GlobalFree.assert_called_once_with(handle)
    if stage != 'lock':
        raw = value.encode('utf-16-le') + b'\0\0'
        kernel.GlobalAlloc.assert_called_once_with(2, len(raw))
        move.assert_called_once_with(addr, raw, len(raw))
        kernel.GlobalUnlock.assert_called_once_with(handle)
        user.OpenClipboard.assert_called_with(hwnd)
        assert user.OpenClipboard.call_count == (4 if stage == 'busy' else 2)
    assert user.CloseClipboard.call_count == int(stage not in ('busy', 'lock'))
    if stage in ('publish', 'success'):
        user.SetClipboardData.assert_called_once_with(13, handle)
    else:
        user.SetClipboardData.assert_not_called()
