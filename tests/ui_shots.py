"""Playwright: реальный UI + Controller + FakeClient (dev/serve.py --fake).
python tests/ui_shots.py OUTDIR"""
import subprocess, sys, time, tempfile, pathlib, json
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
PORT = 18231
cfg = pathlib.Path(tempfile.mkdtemp()) / 'config.json'
srv = subprocess.Popen([sys.executable, 'dev/serve.py', '--fake', '--port', str(PORT), '--config', str(cfg)])
BAD = []
# Геометрия: нет горизонтального скролла и вылезаний, лого в сайдбаре, тумблеры по правому краю,
# открыт ровно один раздел, верх раздела под меню/шапкой.
GEO = """()=>{const o=[];const d=document.documentElement;
  if(d.scrollWidth>d.clientWidth+1)o.push('hscroll '+d.scrollWidth);
  const vis=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0};
  for(const e of document.querySelectorAll('.pc,.btn,.inp,.pill,.sw,.nav-i,.brand-logo')){if(!vis(e))continue;const r=e.getBoundingClientRect();
    if(r.right>innerWidth+0.5||r.left<-0.5)o.push('out '+e.className)}
  for(const e of document.querySelectorAll('.sec__h,.kv dd,.pill span,.btn,.pr__t b,.nav-i span')){if(!vis(e))continue;
    if(e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).textOverflow!=='ellipsis')o.push('clip '+e.className+':'+e.textContent.trim().slice(0,30))}
  const R=s=>document.querySelector(s).getBoundingClientRect();
  const logo=R('.brand-logo'), hd=R('.side__hd');
  if(!(logo.width>100&&logo.height>=17))o.push('logo size '+logo.width+'x'+logo.height);
  if(logo.top<hd.top-0.5||logo.bottom>hd.bottom+0.5||logo.left>30)o.push('logo not top-left');
  if(getComputedStyle(document.querySelector('.brand-logo')).maskImage==='none'&&getComputedStyle(document.querySelector('.brand-logo')).webkitMaskImage==='none')o.push('logo no mask');
  if(document.querySelector('.hd,header'))o.push('old header present');
  const open=[...document.querySelectorAll('.sec')].filter(vis);if(open.length!==1)o.push('open sections '+open.length);
  if(innerWidth>720){const nav=R('.nav'),body=R('.body');if(nav.right>body.left+0.5)o.push('nav over body');
    if(R('.side__ft').bottom<innerHeight-1)o.push('footer not at bottom')}
  else{const nav=R('.nav');if(R('.body').top<nav.bottom-0.5)o.push('body under nav');
    const p=R('.pill');if(p.top<hd.top||p.bottom>hd.bottom)o.push('pill not in top bar')}
  for(const sw of document.querySelectorAll('.pr .sw')){if(!vis(sw))continue;const r=sw.getBoundingClientRect(),c=sw.closest('.pc').getBoundingClientRect();
    if(Math.abs(c.right-16-r.right)>1)o.push('switch not right '+(c.right-r.right))}
  return o}"""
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
            def tab(sec):
                pg.click(f'#tab-{sec}'); pg.wait_for_selector(f'#sec-{sec}:not([hidden])'); pg.wait_for_timeout(250)  # переход подсветки .15s
            def geo():
                return pg.evaluate(GEO)
            pg.screenshot(path=str(OUT / f'{tag}_1_idle.png'), full_page=True)
            BAD += [f'{tag} idle {x}' for x in geo()]
            # пустой токен
            pg.click('#go')
            if not pg.is_visible('#err'): BAD.append(f'{tag} no empty-token error')
            # плохой токен
            pg.fill('#tok', 'bad'); pg.click('#go')
            pg.wait_for_selector('.pill[data-s="unauthorized"]', timeout=4000)
            pg.wait_for_timeout(350)
            if pg.get_attribute('#tab-conn', 'aria-selected') != 'true': BAD.append(f'{tag} unauthorized not on conn')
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
            pg.wait_for_timeout(300)
            if int(pg.inner_text('#mc') or 0) < 2: BAD.append(f'{tag} unread badge ' + pg.inner_text('#mc'))
            pg.screenshot(path=str(OUT / f'{tag}_3_online.png'), full_page=True)
            BAD += [f'{tag} online {x}' for x in geo()]
            tab('perm'); pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="true"]', timeout=2000)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(OUT / f'{tag}_4_perm.png'), full_page=True)
            BAD += [f'{tag} perm {x}' for x in geo()]
            tab('msgs')
            if pg.is_visible('#mc'): BAD.append(f'{tag} unread not reset')
            pg.screenshot(path=str(OUT / f'{tag}_5_msgs.png'), full_page=True)
            BAD += [f'{tag} msgs {x}' for x in geo()]
            tab('log'); pg.wait_for_timeout(200)
            pg.screenshot(path=str(OUT / f'{tag}_6_log.png'), full_page=True)
            BAD += [f'{tag} log {x}' for x in geo()]
            # клавиатура: стрелка вверх с «Журнала» ведёт в «Сообщения»
            pg.focus('#tab-log'); pg.keyboard.press('ArrowUp')
            if pg.get_attribute('#tab-msgs', 'aria-selected') != 'true': BAD.append(f'{tag} arrow nav')
            tab('conn')
            pg.click('#go'); pg.wait_for_selector('.pill[data-s="stopped"]', timeout=4000)
            tab('perm'); pg.click('#ex'); pg.wait_for_selector('#ex[aria-checked="false"]', timeout=2000)
            tab('log'); pg.click('#clr'); pg.wait_for_timeout(200)
            if pg.locator('.log__i').count() != 0: BAD.append(f'{tag} clear log')
            if not json.loads(cfg.read_text()).get('exec_enabled') is False: BAD.append('cfg')
            BAD += [f'{tag} console {e}' for e in errs]
            if acc.lower() != '#90cad0': BAD.append(f'{tag} accent {acc}')
            print(tag, 'theme', theme, 'accent', acc)
        b.close()
finally:
    srv.terminate()
print('BAD', BAD)
