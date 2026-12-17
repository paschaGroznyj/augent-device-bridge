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
  shield: '<path d="M12 3l7.5 3v5.5c0 4.6-3.2 8.3-7.5 9.5-4.3-1.2-7.5-4.9-7.5-9.5V6z"/><path d="M9 12l2 2 4-4"/>',
  folder: '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2.5h7.5A2.5 2.5 0 0 1 21 10v6.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5z"/>',
  file: '<path d="M14 3H7.5A2.5 2.5 0 0 0 5 5.5v13A2.5 2.5 0 0 0 7.5 21h9a2.5 2.5 0 0 0 2.5-2.5V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  screen: '<rect x="3" y="4" width="18" height="12.5" rx="2.5"/><path d="M8.5 20.5h7M12 16.5v4"/>',
  lock: '<rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  chev: '<path d="M9 6l6 6-6 6"/>',
  ext: '<path d="M14 4h6v6M20 4l-8.5 8.5"/><path d="M18 13.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4.5"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M10.8 12.2L20 3M16 7l3 3M14 9l2 2"/>',
};
const svg = (p: string, cls = '') =>
  `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;

const STATUS: Record<Status, string> = {
  connecting: 'Подключение…', online: 'Онлайн', reconnecting: 'Переподключение…',
  stopped: 'Не подключено', unauthorized: 'Токен не принят', disconnecting: 'Отключение…', closing: 'Закрытие…',
};

// Разделы как в профиле chat-app: слева меню, справа открыт один раздел.
const SECTIONS = [
  { id: 'conn', icon: ICON.server, label: 'Подключение' },
  { id: 'perm', icon: ICON.shield, label: 'Разрешения' },
  { id: 'msgs', icon: ICON.bell, label: 'Сообщения' },
  { id: 'log', icon: ICON.list, label: 'Журнал' },
] as const;
type SectionId = typeof SECTIONS[number]['id'];

const app = document.getElementById('app')!;
app.innerHTML = `
<div class="shell">
  <div class="side__hd">
    <span class="brand-logo" role="img" aria-label="AuGent"></span>
    <span class="side__app">Device Bridge</span>
  </div>
  <nav class="nav" id="nav" role="tablist" aria-label="Разделы">
    ${SECTIONS.map((x, i) => `<button type="button" class="nav-i${i ? '' : ' on'}" role="tab" id="tab-${x.id}" data-sec="${x.id}"
      aria-controls="sec-${x.id}" aria-selected="${!i}" tabindex="${i ? -1 : 0}" title="${x.label}">${svg(x.icon)}<span>${x.label}</span>${
      x.id === 'msgs' ? '<b class="nav-cnt" id="mc" hidden></b>' : x.id === 'perm' ? '<i class="nav-live" id="nav-live" hidden></i>' : ''}</button>`).join('')}
  </nav>
  <div class="side__ft">
    <div class="pill" id="st" data-s="stopped"><i></i><span>Не подключено</span></div>
    <span class="ver" id="ver"></span>
  </div>
  <main class="body" id="body">
    <section class="sec sec--conn on" id="sec-conn" data-sec="conn" role="tabpanel" aria-labelledby="tab-conn">
      <div class="sec__t"><h2 class="sec__h">Подключение</h2><p class="sec__d">Подключение этого компьютера к AuGent</p></div>
      <div class="pc card--conn">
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
        </form>
      </div>
      <p class="sec__note">Токен действует на одно подключение. После отключения вставьте новый.</p>
    </section>
    <section class="sec sec--perm" id="sec-perm" data-sec="perm" role="tabpanel" aria-labelledby="tab-perm" hidden>
      <div class="sec__t"><h2 class="sec__h">Разрешения</h2><p class="sec__d">Что агент может делать на этом компьютере</p></div>
      <div class="pc">
        <div class="pr">
          <span class="pr__ic">${svg(ICON.shield)}</span>
          <div class="pr__t"><b>Доступ к компьютеру</b><p class="desc" id="ex-d"></p></div>
          <button type="button" class="sw" id="ex" role="switch" aria-checked="false" aria-label="Доступ агента к компьютеру"><i></i></button>
        </div>
      </div>
      <h3 class="sec__sub">Рабочая папка</h3>
      <div class="pc ws">
        <div class="ws__row">
          <span class="pr__ic">${svg(ICON.folder)}</span>
          <div class="ws__t"><span class="ws__p" id="ws-p"></span>
            <p class="desc">Здесь агент запускает команды. Сюда же попадают файлы, если агент не указал другую папку.</p></div>
        </div>
        <p class="err ws__err" id="ws-err" role="alert" hidden></p>
        <div class="ws__btns">
          <button type="button" class="btn btn--sec" id="ws-pick">Выбрать папку…</button>
          <button type="button" class="btn btn--ghost" id="ws-open">${svg(ICON.ext)}Открыть</button>
        </div>
      </div>
      <h3 class="sec__sub">Что разрешено</h3>
      <div class="pc perms" id="perms">
        <div class="pr" id="cm-box">
          <span class="pr__ic">${svg(ICON.term)}</span>
          <div class="pr__t"><b>Команды</b><p class="desc" id="cm-d"></p>
            <div class="seg" id="cm-scope" role="radiogroup" aria-label="Где можно запускать команды">
              <button type="button" role="radio" data-v="all">Везде, кроме защищённых</button>
              <button type="button" role="radio" data-v="workspace">Только рабочая папка</button>
            </div>
            <p class="desc desc--warn" id="cm-w" hidden>Команда сможет сделать в системе всё, что может ваша учётная&nbsp;запись: менять и удалять файлы, запускать программы. Защищённые папки по-прежнему закрыты, а проверка путей в тексте не остановит намеренно замаскированный путь.</p></div>
          <button type="button" class="sw" id="cm" role="switch" aria-checked="false" aria-label="Разрешить команды"><i></i></button>
        </div>
        <div class="pr" id="fl-box">
          <span class="pr__ic">${svg(ICON.file)}</span>
          <div class="pr__t"><b>Файлы</b><p class="desc" id="fl-d"></p>
            <div class="seg" id="fl-scope" role="radiogroup" aria-label="Какие файлы доступны">
              <button type="button" role="radio" data-v="all">Все, кроме защищённых</button>
              <button type="button" role="radio" data-v="workspace">Только рабочая папка</button>
            </div></div>
          <button type="button" class="sw" id="fl" role="switch" aria-checked="false" aria-label="Разрешить работу с файлами"><i></i></button>
        </div>
        <div class="pr" id="sc-box">
          <span class="pr__ic">${svg(ICON.screen)}</span>
          <div class="pr__t"><b>Снимки экрана</b><p class="desc" id="sc-d"></p></div>
          <button type="button" class="sw" id="sc" role="switch" aria-checked="false" aria-label="Разрешить снимки экрана"><i></i></button>
        </div>
        <div class="pr" id="pt-box">
          <span class="pr__ic">${svg(ICON.cursor)}</span>
          <div class="pr__t"><b>Мышь и клавиатура</b><p class="desc" id="pt-d"></p></div>
          <button type="button" class="sw" id="pt" role="switch" aria-checked="false" aria-label="Разрешить агенту управлять мышью и клавиатурой"><i></i></button>
        </div>
      </div>
      <h3 class="sec__sub">Защищённые папки</h3>
      <div class="pc">
        <details class="prot" id="prot">
          <summary><span class="pr__ic">${svg(ICON.lock)}</span><span class="prot__t"><b>Сюда агент не заходит</b>
            <span class="desc" id="prot-n"></span></span>${svg(ICON.chev, 'prot__chev')}</summary>
          <ul class="prot__l" id="prot-l"></ul>
        </details>
        <div class="unl">
          <div class="unl__h"><span class="pr__ic">${svg(ICON.key)}</span>
            <div class="prot__t"><b>Открытые исключения</b>
              <span class="desc" id="unl-d"></span></div></div>
          <ul class="unl__l" id="unl-l"></ul>
          <p class="err ws__err" id="unl-err" role="alert" hidden></p>
          <div class="ws__btns unl__btns">
            <button type="button" class="btn btn--sec" id="unl-dir">Открыть папку…</button>
            <button type="button" class="btn btn--sec" id="unl-exe">Открыть программу…</button>
          </div>
        </div>
      </div>
      <p class="sec__note">Проверка путей не заменяет песочницу: программа, которую запустила команда, может выйти за рабочую папку. Для жёсткой границы запускайте клиент под отдельной учётной записью Windows.</p>
    </section>
    <section class="sec sec--fill" id="sec-msgs" data-sec="msgs" role="tabpanel" aria-labelledby="tab-msgs" hidden>
      <div class="sec__t"><h2 class="sec__h">Сообщения от агента</h2><p class="sec__d">Уведомления, которые агент присылает на этот компьютер</p></div>
      <div class="pc pc--fill card--msgs"><ul class="msgs" id="msgs"></ul></div>
    </section>
    <section class="sec sec--fill" id="sec-log" data-sec="log" role="tabpanel" aria-labelledby="tab-log" hidden>
      <div class="sec__t sec__t--row"><div><h2 class="sec__h">Журнал</h2><p class="sec__d">Подключение, команды и ошибки за этот запуск</p></div>
        <button type="button" class="btn btn--ghost btn--sm" id="clr">${svg(ICON.trash)}Очистить</button></div>
      <div class="pc pc--fill card--log"><ol class="log" id="log"></ol></div>
    </section>
  </main>
