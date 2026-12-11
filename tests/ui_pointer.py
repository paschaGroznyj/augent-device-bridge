"""Playwright: переключатель «Управление курсором» на реальном UI (dev/serve.py --fake).
python tests/ui_pointer.py OUTDIR"""
import json, pathlib, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BAD = []


def server(port, mode):
    cfg = pathlib.Path(tempfile.mkdtemp()) / 'config.json'
    cfg.write_text(json.dumps({'mode': mode}))
    return cfg, subprocess.Popen([sys.executable, 'dev/serve.py', '--fake', '--port', str(port), '--config', str(cfg)])


GEO = """()=>{const o=[];const d=document.documentElement;
 if(d.scrollWidth>d.clientWidth+1)o.push('hscroll');
 const sw=document.getElementById('pt').getBoundingClientRect(), box=document.getElementById('pt-box').getBoundingClientRect();
 const card=document.querySelector('.card--exec').getBoundingClientRect();
 if(Math.abs(sw.right-(box.right-16))>1)o.push('switch not right '+(box.right-sw.right));
 if(box.bottom>card.bottom+0.5)o.push('row overflows card '+(box.bottom-card.bottom));
 const ex=document.getElementById('ex').getBoundingClientRect();
 if(Math.abs(ex.right-sw.right)>1)o.push('switches misaligned');
 const d1=document.getElementById('pt-d').getBoundingClientRect();
 if(d1.right>sw.left-6)o.push('desc under switch');
 return o}"""

procs = []
try:
    cfg_full, s1 = server(18232, 'full'); procs.append(s1)
    _, s2 = server(18233, 'workspace'); procs.append(s2)
    time.sleep(1.5)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h in ((860, 780), (720, 640)):
            pg = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, bypass_csp=True).new_page()
            errs = []
            pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
            pg.on('pageerror', lambda e: errs.append(str(e)))
            tag = str(w)
            # режим workspace: переключатель неактивен и объясняет почему
            pg.goto('http://127.0.0.1:18233/'); pg.wait_for_selector('.pill span'); pg.click('#tab-perm'); pg.wait_for_timeout(250)
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="true"]')
            if not pg.is_disabled('#pt'): BAD.append(tag + ' pt enabled in workspace mode')
            if 'полный доступ' not in pg.inner_text('#pt-d'): BAD.append(tag + ' no full-mode hint')
            pg.wait_for_timeout(250)
            pg.screenshot(path=str(OUT / f'{tag}_ws.png'), full_page=True)
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="false"]')
            # режим full
            pg.goto('http://127.0.0.1:18232/'); pg.wait_for_selector('.pill span')
            pg.wait_for_function("document.getElementById('url').value.length>0")
            pg.click('#tab-perm'); pg.wait_for_timeout(250)
            if not pg.is_disabled('#pt') or 'Команды агента' not in pg.inner_text('#pt-d'):
                BAD.append(tag + ' pt should wait for exec')
            BAD += [f'{tag} idle {x}' for x in pg.evaluate(GEO)]
            pg.screenshot(path=str(OUT / f'{tag}_1_idle.png'), full_page=True)
            pg.click('#tab-conn'); pg.fill('#tok', 'goodtoken-' + 'x' * 20); pg.click('#go')
            pg.wait_for_selector('.pill[data-s="online"]', timeout=4000)
            pg.click('#tab-perm'); pg.wait_for_timeout(250)
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="true"]')
            if pg.is_disabled('#pt') or 'Выключено' not in pg.inner_text('#pt-d'): BAD.append(tag + ' pt off state')
            pg.click('#pt'); pg.wait_for_selector('#pt[aria-checked="true"]', timeout=2000)
            pg.wait_for_selector('#pt-box.is-live', timeout=2000)
            if 'Агент двигает мышь' not in pg.inner_text('#pt-d'): BAD.append(tag + ' live text')
            if not pg.is_visible('#nav-live'): BAD.append(tag + ' nav live dot')
            pg.wait_for_timeout(300)
            BAD += [f'{tag} live {x}' for x in pg.evaluate(GEO)]
            pg.screenshot(path=str(OUT / f'{tag}_2_live.png'), full_page=True)
            pg.wait_for_selector('#pt-box:not(.is-live)', timeout=5000)
            if 'Разрешено' not in pg.inner_text('#pt-d'): BAD.append(tag + ' on text')
            log = pg.evaluate("document.getElementById('log').textContent")
            for need in ('Агент управляет курсором', 'Агент закончил управлять курсором', 'Управление курсором разрешено'):
                if need not in log: BAD.append(f'{tag} log missing {need}')
            pg.screenshot(path=str(OUT / f'{tag}_3_on.png'), full_page=True)
            # выключили команды: курсор гаснет, но его настройка сохраняется
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="false"]')
            if pg.get_attribute('#pt', 'aria-checked') != 'false' or not pg.is_disabled('#pt'): BAD.append(tag + ' pt after exec off')
            if json.loads(cfg_full.read_text()).get('pointer_enabled') is not True: BAD.append(tag + ' pointer cfg not kept')
            pg.click('#ex'); pg.wait_for_selector('#pt[aria-checked="true"]')
            pg.click('#pt'); pg.wait_for_selector('#pt[aria-checked="false"]')
            if json.loads(cfg_full.read_text()).get('pointer_enabled') is not False: BAD.append(tag + ' pointer cfg off')
            pg.click('#ex'); pg.click('#tab-conn'); pg.click('#go'); pg.wait_for_selector('.pill[data-s="stopped"]', timeout=4000)
            BAD += [f'{tag} console {e}' for e in errs]
            pg.context.close()
        b.close()
finally:
    for s in procs: s.terminate()
print('BAD', BAD)
