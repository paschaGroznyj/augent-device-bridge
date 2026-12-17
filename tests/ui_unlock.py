"""Playwright: открытие защищённых папок/программ (dev/serve.py --fake).
python tests/ui_unlock.py OUTDIR"""
import json, os, pathlib, socket, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BAD = []
tmp = pathlib.Path(tempfile.mkdtemp())
home = tmp / 'home'; (home / '.ssh').mkdir(parents=True); (home / 'Work').mkdir()
gpg = home / '.gnupg'; gpg.mkdir()
docker = home / '.docker'; (docker / 'cli-plugins').mkdir(parents=True)
(docker / 'cli-plugins' / 'docker-compose').write_text('x')
cfg = tmp / 'cfg' / 'config.json'; cfg.parent.mkdir()
cfg.write_text(json.dumps({'workspace_dir': str(home / 'Work'), 'exec_enabled': True}))
# 1-я кнопка «Открыть программу…» → файл внутри .docker; 2-я «Открыть папку…» → свой конфиг (отказ)
picks = [str(docker / 'cli-plugins' / 'docker-compose'), str(cfg.parent)]
GEO = """()=>{const o=[];const d=document.documentElement;
 if(d.scrollWidth>d.clientWidth+1)o.push('hscroll');
 for(const li of document.querySelectorAll('#prot-l li, #unl-l li')){const r=li.getBoundingClientRect();
  const b=li.querySelector('.prot__b,.prot__fix'); if(!b) continue; const q=b.getBoundingClientRect();
  if(q.right>r.right+0.5) o.push('btn overflows '+li.innerText.slice(0,40));
  const p=li.querySelector('.prot__p').getBoundingClientRect(); if(p.right>q.left) o.push('path under btn');}
 const card=document.querySelector('.unl').closest('.pc').getBoundingClientRect();
 for(const b of document.querySelectorAll('.unl__btns .btn')){if(b.getBoundingClientRect().right>card.right) o.push('unl btn overflow')}
 return o}"""
port = 18236
srv = subprocess.Popen([sys.executable, 'dev/serve.py', '--fake', '--port', str(port), '--config', str(cfg)]
                       + sum((['--pick', x] for x in picks * 3), []),
                       env={**os.environ, 'HOME': str(home), 'USERPROFILE': str(home)})
try:
    for _ in range(100):
        try: socket.create_connection(('127.0.0.1', port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for theme in ('dark', 'light'):
            for w, h in ((860, 1900), (420, 2600)):
                pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=2, color_scheme=theme)
                errs = []
                pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
                pg.on('pageerror', lambda e: errs.append(str(e)))
                tag = f'{theme}_{w}'
                if theme == 'light' or w != 860:
                    picks_left = None
                pg.goto(f'http://127.0.0.1:{port}/'); pg.wait_for_selector('.pill span'); pg.click('#tab-perm')
                pg.wait_for_selector('#prot-l li', state='attached')
                pg.click('#prot summary'); pg.wait_for_timeout(200)
                n0 = pg.inner_text('#prot-n')
                # встроенная папка .gnupg → «Открыть»
                li = pg.locator('#prot-l li', has_text='.gnupg')
                if li.count():
                    if 'is-open' not in (li.get_attribute('class') or ''):
                        li.hover(); li.locator('.prot__b').click(); pg.wait_for_timeout(500)
                    if 'is-open' not in (li.get_attribute('class') or ''): BAD.append(tag + ' gnupg not opened')
                    if 'Вы открыли' not in pg.inner_text('#prot-n'): BAD.append(tag + ' no opened count')
                # своя папка — без кнопки, с замком
                own = pg.locator('#prot-l li', has_text=str(cfg.parent))
                if own.count() and own.locator('.prot__b').count(): BAD.append(tag + ' config unlockable in UI')
                if w == 860 and theme == 'dark':
                    pg.click('#unl-exe'); pg.wait_for_timeout(500)
                    if 'docker-compose' not in pg.inner_text('#unl-l'): BAD.append(tag + ' program not added')
                    pg.click('#unl-dir'); pg.wait_for_timeout(500)
                    if 'Нельзя' not in pg.inner_text('#unl-err'): BAD.append(tag + ' config folder not refused')
                o = pg.evaluate(GEO)
                if o: BAD.append(tag + ' geo ' + ';'.join(o))
                pg.locator('#prot').scroll_into_view_if_needed()
                box = pg.locator('#prot').evaluate("e=>{const r=e.closest('.pc').getBoundingClientRect();return [r.x,r.y+scrollY,r.width,r.height]}")
                pg.screenshot(path=str(OUT / f'{tag}.png'), clip={'x': max(0, box[0]-16), 'y': max(0, box[1]-40), 'width': min(w, box[2]+32), 'height': box[3]+56}, full_page=True)
                if errs: BAD.append(tag + ' console ' + ';'.join(errs))
                pg.close()
        b.close()
    saved = json.loads(cfg.read_text())
    print('config unlocked_paths:', saved.get('unlocked_paths'))
finally:
    srv.terminate()
print('BAD:', BAD or 'none')
