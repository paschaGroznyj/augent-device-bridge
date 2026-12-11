"""Playwright: реальный UI + Controller + FakeClient (dev/serve.py --fake).
python tests/ui_shots.py OUTDIR"""
import subprocess, sys, time, tempfile, pathlib, json
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
PORT = 18231
cfg = pathlib.Path(tempfile.mkdtemp()) / 'config.json'
srv = subprocess.Popen([sys.executable, 'dev/serve.py', '--fake', '--port', str(PORT), '--config', str(cfg)])
BAD = []
try:
    time.sleep(1.2)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h in ((860, 780), (720, 640)):
            subprocess.run([sys.executable, '-c', 'pass'])
            pg = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, bypass_csp=True).new_page()
            errs = []
            pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
            pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.goto(f'http://127.0.0.1:{PORT}/')
            pg.wait_for_selector('.pill span')
            pg.wait_for_function("document.getElementById('url').value.length>0")
            tag = f'{w}'
            theme = pg.evaluate("document.documentElement.dataset.theme")
            if theme != 'dark': BAD.append(f'{tag} theme {theme}')
            acc = pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")
            def geo():
                return pg.evaluate("""()=>{const o=[];const d=document.documentElement;
                  if(d.scrollWidth>d.clientWidth+1)o.push('hscroll '+d.scrollWidth);
                  for(const e of document.querySelectorAll('.card,.btn,.inp,.pill,.sw')){const r=e.getBoundingClientRect();
                    if(r.width&&(r.right>innerWidth+0.5||r.left<-0.5))o.push('out '+e.className)}
                  for(const e of document.querySelectorAll('.card__h,.kv dd,.pill span,.btn')){if(e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).textOverflow!=='ellipsis')o.push('clip '+e.className+':'+e.textContent.trim().slice(0,30))}
                  const R=s=>document.querySelector(s).getBoundingClientRect();
                  const cards=[...document.querySelectorAll('.card')].map(e=>e.getBoundingClientRect());
                  for(let i=0;i<cards.length;i++)for(let j=i+1;j<cards.length;j++){const a=cards[i],b=cards[j];
                    if(a.left<b.right-0.5&&b.left<a.right-0.5&&a.top<b.bottom-0.5&&b.top<a.bottom-0.5)o.push('overlap '+i+'/'+j)}
                  if(innerWidth>760){
                    if(Math.abs(R('.card--conn').bottom-R('.card--msgs').bottom)>1)o.push('row1 bottoms');
                    if(Math.abs(R('.card--exec').bottom-R('.card--log').bottom)>1)o.push('row2 bottoms');
                    if(Math.abs(R('.card--exec .card__h').top-R('.card--log .card__h').top)>1)o.push('row2 titles');}
                  const sw=R('#ex'),h=R('.card--exec .card__h');
                  if(Math.abs((sw.top+sw.bottom)/2-(h.top+h.bottom)/2)>1.5||!(sw.left>h.right))o.push('toggle off header');
                  if(R('#ex').right>R('.card--exec').right-15)o.push('toggle edge');
                  return o}""")
            pg.screenshot(path=str(OUT / f'{tag}_1_idle.png'), full_page=True)
            BAD += [f'{tag} idle {x}' for x in geo()]
            # пустой токен
            pg.click('#go'); 
            if not pg.is_visible('#err'): BAD.append(f'{tag} no empty-token error')
            # плохой токен
            pg.fill('#tok', 'bad'); pg.click('#go')
            pg.wait_for_selector('.pill[data-s="unauthorized"]', timeout=4000)
            pg.wait_for_timeout(350)
            if 'не принял' not in pg.inner_text('#err'): BAD.append(f'{tag} unauthorized text')
            pg.screenshot(path=str(OUT / f'{tag}_2_unauth.png'), full_page=True)
            if pg.get_attribute('#tok', 'aria-invalid') != 'true': BAD.append(f'{tag} aria-invalid')
            if pg.is_visible('#tok-clr'): BAD.append(f'{tag} clear btn on empty')
            # глаз
            n0 = pg.locator('.msg').count()
            pg.fill('#tok', 'good-token-1234567890'); pg.click('#tok-eye')
            if pg.get_attribute('#tok', 'type') != 'text': BAD.append(f'{tag} eye')
            pg.click('#go')
            pg.wait_for_selector('.pill[data-s="online"]', timeout=4000)
            pg.wait_for_function(f"document.querySelectorAll('.msg').length>={n0 + 2}", timeout=4000)
            if pg.input_value('#tok') != '': BAD.append(f'{tag} token not cleared')
            if not pg.is_disabled('#url'): BAD.append(f'{tag} url editable while online')
            if pg.inner_text('#go') != 'Отключить': BAD.append(f'{tag} go text ' + pg.inner_text('#go'))
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="true"]', timeout=2000)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(OUT / f'{tag}_3_online.png'), full_page=True)
            BAD += [f'{tag} online {x}' for x in geo()]
            pg.click('#go'); pg.wait_for_selector('.pill[data-s="stopped"]', timeout=4000)
            pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="false"]', timeout=2000)
            pg.click('#clr'); pg.wait_for_timeout(200)
            if pg.locator('.log__i').count() != 0: BAD.append(f'{tag} clear log')
            if not json.loads(cfg.read_text()).get('exec_enabled') is False: BAD.append('cfg')
            BAD += [f'{tag} console {e}' for e in errs]
            if acc.lower() != '#90cad0': BAD.append(f'{tag} accent {acc}')
            print(tag, 'theme', theme, 'accent', acc)
        b.close()
finally:
    srv.terminate()
print('BAD', BAD)
