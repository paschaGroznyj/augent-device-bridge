import './style.css';
import { applyPalette } from './palette';
import { ready, type LogEntry, type Message, type State, type Status } from './api';

applyPalette();

const ICON = {
  plug: '<path d="M9 7V3M15 7V3"/><path d="M6 7h12v4a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17 17 0 0 0 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  term: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9l3 3-3 3M13 15h4"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10.3 20a2 2 0 0 0 3.4 0"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
  server: '<rect x="3" y="4" width="18" height="7" rx="2.5"/><rect x="3" y="13" width="18" height="7" rx="2.5"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  cursor: '<path d="M5 3.5l13.5 6.3-5.6 1.9-1.9 5.6z"/><path d="M13.2 13.2l5.3 5.3"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M10.8 12.2L20 3M16 7l3 3M14 9l2 2"/>',
};
const svg = (p: string, cls = '') =>
  `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;

const STATUS: Record<Status, string> = {
  connecting: 'Подключение…', online: 'Онлайн', reconnecting: 'Переподключение…',
  stopped: 'Не подключено', unauthorized: 'Токен не принят', disconnecting: 'Отключение…', closing: 'Закрытие…',
};
const MODE: Record<string, string> = { workspace: 'Только рабочая папка', full: 'Полный доступ' };

const app = document.getElementById('app')!;
app.innerHTML = `
<header class="hd">
  <div class="hd__logo">${svg(ICON.plug)}</div>
  <div class="hd__t"><h1>Device Bridge</h1><p>Подключение этого компьютера к AuGent</p></div>
  <div class="pill" id="st" data-s="stopped"><i></i><span>Не подключено</span></div>
</header>
<main class="grid">
    <article class="card card--conn">
      <h2 class="card__h">${svg(ICON.server)}Подключение</h2>
      <form id="f" autocomplete="off" novalidate>
        <label class="fld"><span>Сервер</span>
          <input id="url" class="inp" type="url" spellcheck="false" />
        </label>
        <label class="fld"><span>Токен устройства</span>
          <span class="inp-w" id="tok-w">
            <input id="tok" class="inp inp--mono" type="password" spellcheck="false" placeholder="Вставьте токен (Ctrl+V)" />
            <button type="button" class="ib" id="tok-eye" data-tip="Показать токен" aria-label="Показать токен">${svg(ICON.eye)}</button>
            <button type="button" class="ib" id="tok-clr" data-tip="Очистить" aria-label="Очистить токен">${svg(ICON.x)}</button>
          </span>
        </label>
        <p class="err" id="err" role="alert" hidden></p>
        <button class="btn btn--pri" id="go" type="submit">Подключить</button>
        <p class="hint">Токен действует на одно подключение. После отключения вставьте новый.</p>
      </form>
    </article>
    <article class="card card--exec">
      <div class="row">
        <h2 class="card__h">${svg(ICON.term)}Команды агента</h2>
        <button type="button" class="sw" id="ex" role="switch" aria-checked="false" aria-label="Разрешить команды агента"><i></i></button>
      </div>
      <p class="desc" id="ex-d">Агент сможет запускать команды и работать с файлами на этом компьютере.</p>
      <dl class="kv" id="kv"></dl>
      <div class="sub" id="pt-box">
        <div class="row">
          <h3 class="sub__h">${svg(ICON.cursor)}Управление курсором</h3>
          <button type="button" class="sw" id="pt" role="switch" aria-checked="false" aria-label="Разрешить агенту управлять курсором"><i></i></button>
        </div>
        <p class="desc" id="pt-d"></p>
      </div>
    </article>
    <article class="card card--msgs">
      <h2 class="card__h">${svg(ICON.bell)}Сообщения от агента <b class="cnt" id="mc" hidden></b></h2>
      <ul class="msgs" id="msgs"></ul>
    </article>
    <article class="card card--log">
      <div class="row">
        <h2 class="card__h">${svg(ICON.list)}Журнал</h2>
        <button type="button" class="btn btn--ghost btn--sm" id="clr">${svg(ICON.trash)}Очистить</button>
      </div>
      <ol class="log" id="log"></ol>
    </article>
