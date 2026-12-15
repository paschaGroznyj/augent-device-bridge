"""Playwright: раздел «Разрешения» на реальном UI (dev/serve.py --fake).
python tests/ui_perms.py OUTDIR"""
import json, pathlib, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BAD = []
tmp = pathlib.Path(tempfile.mkdtemp())
home = tmp / 'home'; (home / 'Docs' / 'AuGent').mkdir(parents=True); (home / '.ssh').mkdir()
cfg = tmp / 'cfg' / 'config.json'; cfg.parent.mkdir()
cfg.write_text(json.dumps({'workspace_dir': str(home / 'Work')}))
picks = [str(home / '.ssh'), str(home / 'Docs' / 'AuGent')]

GEO = """()=>{const o=[];const d=document.documentElement;
 if(d.scrollWidth>d.clientWidth+1)o.push('hscroll');
 const sws=[...document.querySelectorAll('#sec-perm .sw')].map(e=>e.getBoundingClientRect());
 for(const r of sws) if(Math.abs(r.right-sws[0].right)>1) o.push('switches misaligned');
 for(const id of ['ex','cm','fl','sc','pt']){
  const sw=document.getElementById(id).getBoundingClientRect(), row=document.getElementById(id).closest('.pr');
  const t=row.querySelector('.pr__t').getBoundingClientRect();
  if(t.right>sw.left-6) o.push(id+' text under switch');
  const card=row.closest('.pc').getBoundingClientRect(), rr=row.getBoundingClientRect();
  if(rr.bottom>card.bottom+0.5) o.push(id+' row overflows card');}
 const p=document.getElementById('ws-p').getBoundingClientRect(), c=document.querySelector('.ws').getBoundingClientRect();
 if(p.right>c.right-8) o.push('path overflows');
 if(document.getElementById('sec-perm').innerText.includes('config.json')) o.push('mentions config.json');
 return o}"""

srv = subprocess.Popen([sys.executable, 'dev/serve.py', '--fake', '--port', '18234', '--config', str(cfg)]
                       + sum((['--pick', x] for x in picks * 2), []),
                       env={**__import__('os').environ, 'HOME': str(home), 'USERPROFILE': str(home)})
try:
    import socket
    for _ in range(100):  # ждём, пока dev-сервер поднимет порт
        try: socket.create_connection(('127.0.0.1', 18234), 0.2).close(); break
        except OSError: time.sleep(0.1)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h in ((860, 1700), (720, 2300)):
            pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=2)
            errs = []
            pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
            pg.on('pageerror', lambda e: errs.append(str(e)))
            tag = str(w)
            def shot(name):
                pg.wait_for_timeout(250)
                pg.screenshot(path=str(OUT / f'{tag}_{name}.png'), full_page=True)
            pg.goto('http://127.0.0.1:18234/'); pg.wait_for_selector('.pill span'); pg.click('#tab-perm')
            pg.wait_for_selector('#ex[aria-checked="false"]')
            if 'только проверять связь' not in pg.inner_text('#ex-d'): BAD.append(tag + ' off summary')
            for s in ('cm', 'fl', 'sc', 'pt'):
                if not pg.is_disabled('#' + s): BAD.append(f'{tag} {s} enabled while master off')
            BAD += [f'{tag} off {x}' for x in pg.evaluate(GEO)]
            shot('1_off')
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="true"]')
            d = pg.inner_text('#ex-d')
            if 'запускать команды в рабочей папке' not in d or 'кроме защищённых' not in d: BAD.append(tag + ' on summary ' + d)
            if 'снимки' in d: BAD.append(tag + ' screen on by default')
            BAD += [f'{tag} on {x}' for x in pg.evaluate(GEO)]
            shot('2_on')
            # команды: везде, кроме защищённых
            pg.click('#cm-scope [data-v="all"]'); pg.wait_for_selector('#cm-scope [data-v="all"][aria-checked="true"]')
            if pg.is_hidden('#cm-w'): BAD.append(tag + ' no warning for cm all')
            if 'в любой папке' not in pg.inner_text('#cm-d'): BAD.append(tag + ' cm-d ' + pg.inner_text('#cm-d'))
            BAD += [f'{tag} cmall {x}' for x in pg.evaluate(GEO)]
            shot('2b_cm_all')
            pg.click('#cm-scope [data-v="workspace"]'); pg.wait_for_selector('#cm-scope [data-v="workspace"][aria-checked="true"]')
            if not pg.is_hidden('#cm-w'): BAD.append(tag + ' warning stays')
            # снимки + курсор, рабочая папка-only
            pg.click('#sc'); pg.wait_for_selector('#sc[aria-checked="true"]')
            pg.click('#pt'); pg.wait_for_selector('#pt[aria-checked="true"]')
            pg.click('#fl-scope [data-v="workspace"]'); pg.wait_for_selector('#fl-scope [data-v="workspace"][aria-checked="true"]')
            d = pg.inner_text('#ex-d')
            for need in ('файлы только в рабочей папке', 'снимки экрана', 'управлять мышью и клавиатурой'):
                if need not in d: BAD.append(f'{tag} summary missing {need}')
            c = json.loads(cfg.read_text())
            if (c.get('files_scope'), c.get('screen_enabled'), c.get('pointer_enabled')) != ('workspace', True, True):
                BAD.append(tag + ' cfg ' + str(c))
            # выбор папки: сначала защищённая (ошибка), потом нормальная
            pg.click('#ws-pick'); pg.wait_for_selector('#ws-err:not([hidden])')
            if 'защищённ' not in pg.inner_text('#ws-err'): BAD.append(tag + ' no protected error')
            shot('3_err')
            pg.click('#ws-pick'); pg.wait_for_selector('#ws-err[hidden]', state='attached')
            pg.wait_for_function("document.getElementById('ws-p').textContent.endsWith('AuGent')")
            if json.loads(cfg.read_text())['workspace_dir'] != str((home / 'Docs' / 'AuGent').resolve()): BAD.append(tag + ' ws not saved')
            pg.click('#prot summary'); pg.wait_for_selector('#prot[open]')
            if pg.locator('#prot-l li').count() < 3: BAD.append(tag + ' protected list short')
            if not any('.ssh' in x for x in pg.locator('#prot-l li').all_inner_texts()): BAD.append(tag + ' .ssh not listed')
            BAD += [f'{tag} full {x}' for x in pg.evaluate(GEO)]
            shot('4_full')
            # выключение общего доступа гасит все права, но настройки сохраняются
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="false"]')
            if pg.get_attribute('#sc', 'aria-checked') != 'false': BAD.append(tag + ' sc stays on')
            if json.loads(cfg.read_text()).get('screen_enabled') is not True: BAD.append(tag + ' screen cfg lost')
            # вернуть по умолчанию для второго прогона
            pg.click('#ex'); pg.click('#sc'); pg.click('#pt'); pg.click('#fl-scope [data-v="all"]')
            pg.wait_for_selector('#fl-scope [data-v="all"][aria-checked="true"]'); pg.click('#ex')
            pg.wait_for_selector('#ex[aria-checked="false"]')
            BAD += [f'{tag} console {e}' for e in errs]
            pg.close()
        b.close()
finally:
    srv.terminate()
print('BAD', BAD)