</div>`;

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const url = $<HTMLInputElement>('url'), tok = $<HTMLInputElement>('tok');
const go = $<HTMLButtonElement>('go'), ex = $<HTMLButtonElement>('ex'), err = $('err');
const pt = $<HTMLButtonElement>('pt'), cm = $<HTMLButtonElement>('cm'), fl = $<HTMLButtonElement>('fl'), sc = $<HTMLButtonElement>('sc');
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
  if (current !== 'msgs') { unread += items.length; syncUnread(); }
}

// Непрочитанные: счётчик на пункте меню, сбрасывается при открытии раздела.
let unread = 0;
function syncUnread() { const c = $('mc'); c.textContent = unread > 99 ? '99+' : String(unread); c.hidden = !unread; }

let current: SectionId = 'conn';
function showTab(id: SectionId, focus = false) {
  current = id;
  for (const b of document.querySelectorAll<HTMLButtonElement>('.nav-i')) {
    const on = b.dataset.sec === id;
    b.classList.toggle('on', on); b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1;
    if (on && focus) b.focus();
  }
  for (const sec of document.querySelectorAll<HTMLElement>('.sec')) {
    const on = sec.dataset.sec === id;
    sec.hidden = !on; sec.classList.toggle('on', on);
  }
  $('body').scrollTop = 0;
  if (id === 'msgs') { unread = 0; syncUnread(); }
  if (id === 'log') logEl.scrollTop = logEl.scrollHeight;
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
  renderPerms(s);
  if (s.status !== prevStatus && s.status === 'unauthorized') { showTab('conn'); showErr('Сервер не принял токен: он истёк, отозван или уже используется. Получите новый.'); }
  prevStatus = s.status;
}

// Переключатель строки: неактивен, если выключен общий доступ или функция
// недоступна на этой системе; включённым показываем только то, что работает.
function setSw(sw: HTMLButtonElement, stored: boolean, usable: boolean) {
  sw.disabled = !usable;
  sw.setAttribute('aria-checked', String(stored && usable));
  sw.closest('.pr')!.classList.toggle('is-off', !usable);
}

function renderPerms(s: State) {
  const e = s.exec, p = s.pointer;
  const master = e.available && e.enabled;
  ex.disabled = !e.available;
  ex.setAttribute('aria-checked', String(master));
  const can = {
    cm: master && e.commands,
    fl: master && e.files,
    sc: master && e.screen && e.screen_supported,
    pt: master && p.enabled && p.supported,
  };
  // Итог одной фразой: что агент может прямо сейчас.
  const list = [
    can.cm && (e.commands_scope === 'all' ? 'запускать команды везде, кроме защищённых папок' : 'запускать команды в рабочей папке'),
    can.fl && (e.files_scope === 'all' ? 'забирать и класть файлы, кроме защищённых' : 'забирать и класть файлы только в рабочей папке'),
    can.sc && 'делать снимки экрана',
    can.pt && 'управлять мышью и клавиатурой',
  ].filter(Boolean) as string[];
  $('ex-d').textContent = !e.available ? 'Настройки не загрузились: доступ недоступен.'
    : !master ? 'Выключено. Агент может только проверять связь и присылать сообщения.'
    : list.length ? 'Агент может ' + joinRu(list) + '.' : 'Включено, но ниже ничего не разрешено.';

  const ws = e.workspace || '—';
  const wp = $('ws-p'); wp.textContent = ws; wp.title = ws;
  $<HTMLButtonElement>('ws-pick').disabled = $<HTMLButtonElement>('ws-open').disabled = !e.available;

  setSw(cm, e.commands, master);
  const sh = ({ powershell: 'PowerShell', pwsh: 'PowerShell', cmd: 'cmd', bash: 'Bash', sh: 'sh' } as Record<string, string>)[e.shell || ''] || 'Оболочка';
  const cmAll = e.commands_scope === 'all';
  $('cm-d').textContent = (cmAll
    ? 'Агент может запускать команды ' + sh + ' в любой папке, кроме защищённых. По умолчанию они стартуют в рабочей папке.'
    : 'Агент может запускать команды ' + sh + ' в рабочей папке. Команду с путём за её пределами клиент отклонит.')
    + ' Не\u00a0дольше ' + (e.max_timeout || 120) + '\u00a0секунд на команду.';
  $('cm-w').hidden = !(cmAll && master && e.commands);
  const cseg = $('cm-scope');
  cseg.classList.toggle('is-off', !master || !e.commands);
  for (const b of cseg.querySelectorAll<HTMLButtonElement>('button')) {
    const on = b.dataset.v === e.commands_scope;
    b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1;
    b.disabled = !master || !e.commands;
  }

  setSw(fl, e.files, master);
  $('fl-d').textContent = (e.files_scope === 'all'
    ? 'Агент может забрать любой файл с компьютера или положить новый, кроме защищённых папок.'
    : 'Агент может забрать или положить файл только в рабочей папке.') + ' До\u00a010 МБ, существующие файлы не перезаписываются.';
  const seg = $('fl-scope');
  seg.classList.toggle('is-off', !master || !e.files);
  for (const b of seg.querySelectorAll<HTMLButtonElement>('button')) {
    const on = b.dataset.v === e.files_scope;
    b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1;
    b.disabled = !master || !e.files;
  }

  setSw(sc, e.screen, master && e.screen_supported);
  $('sc-d').textContent = !e.screen_supported ? 'Недоступно: нет доступа к экрану.'
    : 'Агент может снять весь экран, чтобы увидеть открытые окна. Снимок уходит на\u00a0сервер AuGent.';

  setSw(pt, p.enabled, master && p.supported);
  const live = can.pt && p.active;
  $('pt-box').classList.toggle('is-live', live);
  $('nav-live').hidden = !live;
  // только наши литералы, без данных от сервера
  $('pt-d').innerHTML = !p.supported ? 'Доступно только в Windows.'
    : live ? '<b class="live"><i></i>Агент управляет мышью и клавиатурой</b>Двиньте мышь, чтобы остановить агента.'
    : 'Агент может двигать мышь, нажимать, прокручивать, нажимать сочетания клавиш и\u00a0вводить текст. Двиньте мышь, чтобы остановить агента.'
      + (master && p.enabled && !can.sc ? ' Без снимков экрана агент действует вслепую.' : '');

  const prot = e.protected || [], hard = new Set(e.hard || []), unl = e.unlocked || [];
  const openSet = new Set(unl.map(norm));
  const closed = prot.filter((x) => !openSet.has(norm(x))).length;
  $('prot-n').textContent = 'Системные папки, ключи и\u00a0пароли, профили браузеров: ' + closed + '\u00a0' + plural(closed, 'путь', 'пути', 'путей')
    + '. Сюда не\u00a0попадут ни команды, ни\u00a0файлы.' + (unl.length ? ' Вы открыли агенту: ' + unl.length + '.' : '');
  const ul = $('prot-l');
  const sig = [prot.join('\n'), unl.join('\n'), e.available].join('|');
  if (ul.dataset.sig !== sig) {
    ul.dataset.sig = sig;
    ul.innerHTML = prot.map((x) => {
      const isHard = hard.has(x), isOpen = openSet.has(norm(x));
      const act = isHard ? `<span class="prot__fix" data-tip="Нельзя открыть: здесь настройки и сам клиент" aria-label="Нельзя открыть">${svg(ICON.lock)}</span>`
        : `<button type="button" class="btn btn--ghost btn--sm prot__b" data-act="${isOpen ? 'lock' : 'unlock'}" data-p="${esc(x)}">${isOpen ? 'Закрыть' : 'Открыть'}</button>`;
      const badge = isOpen ? '<span class="prot__ok">открыто</span>' : '';
      return `<li class="${isOpen ? 'is-open' : ''}"><span class="prot__p" title="${esc(x)}">${esc(x)}</span>${badge}${act}</li>`;
    }).join('');
  }
  const own = unl.filter((x) => !prot.some((p) => norm(p) === norm(x)));
  $('unl-d').textContent = own.length
    ? 'Отдельные папки и программы внутри защищённых. Всё остальное вокруг них по-прежнему закрыто.'
    : 'Можно открыть агенту не всю защищённую папку, а только нужную папку или программу внутри неё, например chrome.exe. Свои настройки клиент не\u00a0откроет.';
  const ol = $('unl-l');
  const osig = own.join('\n');
  if (ol.dataset.sig !== osig) {
    ol.dataset.sig = osig;
    ol.innerHTML = own.map((x) => `<li><span class="prot__p" title="${esc(x)}">${esc(x)}</span>`
      + `<button type="button" class="btn btn--ghost btn--sm prot__b" data-act="lock" data-p="${esc(x)}">Убрать</button></li>`).join('');
  }
  ol.hidden = !own.length;
  $<HTMLButtonElement>('unl-dir').disabled = $<HTMLButtonElement>('unl-exe').disabled = !e.available;
}

// Сравнение путей как в Windows: без регистра и хвостового слэша.
function norm(p: string) { return p.replace(/[\\/]+$/, '').toLowerCase(); }

function plural(n: number, one: string, few: string, many: string) {
  const m10 = n % 10, m100 = n % 100;
  return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
}

function showUnlErr(text: string) {
  const el = $('unl-err');
  el.innerHTML = text ? svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16h.01"/>') + '<span>' + esc(text) + '</span>' : '';
  el.hidden = !text;
}

function joinRu(items: string[]) {
  return items.length < 2 ? items.join('') : items.slice(0, -1).join(', ') + ' и\u00a0' + items[items.length - 1];
}

function showWsErr(text: string) {
  const el = $('ws-err');
  el.innerHTML = text ? svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16h.01"/>') + '<span>' + esc(text) + '</span>' : '';
  el.hidden = !text;
}

function showErr(text: string) {
  err.innerHTML = text ? svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16h.01"/>') + '<span>' + esc(text) + '</span>' : '';
  err.hidden = !text;
  tok.setAttribute('aria-invalid', String(!!text));
}

// Пустое поле: глаз и крестик не нужны.
function syncTok() { $('tok-w').classList.toggle('has-v', tok.value.length > 0 && !tok.disabled); }

async function boot() {
  const api = await ready();
  emptyMsgs();
  api.version().then((v) => { $('ver').textContent = 'v' + v; }).catch(() => {});
  const nav = $('nav'), ids = SECTIONS.map((x) => x.id);
  nav.addEventListener('click', (ev) => {
    const b = (ev.target as HTMLElement).closest<HTMLButtonElement>('.nav-i');
    if (b) showTab(b.dataset.sec as SectionId);
  });
  // стрелки по меню, как у role=tablist
  nav.addEventListener('keydown', (ev) => {
    const d = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[ev.key];
    const i = ids.indexOf(current);
    if (d) { ev.preventDefault(); showTab(ids[(i + d + ids.length) % ids.length], true); }
    else if (ev.key === 'Home' || ev.key === 'End') { ev.preventDefault(); showTab(ids[ev.key === 'Home' ? 0 : ids.length - 1], true); }
  });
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
  for (const [sw, name] of [[cm, 'commands'], [fl, 'files'], [sc, 'screen'], [pt, 'pointer']] as const) {
    sw.addEventListener('click', async () => {
      if (sw.disabled) return;
      await api.set_perm(name, sw.getAttribute('aria-checked') !== 'true');
      tick();
    });
  }
  for (const [id, set] of [['fl-scope', api.set_files_scope], ['cm-scope', api.set_commands_scope]] as const) {
    const seg = $(id);
    seg.addEventListener('click', async (ev) => {
      const b = (ev.target as HTMLElement).closest<HTMLButtonElement>('button');
      if (!b || b.disabled || b.getAttribute('aria-checked') === 'true') return;
      await set(b.dataset.v!);
      tick();
    });
    seg.addEventListener('keydown', (ev) => {
      if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(ev.key)) return;
      ev.preventDefault();
      const bs = [...seg.querySelectorAll<HTMLButtonElement>('button')];
      const next = bs[(bs.findIndex((x) => x.getAttribute('aria-checked') === 'true') + 1) % bs.length];
      next.focus(); next.click();
    });
  }
  $('ws-pick').addEventListener('click', async () => {
    const r = await api.choose_folder();
    showWsErr(r.ok || r.cancelled ? '' : r.error || 'Не удалось выбрать папку.');
    tick();
  });
  $('ws-open').addEventListener('click', () => { api.open_folder(); });
  for (const id of ['prot-l', 'unl-l']) {
    $(id).addEventListener('click', async (ev) => {
      const b = (ev.target as HTMLElement).closest<HTMLButtonElement>('.prot__b');
      if (!b || b.disabled) return;
      ev.preventDefault();
      const path = b.dataset.p!;
      if (b.dataset.act === 'unlock') {
        const r = await api.unlock_builtin(path);
        showUnlErr(r.ok ? '' : r.error || 'Не удалось открыть.');
      } else {
        await api.lock_path(path); showUnlErr('');
      }
      tick();
    });
  }
  for (const [id, kind] of [['unl-dir', 'folder'], ['unl-exe', 'file']] as const) {
    $(id).addEventListener('click', async () => {
      const r = await api.unlock_pick(kind);
      showUnlErr(r.ok || r.cancelled ? '' : r.error || 'Не удалось открыть.');
      tick();
    });
  }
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