</main>`;

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const url = $<HTMLInputElement>('url'), tok = $<HTMLInputElement>('tok');
const go = $<HTMLButtonElement>('go'), ex = $<HTMLButtonElement>('ex'), err = $('err');
const pt = $<HTMLButtonElement>('pt');
const logEl = $('log'), msgsEl = $('msgs');
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
const hm = (ts: number) => new Date(ts * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

let cursor = 0, last: State | null = null, urlTouched = false, prevStatus = '';
const MAX_LOG = 300, MAX_MSG = 20;

function addLog(items: LogEntry[]) {
  if (!items.length) return;
  const stick = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 24;
  for (const e of items) {
    const li = document.createElement('li');
    li.className = 'log__i log__i--' + e.kind;
    li.innerHTML = `<time>${hm(e.ts)}</time><span>${esc(e.text)}</span>`;
    logEl.append(li);
  }
  while (logEl.children.length > MAX_LOG) logEl.firstElementChild!.remove();
  if (stick) logEl.scrollTop = logEl.scrollHeight;
  logEl.classList.toggle('is-scrolled', logEl.scrollTop > 2);
}

function addMsgs(items: Message[]) {
  if (!items.length) return;
  msgsEl.querySelector('.empty')?.remove();
  for (const m of items) {
    const li = document.createElement('li');
    li.className = 'msg msg--new';
    li.innerHTML = `<p>${esc(m.text)}<time>${hm(m.ts).slice(0, 5)}</time></p>`;
    msgsEl.prepend(li);
    setTimeout(() => li.classList.remove('msg--new'), 1200);
  }
  while (msgsEl.children.length > MAX_MSG) msgsEl.lastElementChild!.remove();
  const c = $('mc'); c.textContent = String(msgsEl.querySelectorAll('.msg').length); c.hidden = false;
}

function emptyMsgs() {
  msgsEl.innerHTML = '<li class="empty">Агент пока ничего не присылал. Уведомления появятся здесь.</li>';
}

function render(s: State) {
  const st = $('st'); st.dataset.s = s.status; st.querySelector('span')!.textContent = STATUS[s.status] || s.status;
  const busy = s.active;
  url.disabled = tok.disabled = busy;
  $<HTMLButtonElement>('tok-eye').disabled = $<HTMLButtonElement>('tok-clr').disabled = busy;
  if (!urlTouched && !url.value) url.value = s.url;
  go.textContent = busy ? (s.status === 'disconnecting' ? 'Отключение…' : 'Отключить') : 'Подключить';
  go.className = 'btn ' + (busy ? 'btn--danger' : 'btn--pri');
  tok.placeholder = busy ? 'Подключено, токен скрыт' : 'Вставьте токен (Ctrl+V)';
  syncTok();
  go.disabled = s.status === 'disconnecting' || s.status === 'closing';
  const e = s.exec;
  ex.disabled = !e.available;
  ex.setAttribute('aria-checked', String(e.enabled));
  $('ex-d').textContent = !e.available ? 'Файл настроек не загрузился: команды недоступны.'
    : e.enabled ? 'Разрешено. Агент может запускать команды и работать с файлами на этом компьютере.'
    : 'Выключено. Агент может только проверять связь и присылать сообщения.';
  $('kv').innerHTML = e.available ? `
    <dt>Доступ</dt><dd>${esc(MODE[e.mode || ''] || e.mode || '—')}</dd>
    <dt>Папка</dt><dd class="mono" title="${esc(e.workspace || '')}">${esc(midPath(e.workspace || '—'))}</dd>
    <dt>Оболочка</dt><dd class="mono">${esc(e.shell || '—')}</dd>` : '';
  renderPointer(s);
  if (s.status !== prevStatus && s.status === 'unauthorized') showErr('Сервер не принял токен: он истёк, отозван или уже используется. Получите новый.');
  prevStatus = s.status;
}

// Курсор работает только поверх «Команд агента» и полного доступа: иначе
// переключатель неактивен и объясняет, чего не хватает.
function renderPointer(s: State) {
  const p = s.pointer, e = s.exec;
  const blocked = !p.supported ? 'Доступно только в Windows.'
    : !e.available ? 'Файл настроек не загрузился.'
    : !e.enabled ? 'Сначала включите «Команды агента».'
    : e.mode !== 'full' ? 'Нужен полный доступ: в <code>config.json</code> укажите <code>"mode": "full"</code>.'
    : '';
  const on = p.enabled && !blocked;
  pt.disabled = !p.supported || !e.available || !e.enabled || e.mode !== 'full';
  pt.setAttribute('aria-checked', String(on));
  const box = $('pt-box');
  box.classList.toggle('is-live', on && p.active);
  // blocked содержит только наши литералы (с <code>), без данных от сервера.
  $('pt-d').innerHTML = blocked
    || (on && p.active ? '<b class="live"><i></i>Агент двигает мышь</b>Двиньте мышь, чтобы остановить агента.'
    : on ? 'Разрешено. Агент может двигать мышь, нажимать и\u00a0прокручивать. Двиньте мышь, чтобы остановить агента.'
    : 'Выключено. Агент не\u00a0трогает мышь.');
}

function showErr(text: string) {
  err.innerHTML = text ? svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16h.01"/>') + '<span>' + esc(text) + '</span>' : '';
  err.hidden = !text;
  tok.setAttribute('aria-invalid', String(!!text));
}

// Пустое поле: глаз и крестик не нужны.
function syncTok() { $('tok-w').classList.toggle('has-v', tok.value.length > 0 && !tok.disabled); }

// Обрезка пути по середине: начало диска и конец (папка) видны всегда.
function midPath(p: string, max = 52) {
  if (p.length <= max) return p;
  const sep = p.includes('\\') ? '\\' : '/';
  const parts = p.split(sep);
  const tail = parts.slice(-2).join(sep);
  const head = parts.slice(0, 2).join(sep);
  const out = head + sep + '…' + sep + tail;
  return out.length < p.length ? out : '…' + p.slice(-max + 1);
}

async function boot() {
  const api = await ready();
  emptyMsgs();
  url.addEventListener('input', () => { urlTouched = true; });
  $('tok-eye').addEventListener('click', () => {
    const show = tok.type === 'password'; tok.type = show ? 'text' : 'password';
    const b = $('tok-eye'); b.innerHTML = svg(show ? ICON.eyeOff : ICON.eye);
    b.dataset.tip = b.ariaLabel = show ? 'Скрыть токен' : 'Показать токен';
  });
  $('tok-clr').addEventListener('click', () => { tok.value = ''; tok.focus(); showErr(''); syncTok(); });
  tok.addEventListener('input', () => { showErr(''); syncTok(); });
  tok.addEventListener('focus', () => tok.setAttribute('aria-invalid', 'false'));
  $<HTMLFormElement>('f').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (last?.active) { await api.disconnect(); return tick(); }
    const t = tok.value.trim();
    if (!t) { showErr('Вставьте токен устройства.'); tok.focus(); return; }
    if (/\s/.test(t)) { showErr('Похоже, вставлен лишний текст: нужен только токен, без пробелов и переносов.'); return; }
    showErr('');
    const r = await api.connect(url.value.trim(), t);
    if (r.ok) { tok.value = ''; tok.type = 'password'; $('tok-eye').innerHTML = svg(ICON.eye); syncTok(); }
    else showErr(r.error === 'url' ? 'Неверный адрес сервера. Нужен https://домен.' : r.error === 'busy' ? 'Соединение ещё закрывается, подождите.' : 'Не удалось подключиться. Проверьте адрес и токен.');
    tick();
  });
  ex.addEventListener('click', async () => {
    if (ex.disabled) return;
    await api.set_exec(ex.getAttribute('aria-checked') !== 'true');
    tick();
  });
  pt.addEventListener('click', async () => {
    if (pt.disabled) return;
    await api.set_pointer(pt.getAttribute('aria-checked') !== 'true');
    tick();
  });
  $('clr').addEventListener('click', async () => { await api.clear_log(); logEl.innerHTML = ''; });

  let inflight = false;
  async function tick() {
    if (inflight) return; inflight = true;
    try {
      const s = await api.state(cursor);
      cursor = Math.max(cursor, s.cursor);
      addLog(s.log); addMsgs(s.messages);
      last = s; render(s);
    } catch { /* окно закрывается */ } finally { inflight = false; }
  }
  await tick();
  url.value = last?.url || '';
  setInterval(tick, 300);
  tok.focus();
}
boot();

logEl.addEventListener('scroll', () => logEl.classList.toggle('is-scrolled', logEl.scrollTop > 2), { passive: true });
