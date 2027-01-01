'use strict';
/* Лотос CRM — фронтенд без сборки. Все данные приходят из /api, ничего не хранится в браузере кроме токена. */
const S = { token: null, user: null, tenant: null, cfg: null, nav: 0, pollTimer: null, prefill: null, board: { date: 'today', q: '', channel: '', changed: false, debt: false } };
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* приватный режим */ } },
};
const MANAGER_PAGES = ['board', 'new', 'order', 'clients', 'client', 'recipient', 'stock', 'receive', 'writeoff', 'losses', 'cash', 'notify', 'log', 'team', 'more'];  // + roles; директору ещё channels (allowedPages)
const FLORIST_PAGES = ['assembly', 'work', 'stock', 'writeoff', 'more'];
const FIN_PAGES = ['fin', 'money', 'payroll', 'fixed', 'taxes', 'reports'];
const DIRECTOR_PAGES = [...FIN_PAGES, ...MANAGER_PAGES, 'branches'];
const PAGES_BY_ROLE = { manager: MANAGER_PAGES, florist: FLORIST_PAGES, director: DIRECTOR_PAGES };
const ROLE_RU = { manager: 'Менеджер', florist: 'Флорист', director: 'Директор' };
const roleText = (u = S.user) => ROLE_RU[u.role] + ((u.roles ? u.roles.includes('florist') : u.also_florist) && u.role !== 'florist' ? ' и флорист' : '');
const isMgr = () => ['manager', 'director'].includes(S.user?.role);
/* Роли пользователя: основная плюс «ещё и флорист» у менеджера или директора (права проверяет сервер) */
const hasRole = r => (S.user?.roles || [S.user?.role]).includes(r);
const alsoFlorist = () => S.user?.role !== 'florist' && hasRole('florist');
/* директор новой студии начинает с доски и чек-листа «Первые шаги», дальше — с финансов */
const home = () => ({ florist: 'assembly', director: S.tenant?.first_steps ? 'board' : 'fin' }[S.user?.role] || 'board');
const allowedPages = () => [...new Set([...(PAGES_BY_ROLE[S.user.role] || []), ...(hasRole('florist') ? FLORIST_PAGES : []),
  ...(isMgr() ? ['roles'] : []), ...(S.user.role === 'director' ? ['channels', 'integrations', 'services'] : [])])];
const chans = () => S.tenant?.channels || S.cfg?.channels || [];

/* ---------- иконки ---------- */
const IC = {
  pin: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0114 0C19 14.8 12 21 12 21z" stroke-linejoin="round"/><circle cx="12" cy="9.5" r="2.5"/>',
  orders: '<path d="M4 6h16M4 12h16M4 18h10" stroke-linecap="round"/>', plus: '<path d="M12 5v14M5 12h14" stroke-linecap="round"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.3-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.5a3.5 3.5 0 010 7M18 14.8c2 .6 3.2 2.2 3.5 5.2" stroke-linecap="round"/>',
  box: '<path d="M3 8l9-5 9 5v8l-9 5-9-5V8zM3 8l9 5 9-5M12 13v8" stroke-linejoin="round"/>', log: '<path d="M5 4h14v16H5zM9 9h6M9 13h6M9 17h4" stroke-linecap="round"/>',
  team: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.5-4 3.2-6 7-6s6.5 2 7 6" stroke-linecap="round"/>', more: '<circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/>',
  chart: '<path d="M4 20h16M7 16v-5M12 16V7M17 16v-8" stroke-linecap="round"/>', wallet: '<path d="M4 7h14a2 2 0 012 2v9a2 2 0 01-2 2H6a2 2 0 01-2-2V7zm0 0l11-3v3M16 13.5h2" stroke-linecap="round" stroke-linejoin="round"/>',
  coins: '<ellipse cx="9" cy="7" rx="5" ry="2.5"/><path d="M4 7v4c0 1.4 2.2 2.5 5 2.5s5-1.1 5-2.5V7M10 15.5c.9 1.2 2.8 2 5 2 2.8 0 5-1.1 5-2.5v-4c0-1.4-2.2-2.5-5-2.5" stroke-linecap="round"/>',
  repeat: '<path d="M4 11V9a3 3 0 013-3h12l-3-3M20 13v2a3 3 0 01-3 3H5l3 3" stroke-linecap="round" stroke-linejoin="round"/>',
  percent: '<path d="M19 5L5 19" stroke-linecap="round"/><circle cx="7" cy="7" r="2.5"/><circle cx="17" cy="17" r="2.5"/>',
  report: '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 17v-3M12 17v-6M15 17v-4" stroke-linecap="round" stroke-linejoin="round"/>',
  bell: '<path d="M6 16V11a6 6 0 0112 0v5l1.5 2h-15L6 16zM10 20.5a2.2 2.2 0 004 0" stroke-linecap="round" stroke-linejoin="round"/>',
  flower: '<circle cx="12" cy="9" r="3"/><path d="M12 12v9M12 17c-4 0-6-2-6.5-5 3.5 0 6 1.5 6.5 5zM12 17c4 0 6-2 6.5-5-3.5 0-6 1.5-6.5 5z" stroke-linecap="round"/>',
};
const icon = n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">${IC[n]}</svg>`;
const LOGO = `<svg viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="16" fill="#2d6a50"/><circle cx="32" cy="28" r="9" fill="#f6c9c2"/><circle cx="32" cy="28" r="4" fill="#e0675b"/><path d="M32 37v14M32 45c-6 0-9-3-10-7 5 0 9 2 10 7zM32 45c6 0 9-3 10-7-5 0-9 2-10 7z" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round"/></svg>`;

/* ---------- форматирование ---------- */
const TZ = 'Asia/Almaty';
const fmtPhone = p => { const d = String(p || '').replace(/\D/g, ''); return d.length === 11 ? `+${d[0]} ${d.slice(1, 4)} ${d.slice(4, 7)} ${d.slice(7, 9)} ${d.slice(9)}` : p || ''; };
const money = n => `${Number(n || 0).toLocaleString(I18N.locale)} ₸`;
const pts = n => Number(n || 0).toLocaleString(I18N.locale); // бонусы: без знака тенге
function addDays(iso, n) { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
const plural = (n, one, few, many) => { const a = Math.abs(n) % 100, b = a % 10; return a > 10 && a < 20 ? many : b === 1 ? one : b >= 2 && b <= 4 ? few : many; };
const fmtDate = iso => new Date(iso + 'T00:00:00Z').toLocaleDateString(I18N.locale, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
function fmtDay(iso, today = S.today) {
  if (!iso) return '';
  if (iso === today) return 'Сегодня';
  if (iso === addDays(today, 1)) return 'Завтра';
  if (iso === addDays(today, -1)) return 'Вчера';
  return new Date(iso + 'T00:00:00Z').toLocaleDateString(I18N.locale, { day: 'numeric', month: 'short', timeZone: 'UTC' });
}
function fmtWhen(ts) {
  const d = new Date(ts);
  if (isNaN(d)) return '';
  const day = d.toLocaleDateString('sv-SE', { timeZone: TZ });
  const time = d.toLocaleTimeString(I18N.locale, { hour: '2-digit', minute: '2-digit', timeZone: TZ });
  return day === S.today ? time : `${fmtDay(day)}, ${time}`;
}
const STATUS = { new: 'Принят', assembling: 'Сборка', ready: 'Собран', delivery: 'Доставка', done: 'Выполнен', cancelled: 'Отменён' };
const statusBadge = s => `<span class="badge b-${s}">${STATUS[s] || s}</span>`;
const DELIVERY_RU = { delivery: 'Доставка', pickup: 'Самовывоз' };
function changeVal(f, v) { if (v === '' || v == null) return '—'; if (f === 'phone' || f === 'recipient_phone') return fmtPhone(v); if (f === 'due_date') return fmtDay(v); if (f === 'price' || f === 'paid') return money(v); if (f === 'delivery') return DELIVERY_RU[v] || v; return v; }
/* Оплата: статус выводит сервер из суммы и внесённого; здесь — та же формула для подсказки в форме */
const payStatus = (price, paid) => (paid <= 0 ? 'Не оплачено' : paid < price ? 'Предоплата' : 'Оплачено');
const PAY_CLS = { 'Не оплачено': 'b-unpaid', 'Предоплата': 'b-part', 'Оплачено': 'b-paid' };
function payText(o) {
  if (o.pay === 'Оплачено') return 'Оплачено';
  if (o.pay === 'Предоплата') return o.paid ? `Предоплата ${money(o.paid)} из ${money(o.price)}` : 'Предоплата, сумма не указана';
  return 'Не оплачено';
}
const payBadge = o => `<span class="badge ${PAY_CLS[o.pay] || ''}">${esc(payText(o))}</span>`;
/* Сколько минут до времени заказа по часам студии (Алматы) */
function minsLeft(o) {
  const now = new Date().toLocaleString('sv-SE', { timeZone: TZ }).replace(' ', 'T').slice(0, 16);
  return Math.round((Date.parse(`${o.due_date}T${o.due_time}Z`) - Date.parse(now + 'Z')) / 60000);
}
const fmtMins = m => (m < 60 ? `${m} мин` : `${Math.floor(m / 60)} ч${m % 60 ? ` ${m % 60} мин` : ''}`);
function dueBadge(o, statuses = ['new', 'assembling', 'ready']) {
  if (!statuses.includes(o.status)) return '';
  const m = minsLeft(o);
  if (m > 120) return '';
  if (m < 0) return `<span class="badge b-alert">Опаздывает на ${fmtMins(-m)}</span>`;
  return `<span class="badge ${m <= 30 ? 'b-alert' : 'b-warn'}">Через ${fmtMins(m)}</span>`;
}
const QUESTION_BADGE = { open: '<span class="badge b-alert">Вопрос флориста</span>', answered: '' };
const waLink = (phone, text) => `https://wa.me/${String(phone || '').replace(/\D/g, '')}?text=${encodeURIComponent(text)}`;
/* Переписка флориста с менеджером по заказу: вопросы и ответы из журнала заказа */
const qaThread = events => events.filter(e => e.kind === 'question' || e.kind === 'answer')
  .map(e => `<div class="qa ${e.kind}"><div class="qa-h">${e.kind === 'question' ? 'Вопрос флориста' : 'Ответ менеджера'} · ${esc(e.actor_name)} · ${fmtWhen(e.at)}</div><div>${esc(e.text)}</div></div>`).join('');
const phoneLink = p => (p ? `<a href="tel:${esc(p)}">${esc(fmtPhone(p))}</a>` : '');
const diffHtml = changes => `<ul class="diff">${changes.map(c => `<li><b>${esc(c.label)}:</b> <s>${esc(changeVal(c.field, c.was))}</s> → <b>${esc(changeVal(c.field, c.now))}</b></li>`).join('')}</ul>`;

/* ---------- уведомления и окна ---------- */
function toast(msg, kind = '', ms = 4200) {
  const t = document.createElement('div');
  t.className = `toast ${kind}`; t.textContent = msg; t.setAttribute('role', kind === 'bad' ? 'alert' : 'status');
  t.onclick = () => t.remove();
  const box = $('#toasts'); box.appendChild(t);
  while (box.children.length > 2) box.firstChild.remove();
  setTimeout(() => t.remove(), Math.min(ms, 3800));
}
function modal({ title, body, actions = [], onOpen, onClose }) {
  const root = $('#modal-root'), back = document.activeElement;
  root.innerHTML = `<div class="modal-bg"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="m-title"><h2 id="m-title">${esc(title)}</h2><div id="m-body">${body}</div><div class="row wrap m-actions" id="m-actions"></div></div></div>`;
  const close = () => { root.innerHTML = ''; document.removeEventListener('keydown', onKey); onClose?.(); if (back?.isConnected) back.focus({ preventScroll: true }); };
  const onKey = e => {
    if (e.key === 'Escape') return close();
    if (e.key !== 'Tab' || !root.firstChild) return;
    const els = $$('button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),a[href]', root).filter(x => x.offsetParent !== null);
    if (!els.length) return;
    const first = els[0], last = els[els.length - 1];
    if (!root.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
    else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  document.addEventListener('keydown', onKey);
  $('.modal-bg', root).addEventListener('mousedown', e => { if (e.target.classList.contains('modal-bg')) close(); });
  actions.forEach(a => {
    const b = document.createElement('button');
    b.className = `btn ${a.cls || ''}`; b.textContent = a.label;
    b.onclick = async () => { b.disabled = true; try { const keep = await a.onClick?.(close); if (keep !== false && !a.stay) close(); } finally { b.disabled = false; } };
    $('#m-actions', root).appendChild(b);
  });
  onOpen?.(root);
  const f = $('input,select,textarea,button.btn', $('#m-body', root)) || $('#m-actions button:last-child', root); f?.focus();
  return close;
}

/* ---------- API ---------- */
class ApiErr extends Error { constructor(status, e) { super(e?.message || 'Ошибка'); this.status = status; this.code = e?.code; this.fields = e?.fields || {}; this.data = e || {}; } }
function setOffline(v) { $('#offline').hidden = !v; }
async function api(method, path, body, { timeout = 12000, retry = true } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeout);
  try {
    const r = await fetch('/api' + path, {
      method, signal: ctl.signal, cache: 'no-store',
      headers: { ...(S.token ? { Authorization: 'Bearer ' + S.token } : {}), ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    let data = null;
    try { data = await r.json(); } catch { /* не JSON */ }
    setOffline(false);
    if (r.status === 401 && S.token && !path.startsWith('/auth/')) { logout(true); throw new ApiErr(401, { message: 'Сессия закончилась. Войдите заново.' }); }
    if (!r.ok) throw new ApiErr(r.status, data?.error || { message: `Ошибка сервера (${r.status})` });
    return data;
  } catch (e) {
    if (e instanceof ApiErr) throw e;
    if (retry && method === 'GET') { await sleep(700); return api(method, path, body, { timeout, retry: false }); }
    setOffline(true);
    throw new ApiErr(0, { code: 'network', message: e.name === 'AbortError' ? 'Сервер отвечает слишком долго. Проверьте интернет и повторите.' : 'Нет связи с сервером. Проверьте интернет и повторите.' });
  } finally { clearTimeout(timer); }
}
const errMsg = e => (e instanceof ApiErr ? e.message : 'Что-то пошло не так. Попробуйте ещё раз.');
/* продуктовые события для замеров экспериментов: без данных заказов, ошибки не мешают работе */
const track = (name, props = {}) => { if (S.token) api('POST', '/track', { name, props }, { retry: false, timeout: 5000 }).catch(() => {}); };
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2, 10));
/* «форма начата»: вставили текст, набрали сообщение или изменили поля; событие отправляется один раз на форму */
function watchStart(root, form, kind, formId) {
  let sent = false;
  const fire = via => { if (!sent) { sent = true; track('form_started', { form_id: formId, form: kind, via }); } };
  root.addEventListener('paste', () => fire('paste'));
  root.addEventListener('input', e => {
    if (e.target.id === 'msg' && e.target.value.trim().length >= 10) return fire('typing');
    if ($$('[data-f]', form).filter(x => x.value.trim() && x.defaultValue !== x.value).length >= (kind === 'edit' ? 1 : 2)) fire('typing');
  });
  return fire;
}

/* ---------- сессия ---------- */
function setSession(res) {
  S.token = res.token; S.user = res.user; S.tenant = res.tenant; S.branches = null;
  store.set('crm_token', res.token);
}
function logout(expired = false) {
  S.token = S.user = S.tenant = S.branches = null; S.myBranch = null; S.branch = ''; S.kaspi = undefined; store.set('crm_token', null); stopPoll(); stopNotifPoll();
  $('#app').innerHTML = '';
  if (expired) toast('Сессия закончилась. Войдите заново.', 'bad');
  go('login', null, true);
}

/* ---------- опрос обновлений ---------- */
function stopPoll() { clearInterval(S.pollTimer); S.pollTimer = null; }
function startPoll(fn, every = 10000) {
  stopPoll();
  const tick = () => { if (!document.hidden && !S.busy) fn().catch(() => {}); };
  S.pollTimer = setInterval(tick, every);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && S.pollFn) S.pollFn().catch(() => {}); });

/* ---------- каркас ---------- */
const NAV = {
  manager: [['board', 'Заказы', 'orders'], ['new', 'Новый заказ', 'plus'], ['clients', 'Клиенты', 'users'], ['stock', 'Склад', 'box'], ['cash', 'Касса', 'coins'], ['notify', 'Уведомления', 'bell'], ['team', 'Команда', 'team']],
  florist: [['assembly', 'К сборке', 'flower'], ['stock', 'Склад', 'box']],
  director: [['-', 'Финансы'], ['fin', 'Обзор', 'chart'], ['money', 'Операции', 'wallet'], ['payroll', 'Зарплата', 'coins'], ['fixed', 'Постоянные расходы', 'repeat'], ['taxes', 'Налоги', 'percent'], ['reports', 'Отчёты', 'report'],
    ['-', 'Работа студии'], ['board', 'Заказы', 'orders'], ['new', 'Новый заказ', 'plus'], ['clients', 'Клиенты', 'users'], ['stock', 'Склад', 'box'], ['cash', 'Касса', 'coins'], ['notify', 'Уведомления', 'bell'], ['team', 'Команда', 'team'], ['branches', 'Точки', 'pin']],
};
const TABS = { manager: [['board', 'Заказы', 'orders'], ['new', 'Новый', 'plus'], ['clients', 'Клиенты', 'users'], ['stock', 'Склад', 'box'], ['more', 'Ещё', 'more']], florist: [['assembly', 'К сборке', 'flower'], ['stock', 'Склад', 'box'], ['more', 'Ещё', 'more']],
  director: [['fin', 'Обзор', 'chart'], ['board', 'Заказы', 'orders'], ['new', 'Новый', 'plus'], ['money', 'Деньги', 'wallet'], ['more', 'Ещё', 'more']] };
/* Менеджеру, который ещё и собирает букеты, «К сборке» видна в меню и на нижней панели */
const navFor = role => alsoFlorist() ? NAV[role].flatMap(x => x[0] === 'new' ? [x, ['assembly', 'К сборке', 'flower']] : [x]) : NAV[role];
const tabsFor = role => alsoFlorist() && role === 'manager' ? TABS.manager.map(x => x[0] === 'stock' ? ['assembly', 'Сборка', 'flower'] : x) : TABS[role];
function renderShell(active) {
  const role = S.user.role, key = role + S.user.id + (S.user.roles || []).join() + (S.branches || []).map(b => b.id + b.name).join() + (S.myBranch || '');
  if ($('#view') && $('.shell')?.dataset.role === key) { setActive(active); return; }
  const link = ([k, l, i]) => k === '-' ? `<div class="nav-h">${l}</div>` : `<a href="#${k}" data-nav="${k}">${icon(i)}<span>${l}</span><span class="count hide" data-count="${k}"></span></a>`;
  $('#app').innerHTML = `<button class="skip" id="skip" type="button">Перейти к содержимому</button><div class="shell" data-role="${key}">
    <aside class="side"><div class="brand">${LOGO}<span>Лотос CRM</span></div>${branchPick()}
      <nav class="nav" aria-label="Разделы">${navFor(role).map(link).join('')}</nav>
      <div class="me"><b>${esc(S.user.name)}</b><span>${roleText()} · ${esc(S.tenant.name)}</span>${I18N.picker('lang1', 'lang-side')}<div class="me-btns"><button id="pw1" aria-label="Сменить пароль" title="Сменить пароль">Пароль</button><button id="logout1">Выйти</button></div></div></aside>
    <div><div class="mobbar"><div class="brand">${LOGO}<span>Лотос CRM</span></div>${branchPick()}<span class="mob-me">${roleText()}</span>${canNotify() ? `<a class="mob-bell" href="#notify" data-nav-bell aria-label="Уведомления">${icon('bell')}<span class="count hide" data-count="notify"></span></a>` : ''}</div>
      <main class="main" id="main" tabindex="-1">${S.tenant.is_demo ? '<div class="demo-bar">Демо-версия: данные общие для всех тестировщиков и каждую ночь возвращаются к исходным. Команду и ставки налогов здесь менять нельзя.</div>' : ''}<div id="view"></div></main>
      <nav class="tabbar nav" aria-label="Разделы">${tabsFor(role).map(link).join('')}</nav></div></div>`;
  $('#logout1').onclick = () => logout();
  $('#pw1').onclick = () => pwModal();
  $('#lang1').onchange = e => I18N.set(e.target.value);
  $$('[data-br-pick]').forEach(x => x.onchange = () => setBranch(x.value));
  $('#skip').onclick = () => $('#main').focus();
  setActive(active);
  startNotifPoll();
}

/* ---------- точки студии: пока точка одна, ничего этого не видно ---------- */
async function loadBranches(force) {
  if (!force && S.branches) return S.branches;
  try { const r = await api('GET', '/branches'); S.branches = r.branches; S.myBranch = r.mine || null; } catch { S.branches = S.branches || []; }
  S.branch = S.myBranch || store.get('crm_branch') || '';
  if (S.branch && !S.branches.some(b => b.id === S.branch)) S.branch = '';
  return S.branches;
}
const multi = () => (S.branches || []).length > 1;
const brName = id => (S.branches || []).find(b => b.id === id)?.name || '';
const brQ = (sep = '&') => S.branch ? `${sep}branch=${S.branch}` : '';
const brTag = id => multi() && !S.branch && id ? `<span class="badge b-br">${esc(brName(id))}</span>` : '';
const brOptions = (sel, all) => (all ? `<option value="">Все точки</option>` : '') + S.branches.map(b => `<option value="${b.id}" ${b.id === sel ? 'selected' : ''}>${esc(b.name)}</option>`).join('');
/* Переключатель точки в меню: директор и менеджер без привязки смотрят одну точку или все сразу */
function branchPick() {
  if (!multi()) return '';
  if (S.myBranch) return `<div class="br-pick fixed" title="Вы работаете в этой точке">${icon('pin')}<span>${esc(brName(S.myBranch))}</span></div>`;
  return `<label class="br-pick">${icon('pin')}<span class="sr">Точка</span><select data-br-pick aria-label="Точка">${brOptions(S.branch, true)}</select></label>`;
}
function setBranch(id) { S.branch = id; store.set('crm_branch', id || null); $$('[data-br-pick]').forEach(x => { x.value = id; }); route(); }
/* ---------- уведомления: счётчик в меню обновляется сам, раз в 30 секунд ---------- */
const canNotify = () => ['manager', 'director'].includes(S.user?.role);
function paintNotif(r) {
  S.notif = r;
  setCount('notify', r.unread > 99 ? '99+' : r.unread || (r.whatsnew ? '•' : ''));
  $$('[data-count="notify"]').forEach(e => { e.classList.toggle('dot', !r.unread && r.whatsnew); e.title = r.unread ? `Непрочитанных: ${r.unread}` : r.whatsnew ? 'Есть обновление программы' : ''; });
}
function refreshNotif() { return canNotify() && S.token ? api('GET', '/notifications/count').then(paintNotif).catch(() => {}) : Promise.resolve(); }
function startNotifPoll() {
  if (S.notifTimer || !canNotify()) return;
  refreshNotif();
  S.notifTimer = setInterval(() => { if (!document.hidden) refreshNotif(); }, 30000);
}
function stopNotifPoll() { clearInterval(S.notifTimer); S.notifTimer = null; S.notif = null; }
function setActive(k) {
  const parent = { log: 'notify', order: 'board', new: 'board', client: 'clients', work: 'assembly', roles: 'team', channels: 'team', integrations: 'team' }[k];
  $$('[data-nav]').forEach(a => {
    const inBar = !!a.closest('.tabbar'), keys = $$('[data-nav]', a.parentElement).map(x => x.dataset.nav);
    const target = keys.includes(k) ? k : parent && keys.includes(parent) ? parent : inBar ? 'more' : k;
    a.classList.toggle('on', a.dataset.nav === target);
  });
}
function setCount(k, n) { $$(`[data-count="${k}"]`).forEach(e => { e.textContent = n; e.classList.toggle('hide', !n); }); }
const view = () => $('#view');
function pageHead(title, sub = '', actions = '') { return `<div class="top"><div><h1>${title}</h1>${sub ? `<p class="sub">${sub}</p>` : ''}</div><div class="row wrap">${actions}</div></div>`; }
const skeleton = n => Array.from({ length: n }, () => '<div class="skel"></div>').join('');
function showError(e, retry) {
  view().innerHTML = `<div class="errbox"><b>${esc(errMsg(e))}</b><p class="muted small">Данные не потеряны.</p><div style="margin-top:12px"><button class="btn pri" id="retry">Повторить</button></div></div>`;
  $('#retry').onclick = retry;
}

/* ---------- маршрутизация ---------- */
function go(name, arg, replace) {
  const h = '#' + name + (arg ? '/' + arg : '');
  if (replace) history.replaceState(null, '', h); else if (location.hash !== h) { location.hash = h; return; }
  route();
}
const pages = {};
async function route() {
  const my = ++S.nav; stopPoll(); S.pollFn = null;
  const [name, arg] = location.hash.slice(1).split('/');
  $('#modal-root').innerHTML = '';
  if (name === 'join' || name === 'reset') return pages.link(name, arg);  // ссылка приглашения или сброса — без входа
  if (!S.token) { if (name !== 'login') return go('login', null, true); return pages.login(); }
  if (name === 'login' || !name) return go(home(), null, true);
  const allowed = allowedPages();
  if (!allowed.includes(name)) { if (pages[name]) toast('Этот раздел недоступен для вашей роли', 'bad'); return go(home(), null, true); }
  await loadBranches(); if (stale(my)) return;
  renderShell(name);
  window.scrollTo(0, 0);
  view().onclick = null; S.busy = false;
  view().innerHTML = skeleton(3);
  try { await pages[name](arg, my); } catch (e) { if (my === S.nav) showError(e, route); }
}
window.addEventListener('hashchange', route);
const stale = my => my !== S.nav;

/* ---------- вспомогательное для форм ---------- */
function fieldErrors(root, fields = {}) {
  $$('.fld.err', root).forEach(f => { f.classList.remove('err'); $('.errtxt', f)?.remove(); });
  let first = null;
  for (const [k, msg] of Object.entries(fields)) {
    const w = $(`[data-fld="${k}"]`, root);
    if (!w) continue;
    w.classList.add('err');
    const p = document.createElement('div'); p.className = 'errtxt'; p.textContent = msg; w.appendChild(p);
    first = first || w;
  }
  first?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  $('input,select,textarea', first || document.body)?.focus({ preventScroll: true });
}
function busy(btn, on, label) {
  if (!btn) return;
  if (on) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spinner spin"></span>${label ? ' ' + esc(label) : ''}`; }
  else { btn.disabled = false; if (btn.dataset.label) btn.innerHTML = btn.dataset.label; }
}
function maskPhone(input) {
  input.addEventListener('input', () => {
    let d = input.value.replace(/\D/g, '');
    if (d.startsWith('8')) d = '7' + d.slice(1);
    if (!d.startsWith('7') && d.length) d = '7' + d;
    d = d.slice(0, 11);
    const p = [d.slice(0, 1), d.slice(1, 4), d.slice(4, 7), d.slice(7, 9), d.slice(9, 11)].filter(Boolean);
    input.value = d ? '+' + p[0] + (p[1] ? ' ' + p.slice(1).join(' ') : '') : '';
  });
}
/* Поля карточки заказа. Заказчик — кто заказал и платит; получатель — кому вручить букет (если это другой человек).
   Подписи нужны и для меток разбора переписки («из чата», «проверьте», «заполните»). */
const OF = {
  name: { label: 'Имя заказчика', ph: 'Кто заказывает и платит', req: 1 },
  phone: { label: 'Телефон заказчика', ph: '+7 700 000 00 00', req: 1, type: 'tel' },
  channel: { label: 'Откуда заказ', select: () => chans() },
  recipient_name: { label: 'Имя получателя', ph: 'Кому вручить букет' },
  recipient_phone: { label: 'Телефон получателя', ph: '+7 700 000 00 00', type: 'tel', hint: 'Курьер позвонит получателю, а не заказчику' },
  due_date: { label: 'Дата', req: 1, type: 'date' },
  due_time: { label: 'Время', req: 1, type: 'clock', ph: '18 или 1830' },
  addr: { label: 'Адрес доставки', ph: 'ул. Абая 10, кв. 5', req: 1, full: 1 },
  comment: { label: 'Комментарий', ph: 'Позвонить за 30 минут, оставить у охраны', full: 1 },
  items: { label: 'Описание букета', ph: 'Монобукет в шляпной коробке; или состав, если цветов нет в списке', full: 1, area: 1, max: 300, hint: 'Обязательно, если не выбрали цветы со склада' },
  pack: { label: 'Упаковка' },
  pack_price: { label: 'Упаковка' },
  services: { label: 'Комментарий к услугам', ph: 'Например: коробку перевязать лентой в цвет', max: 200, full: 1 },
  card: { label: 'Текст открытки', ph: 'С днём рождения, мама! Пусть каждый день будет таким же ярким, как эти цветы.', full: 1, area: 1, rows: 4, max: 500, hint: 'До 500 символов. Открытку подпишет менеджер и вложит перед передачей курьеру' },
  price: { label: 'Цена букета, ₸', ph: 'Посчитается по цветам и упаковке или впишите свою', type: 'number' },
  paid: { label: 'Уже внесено, ₸', ph: '0', type: 'number', hint: 'Предоплата или вся сумма' },
  bonus_used: { label: 'Оплатить бонусами, ₸', ph: '0', type: 'number', hint: 'Сумма заказа уменьшится на столько же' },
  pay_method: { label: 'Как оплатили', select: () => ['', ...(S.cfg.pay_methods || [])], none: 'Не указано' },
};
const FIELDS = Object.entries(OF).map(([k, f]) => ({ k, ...f }));
function fieldHtml(f, v = '') {
  const id = 'f-' + f.k; v = v ?? '';
  let input;
  if (f.select) input = `<select id="${id}" data-f="${f.k}">${f.select().map(p => `<option value="${esc(p)}" ${p === v ? 'selected' : ''}>${esc(p || f.none || '—')}</option>`).join('')}</select>`;
  else if (f.area) input = `<textarea id="${id}" data-f="${f.k}" rows="${f.rows || 2}" ${f.max ? `maxlength="${f.max}"` : ''} placeholder="${esc(f.ph || '')}" ${f.req ? 'aria-required="true"' : ''}>${esc(v)}</textarea>`;
  else if (f.type === 'clock') input = `<input id="${id}" data-f="${f.k}" type="text" inputmode="numeric" maxlength="5" value="${esc(v)}" placeholder="${esc(f.ph || '')}" ${f.req ? 'aria-required="true"' : ''} autocomplete="off" data-clock>`;
  else input = `<input id="${id}" data-f="${f.k}" type="${f.type || 'text'}" value="${esc(v)}" placeholder="${esc(f.ph || '')}" ${f.req ? 'aria-required="true"' : ''} ${f.list ? `list="${f.list}"` : ''} ${f.type === 'date' ? `min="${S.today}"` : ''} ${f.type === 'number' ? 'min="0" step="500" inputmode="numeric"' : ''} ${f.type === 'tel' ? 'inputmode="tel"' : ''} autocomplete="off">`;
  return `<div class="fld" data-fld="${f.k}" ${f.full ? 'style="grid-column:1/-1"' : ''}><label for="${id}">${esc(f.label)}${f.req ? '<span class="req" aria-hidden="true"> *</span>' : ''}<span class="tag" data-tag="${f.k}"></span></label>${input}${f.type === 'clock' ? `<div class="chips" style="margin-top:6px" aria-label="Частое время">${TIMES.map(t => `<button type="button" class="chip" data-tm="${t}">${t}</button>`).join('')}</div>` : ''}${f.type === 'date' ? '<div class="chips" style="margin-top:6px"><button type="button" class="chip" data-day="0">Сегодня</button><button type="button" class="chip" data-day="1">Завтра</button><button type="button" class="chip" data-day="2">Послезавтра</button></div>' : ''}${f.hint ? `<div class="hint">${esc(f.hint)}</div>` : ''}</div>`;
}
/* Время цифрами: «18» → 18:00, «1830» → 18:30, «930» → 09:30, «18.30» → 18:30. Сервер понимает так же (rules.parse_time) */
const TIMES = ['10:00', '12:00', '15:00', '18:00'];
function normTime(raw) {
  const v = String(raw || '').trim(); let h, m;
  const x = v.match(/^(\d{1,2})[:.](\d{2})$/);
  if (x) { h = +x[1]; m = +x[2]; } else if (/^\d{1,2}$/.test(v)) { h = +v; m = 0; } else if (/^\d{3,4}$/.test(v)) { h = +v.slice(0, -2); m = +v.slice(-2); } else return null;
  return h < 24 && m < 60 ? `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}` : null;
}
const collect = root => Object.fromEntries($$('[data-f]', root).map(e => [e.dataset.f, e.value.trim()]));
function bindDays(root) {
  $$('[data-day]', root).forEach(b => b.onclick = () => { const i = $('#f-due_date', root); i.value = addDays(S.today, +b.dataset.day); i.dispatchEvent(new Event('input', { bubbles: true })); });
  $$('[data-clock]', root).forEach(i => {
    const fix = () => { const t = normTime(i.value); if (t && t !== i.value) { i.value = t; i.dispatchEvent(new Event('input', { bubbles: true })); } };
    i.addEventListener('input', e => { if (e.isTrusted && /^\d{4}$/.test(i.value)) fix(); }); // «1830» — сразу 18:30
    i.addEventListener('blur', fix);
    $$('[data-tm]', i.closest('.fld')).forEach(b => b.onclick = () => { i.value = b.dataset.tm; i.dispatchEvent(new Event('input', { bubbles: true })); });
  });
  $$('input[type=tel]', root).forEach(maskPhone);
}
const seg = (name, opts, cur, label) => `<div class="seg" role="group" aria-label="${esc(label)}" data-seg="${name}">${opts.map(([val, l]) => `<button type="button" data-val="${val}" aria-pressed="${val === cur}">${l}</button>`).join('')}</div>`;
/* Карточка заказа по смыслу: кто заказал → кому → когда и как получит → что за букет → деньги */
function orderFormHtml(v = {}, { edit = false } = {}) {
  const fh = k => fieldHtml({ k, ...OF[k] }, v[k] ?? '');
  const other = !!(v.recipient_name || v.recipient_phone), pickup = v.delivery === 'pickup';
  const br = v.branch_id || S.myBranch || S.branch || (multi() ? S.branches[0].id : '');
  const brFld = multi() ? (edit || S.myBranch ? `<p class="br-line">${icon('pin')}Точка: <b>${esc(brName(br))}</b></p>`
    : `<div class="fld br-fld"><label for="f-branch">Точка, которая собирает заказ</label><select id="f-branch">${brOptions(br)}</select></div>`) : '';
  return `${brFld}<div id="form" class="oform" data-bonus0="${+v.bonus_used || 0}" data-branch="${br}"><div class="ocol">
    <fieldset class="sect s-client"><legend><span class="sn" aria-hidden="true">1</span>Заказчик<span class="lg-sub">кто заказал и платит</span></legend>
      <div class="grid2">${fh('name')}${fh('phone')}${edit ? fh('channel') : ''}</div></fieldset>
    <fieldset class="sect s-recip"><legend><span class="sn" aria-hidden="true">2</span>Получатель<span class="lg-sub">кому вручить букет</span></legend>
      ${seg('rcp', [['self', 'Сам заказчик'], ['other', 'Другой человек']], other ? 'other' : 'self', 'Кто получает букет')}
      <div class="grid2 ${other ? '' : 'hide'}" id="rcp-box" style="margin-top:12px">${fh('recipient_name')}${fh('recipient_phone')}</div></fieldset>
    <fieldset class="sect s-deliv"><legend><span class="sn" aria-hidden="true">3</span>Получение<span class="lg-sub">когда и куда</span></legend>
      ${seg('delivery', [['delivery', 'Доставка'], ['pickup', 'Самовывоз']], pickup ? 'pickup' : 'delivery', 'Способ получения')}<input type="hidden" data-f="delivery" value="${pickup ? 'pickup' : 'delivery'}">
      <div class="grid2" style="margin-top:12px">${fh('due_date')}${fh('due_time')}<div id="addr-box" class="${pickup ? 'hide' : ''}" style="grid-column:1/-1">${addrHtml(v)}</div>${fh('comment')}</div></fieldset>
    </div><div class="ocol">
    <fieldset class="sect s-bouq"><legend><span class="sn" aria-hidden="true">4</span>Букет<span class="lg-sub">что собрать</span></legend><div class="grid2">
      <div class="fld comp" data-fld="lines" style="grid-column:1/-1"><input type="hidden" data-f="lines" value="${esc(linesVal(v.lines))}">
        <div class="comp-g"><span class="lbl" id="lines-l">Цветы <span class="muted">— из них считается цена</span></span><div id="lines-box" class="lines" role="group" aria-labelledby="lines-l"></div>
          <div class="row wrap lines-foot"><button type="button" class="btn sm" id="line-add">+ Цветок</button><span id="lines-sum" class="small" aria-live="polite"></span></div></div>
        <div class="comp-g"><span class="lbl" id="mat-l">Материалы <span class="muted">— бумага, лента, коробка: спишутся, в цену не входят</span></span><div id="mat-box" class="lines" role="group" aria-labelledby="mat-l"></div>
          <button type="button" class="btn sm" id="mat-add">+ Материал</button></div></div>
      ${packHtml(v)}${svcHtml(v)}${fh('services')}${fh('items')}${fh('card')}</div></fieldset>
    <fieldset class="sect s-pay"><legend><span class="sn" aria-hidden="true">5</span>Оплата</legend><div id="loyal" class="loyal hide" aria-live="polite"></div>
      <div class="grid2"><div class="fld-price" style="grid-column:1/-1">${fh('price')}<div id="price-hint" class="price-hint" aria-live="polite"></div></div><div id="bonus-box" class="${+v.bonus_used ? '' : 'hide'}">${fh('bonus_used')}</div>${fh('paid')}<div class="fld" data-fld="pay_method"><span class="lbl">Как оплатили <span class="tag" data-tag="pay_method"></span></span><input type="hidden" data-f="pay_method" id="f-pay_method" value="${esc(v.pay_method || '')}">${pmChips(v.pay_method || '')}</div>
      <div class="fld"><span class="lbl">Быстро отметить</span><div class="chips" id="pay-quick"><button type="button" class="chip" data-pq="0">Не оплачено</button><button type="button" class="chip" data-pq="full">Оплачено полностью</button></div></div></div>
      <div class="paysum" id="paysum" aria-live="polite"></div></fieldset></div></div>`;
}
/* Упаковка — уровень с ценой, входит в расчётную цену букета (отзыв флориста 26.12). Старый текст упаковки (из чата, старые заказы) виден подсказкой */
const packTiers = () => S.cfg.pack_tiers || [500, 1000, 1500, 2000, 3000];
function packHtml(v = {}) {
  const cur = +v.pack_price || 0, tiers = packTiers().includes(cur) || !cur ? packTiers() : [...packTiers(), cur].sort((a, b) => a - b);
  return `<div class="fld" data-fld="pack_price" style="grid-column:1/-1"><span class="lbl" id="pack-l">Упаковка <span class="muted">— входит в цену букета</span> <span class="tag" data-tag="pack"></span></span>
    <div class="chips pm-chips" role="group" aria-labelledby="pack-l">${[0, ...tiers].map(n => `<button type="button" class="chip${n === cur ? ' on' : ''}" data-pack="${n}" aria-pressed="${n === cur}">${n ? money(n) : 'Без упаковки'}</button>`).join('')}</div>
    <input type="hidden" data-f="pack_price" value="${cur}"><input type="hidden" data-f="pack" value="${esc(v.pack || '')}"><div class="hint" id="pack-old"></div></div>`;
}
function bindPack(form) {
  const pp = $('[data-f=pack_price]', form), pk = $('[data-f=pack]', form), old = $('#pack-old', form);
  if (!pp) return;
  const paint = () => {
    const n = +pp.value || 0;
    $$('[data-pack]', form).forEach(b => { const on = +b.dataset.pack === n; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
    old.textContent = pk.value && !n ? `В заказе указано: «${pk.value}». Выберите уровень упаковки — он войдёт в цену` : '';
  };
  form.addEventListener('click', e => {
    const b = e.target.closest('[data-pack]'); if (!b) return;
    const n = +b.dataset.pack; pp.value = n; pk.value = n ? `Упаковка ${money(n)}` : '';
    paint(); pp.dispatchEvent(new Event('input', { bubbles: true })); form.dispatchEvent(new Event('pack:changed'));
  });
  form.addEventListener('input', paint);
  paint();
}
/* Адрес доставки по частям: город, улица и дом (с подсказками), подъезд, этаж, квартира, домофон, тип здания.
   Строку адреса для курьера собирает сервер; в форме она нужна только для проверки дублей. */
const ADDR_KINDS = [['flat', 'Квартира'], ['house', 'Частный дом'], ['office', 'Офис'], ['other', 'Другое']];
const AP = ['city', 'street', 'house', 'entrance', 'floor', 'apt', 'intercom', 'kind'];
const cities = () => { const c = S.tenant?.cities || ['Алматы', 'Астана'], my = S.tenant?.city; return my && !c.includes(my) ? [my, ...c] : c; };
/* «г. Алматы, ул. Абая 10, кв. 5, подъезд 2» → части (для старых заказов и разбора переписки; менеджер проверит) */
function splitAddr(text) {
  let a = ` ${text || ''} `; const p = {};
  const take = (re, k) => { const m = a.match(re); if (m) { p[k] = m[1]; a = a.replace(m[0], ' '); } };
  take(/(?:кв\.?|квартира)\s*([\w\/-]{1,10})/i, 'apt');
  if (!p.apt) { take(/(?:офис|оф\.)\s*([\w\/-]{1,10})/i, 'apt'); if (p.apt) p.kind = 'office'; }
  take(/(?:подъезд|под\.)\s*(\d{1,3})/i, 'entrance');
  take(/(?:этаж|эт\.)\s*(\d{1,3})/i, 'floor');
  take(/домофон\s*([^,\s]{1,20})/i, 'intercom');
  if (/частный дом/i.test(a)) { p.kind = 'house'; a = a.replace(/частный дом/i, ' '); }
  const c = cities().find(x => new RegExp(`(^|[\\s,])(г\\.\\s*)?${x}([\\s,]|$)`, 'i').test(a));
  if (c) { p.city = c; a = a.replace(new RegExp(`(г\\.\\s*)?${c}`, 'i'), ' '); }
  a = a.replace(/[\s,]+$/, '').replace(/^[\s,]+/, '');
  const h = a.match(/^(.*?)[\s,]+(?:д\.?|дом)?\s*(\d+[\wа-я]?(?:\/\d+[\wа-я]?)?)$/i);
  if (h) { p.street = h[1].replace(/[\s,]+$/, ''); p.house = h[2]; } else if (a) p.street = a;
  return p;
}
const addrParts = v => (v.addr_parts && Object.keys(v.addr_parts).length ? { ...v.addr_parts } : v.addr ? splitAddr(v.addr) : {});
function addrHtml(v = {}) {
  const p = addrParts(v), kind = p.kind || 'flat', city = p.city || S.tenant?.city || 'Алматы';
  const part = (k, label, attrs = '') => `<div class="fld ap-${k}" data-fld="addr_${k}"><label for="ap-${k}">${label}</label><input id="ap-${k}" type="text" data-ap="${k}" value="${esc(p[k] || '')}" autocomplete="off" ${attrs}></div>`;
  return `<div class="fld addr" data-fld="addr"><span class="lbl" id="addr-l">Адрес доставки<span class="req" aria-hidden="true"> *</span><span class="tag" data-tag="addr"></span></span>
    <div class="addr-grid" role="group" aria-labelledby="addr-l" data-kind="${kind}">
      <div class="fld ap-city" data-fld="addr_city"><label for="ap-city">Город</label><select id="ap-city" data-ap="city">${[...new Set([city, ...cities()])].map(c => `<option ${c === city ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></div>
      <div class="fld ap-kind" data-fld="addr_kind"><label for="ap-kind">Тип здания</label><select id="ap-kind" data-ap="kind">${ADDR_KINDS.map(([k, l]) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="fld ap-street" data-fld="addr_street"><label for="ap-street">Улица или микрорайон</label><div class="ac"><input id="ap-street" type="text" data-ap="street" value="${esc(p.street || '')}" placeholder="Начните вводить: Абая 10" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="ap-list" maxlength="120"><ul class="ac-list hide" id="ap-list" role="listbox" aria-label="Подсказки адреса"></ul></div></div>
      ${part('house', 'Дом', 'maxlength="20" placeholder="10/1"')}
      ${part('entrance', 'Подъезд', 'maxlength="10" inputmode="numeric"')}${part('floor', 'Этаж', 'maxlength="10" inputmode="numeric"')}
      ${part('apt', kind === 'office' ? 'Офис' : 'Квартира', 'maxlength="20"')}${part('intercom', 'Домофон', 'maxlength="20" placeholder="Код или номер"')}
    </div><div class="hint" id="ap-hint" aria-live="polite"></div>
    <input type="hidden" id="f-addr" data-f="addr" value="${esc(v.addr || '')}"><input type="hidden" data-f="addr_parts" value="${esc(apVal(v.addr_parts && Object.keys(v.addr_parts).length ? p : null))}"></div>`;
}
const apVal = p => (p ? JSON.stringify(Object.fromEntries(AP.filter(k => p[k]).map(k => [k, p[k]]))) : '');
const composeAddr = p => [p.city, p.street, p.house, p.kind === 'house' && 'частный дом', p.entrance && `подъезд ${p.entrance}`, p.floor && `этаж ${p.floor}`,
  p.apt && (p.kind === 'office' ? 'офис ' : 'кв. ') + p.apt, p.intercom && `домофон ${p.intercom}`].filter(Boolean).join(', ');
function bindAddr(form) {
  const box = $('.addr', form); if (!box) return;
  const grid = $('.addr-grid', box), list = $('#ap-list', box), street = $('#ap-street', box), hint = $('#ap-hint', box);
  const hAddr = $('[data-f=addr]', box), hParts = $('[data-f=addr_parts]', box);
  let items = [], active = -1, timer, seq = 0;
  const read = () => {
    const p = Object.fromEntries(AP.map(k => [k, $(`[data-ap=${k}]`, box).value.trim().replace(/\s+/g, ' ')]));
    if (p.kind === 'house') p.entrance = p.floor = p.apt = ''; // у частного дома нет подъезда и квартиры
    return p;
  };
  const sync = (quiet = false) => {
    const p = read(), any = p.street || p.house || p.apt || p.entrance;
    hParts.value = any ? apVal(p) : ''; hAddr.value = any ? composeAddr(p) : '';
    grid.dataset.kind = p.kind; $('label[for=ap-apt]', box).textContent = p.kind === 'office' ? 'Офис' : 'Квартира';
    if (!quiet) hAddr.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const close = () => { list.classList.add('hide'); street.setAttribute('aria-expanded', 'false'); street.removeAttribute('aria-activedescendant'); active = -1; };
  const draw = () => {
    if (!items.length) return close();
    list.innerHTML = items.map((x, i) => `<li role="option" id="ap-o${i}" data-i="${i}" aria-selected="${i === active}"><b>${esc(x.street)}${x.house ? ', ' + esc(x.house) : ''}</b>${x.source === 'history' ? `<span>${esc([x.apt && (x.kind === 'office' ? 'офис ' : 'кв. ') + x.apt, 'уже возили'].filter(Boolean).join(' · '))}</span>` : ''}</li>`).join('');
    list.classList.remove('hide'); street.setAttribute('aria-expanded', 'true');
    if (active >= 0) street.setAttribute('aria-activedescendant', 'ap-o' + active);
  };
  const pick = i => {
    const x = items[i]; if (!x) return;
    // история заказа знает и квартиру/подъезд; подсказка 2GIS — только улицу и дом
    const keys = x.source === 'history' ? AP.filter(k => k !== 'city') : ['street', 'house'];
    for (const k of keys) $(`[data-ap=${k}]`, box).value = x[k] || (k === 'kind' ? 'flat' : '');
    close(); sync();
    const next = !x.house ? '#ap-house' : x.source === 'history' ? '#ap-intercom' : $('#ap-entrance', box).offsetParent ? '#ap-entrance' : '#ap-intercom';
    $(next, box)?.focus();
  };
  const ask = async () => {
    const q = street.value.trim(), my = ++seq;
    if (q.length < 3) { items = []; hint.textContent = ''; return close(); }
    hint.textContent = 'Ищем адрес…';
    try {
      const r = await api('GET', `/address/suggest?q=${encodeURIComponent(q)}&city=${encodeURIComponent($('#ap-city', box).value)}`, undefined, { timeout: 4000, retry: false });
      if (my !== seq) return;
      items = r.items; active = -1; draw();
      hint.textContent = r.warning || (r.provider === 'off' && !items.length ? 'Подсказки 2GIS не подключены — введите адрес вручную' : !items.length ? 'Ничего не нашли — проверьте написание или введите адрес вручную' : '');
    } catch { if (my === seq) { items = []; close(); hint.textContent = 'Подсказки недоступны — введите адрес вручную'; } }
  };
  box.addEventListener('input', e => { if (!e.target.dataset.ap) return; sync(); if (e.target === street) { clearTimeout(timer); timer = setTimeout(ask, 300); } });
  box.addEventListener('change', e => { if (e.target.dataset.ap === 'city' || e.target.dataset.ap === 'kind') sync(); });
  street.addEventListener('keydown', e => {
    if (list.classList.contains('hide')) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); active = (active + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; draw(); }
    else if (e.key === 'Enter' && active >= 0) { e.preventDefault(); pick(active); }
    else if (e.key === 'Escape') { e.preventDefault(); clearTimeout(timer); seq++; close(); }
  });
  list.addEventListener('mousedown', e => e.preventDefault()); // не терять фокус поля до выбора
  list.addEventListener('click', e => { const li = e.target.closest('[data-i]'); if (li) pick(+li.dataset.i); });
  street.addEventListener('blur', () => { clearTimeout(timer); seq++; setTimeout(close, 150); });
  form.addEventListener('addr:reset', () => { const p = hParts.value ? JSON.parse(hParts.value) : splitAddr(hAddr.value); for (const k of AP) { const el = $(`[data-ap=${k}]`, box); if (k === 'kind') el.value = p.kind || 'flat'; else if (k === 'city') { if (p.city) el.value = p.city; } else el.value = p[k] || ''; } sync(true); });
  if (hAddr.value && !hParts.value) { sync(); hint.textContent = 'Адрес разложен по полям автоматически — проверьте'; }
}
/* Состав из склада: в форме хранится [{item_id, qty}] (скрытое поле), название и цену сервер берёт со склада */
/* Услуги из справочника студии (PRD-3): строки «Оформление × 2 = 3 000 ₸», входят в расчётную цену букета.
   Цена услуги, уже сохранённой в заказе, не меняется при правке справочника — её держит сервер. */
const svcVal = svc => JSON.stringify((Array.isArray(svc) ? svc : []).map(x => ({ service_id: x.service_id, qty: +x.qty })));
const svcHtml = v => `<div class="fld" data-fld="svc" style="grid-column:1/-1"><input type="hidden" data-f="svc" value="${esc(svcVal(v.svc))}" data-saved="${esc(JSON.stringify(v.svc || []))}">
  <span class="lbl" id="svc-l">Услуги <span class="muted">— входят в цену букета</span></span><div id="svc-box" class="lines" role="group" aria-labelledby="svc-l"></div><div class="chips svc-add" id="svc-add"></div></div>`;
function bindSvc(form) {
  const hidden = $('[data-f=svc]', form), box = $('#svc-box', form), add = $('#svc-add', form);
  const saved = Object.fromEntries(JSON.parse(hidden.dataset.saved || '[]').map(x => [x.service_id, x]));
  let rows = JSON.parse(hidden.value || '[]'), cat = [], loaded = false;
  const info = id => saved[id] || cat.find(x => x.id === id) || {};
  const total = () => rows.reduce((a, r) => a + (info(r.service_id).price || 0) * (r.qty || 0), 0);
  const sync = (fireInput = true) => {
    form.dataset.svcTotal = total(); hidden.value = svcVal(rows);
    if (fireInput) hidden.dispatchEvent(new Event('input', { bubbles: true }));
    form.dispatchEvent(new Event('svc:changed'));
  };
  const draw = () => {
    box.innerHTML = rows.map((r, i) => { const x = info(r.service_id); return `<div class="line svc-line" data-s="${i}"><span class="svc-name">${esc(x.name || 'Услуга')}</span>
      <input data-sv="qty" type="number" min="1" max="99" inputmode="numeric" value="${r.qty || ''}" aria-label="Количество: ${esc(x.name || 'услуга')}">
      <span class="line-sum">${x.price != null && r.qty ? money(x.price * r.qty) : ''}</span><button type="button" class="btn sm ghost" data-sv="del" aria-label="Убрать услугу ${esc(x.name || '')}">×</button></div>`; }).join('');
    const free = cat.filter(x => !rows.some(r => r.service_id === x.id));
    add.innerHTML = !loaded ? '' : free.map(x => `<button type="button" class="chip" data-sadd="${x.id}">+ ${esc(x.name)} <span class="muted">${money(x.price)}</span></button>`).join('')
      + (!cat.length ? `<span class="muted small">${S.user.role === 'director' ? 'Справочник услуг пуст — <a href="#services">добавить услуги</a>' : 'Услуг в справочнике нет — их добавляет директор'}</span>` : '');
  };
  box.addEventListener('input', e => {
    if (e.target.dataset.sv !== 'qty') return; const i = +e.target.closest('[data-s]').dataset.s;
    rows[i].qty = Math.max(0, Math.min(99, parseInt(e.target.value, 10) || 0));
    const x = info(rows[i].service_id); $('.line-sum', e.target.closest('[data-s]')).textContent = x.price != null && rows[i].qty ? money(x.price * rows[i].qty) : '';
    sync();
  });
  box.addEventListener('click', e => { const d = e.target.closest('[data-sv=del]'); if (!d) return; rows.splice(+d.closest('[data-s]').dataset.s, 1); draw(); sync(); add.querySelector('button')?.focus(); });
  add.addEventListener('click', e => {
    const b = e.target.closest('[data-sadd]'); if (!b) return;
    rows.push({ service_id: b.dataset.sadd, qty: 1 }); draw(); sync(); $$('[data-sv=qty]', box).at(-1)?.select();
  });
  form.addEventListener('svc:reset', () => { rows = JSON.parse(hidden.value || '[]'); draw(); sync(false); });
  form.dataset.svcTotal = total();
  draw();
  api('GET', '/services?active=1').then(r => { cat = r.services; loaded = true; draw(); sync(false); }).catch(() => { add.innerHTML = '<span class="muted small">Справочник услуг не загрузился</span>'; });
}
const linesVal = lines => JSON.stringify((Array.isArray(lines) ? lines : []).map(x => ({ item_id: x.item_id, qty: +x.qty })));
const linesText = lines => (lines || []).map(x => `${x.name} × ${x.qty}${x.unit ? ' ' + x.unit : ''}`).join(', ');
const itemsText = o => [linesText(o.lines), o.items].filter(Boolean).join('. ');
/* Поиск позиции склада по любой части названия и по другим названиям: «гв», «диантус», «роз бел» */
const normQ = s => String(s || '').toLowerCase().replace(/ё/g, 'е');
function findStock(list, q) {
  const ws = normQ(q).split(/[\s,]+/).filter(Boolean);
  if (!ws.length) return [...list].sort((a, b) => a.name.localeCompare(b.name, 'ru'));
  return list.map(s => {
    const nm = normQ(s.name), hay = `${nm} ${normQ(s.aliases)}`;
    if (!ws.every(w => hay.includes(w))) return null;
    return [nm.startsWith(ws[0]) ? 0 : ` ${nm}`.includes(` ${ws[0]}`) ? 1 : nm.includes(ws[0]) ? 2 : 3, s];
  }).filter(Boolean).sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name, 'ru')).map(x => x[1]);
}
/* Свободно = остаток − резерв (открытые заказы, ещё не списанные со склада). Свой заказ при правке не считается чужим резервом */
const freeOf = (it, own = 0) => (it.free ?? it.qty) + own;
const shortText = (it, qty, own = 0) => qty > it.qty ? `На складе только ${it.qty} ${esc(it.unit)}`
  : qty > freeOf(it, own) ? `Свободно только ${Math.max(0, freeOf(it, own))} из ${it.qty} ${esc(it.unit)}: остальное обещано в другие заказы. Сохранить можно` : '';
function bindLines(form, saved = [], reserving = false) {
  const hidden = $('[data-f=lines]', form), sumEl = $('#lines-sum', form), price = $('#f-price', form), hint = $('#price-hint', form);
  const boxes = { flower: $('#lines-box', form), material: $('#mat-box', form) };
  let stock = [], rows = JSON.parse(hidden.value || '[]'), loaded = false;
  const named = Object.fromEntries((saved || []).map(x => [x.item_id, x]));
  const own = {}; if (reserving) for (const x of saved || []) own[x.item_id] = (own[x.item_id] || 0) + (+x.qty || 0);
  const warnOf = r => { const it = item(r.item_id); return it && r.qty ? shortText(it, r.qty, own[it.id]) : ''; };
  const item = id => stock.find(i => i.id === id);
  const kindOf = r => item(r.item_id)?.kind || named[r.item_id]?.kind || r.kind || 'flower';
  const nameOf = r => item(r.item_id)?.name || named[r.item_id]?.name || '';
  const bonus = () => +$('#f-bonus_used', form)?.value || 0;
  const packPrice = () => +$('[data-f=pack_price]', form)?.value || 0;
  // цветы по ценам склада; материалы (лента, бумага) списываются, но в цену не входят
  const total = () => rows.filter(r => kindOf(r) === 'flower').reduce((a, r) => a + (item(r.item_id)?.price || named[r.item_id]?.price || 0) * (r.qty || 0), 0);
  const svcSum = () => +form.dataset.svcTotal || 0;
  const calc = () => total() + packPrice() + svcSum();
  // auto — цена букета равна расчётной (цветы + упаковка) и пересчитывается сама; изменить её можно только кнопкой «Изменить цену»
  let auto = !price.value || (+price.value || 0) + bonus() === calc(), fromPct = false, following = false;
  const fire = el => el.dispatchEvent(new Event('input', { bubbles: true }));
  const rowHtml = (r, i) => {
    const it = item(r.item_id), gone = r.item_id && !it && loaded, short = warnOf(r), k = kindOf(r), what = k === 'flower' ? 'Цветок' : 'Материал';
    return `<div class="line" data-i="${i}"><div class="pick"><input data-li="item" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="pk-${i}" aria-label="${what} ${i + 1}"
        placeholder="${k === 'flower' ? 'Начните вводить: роза, гвоздика…' : 'Лента, бумага, коробка…'}" data-picked="${r.item_id ? 1 : ''}" value="${esc(r.item_id ? nameOf(r) : r.q || '')}" autocomplete="off"><ul class="pick-list hide" id="pk-${i}" role="listbox" aria-label="${what}: найдено на складе"></ul></div>
      <input data-li="qty" type="number" min="1" max="999" inputmode="numeric" value="${r.qty || ''}" aria-label="Количество" placeholder="${esc(it?.unit || 'шт')}">
      <span class="line-sum">${k === 'flower' && it?.price && r.qty ? money(it.price * r.qty) : ''}</span><button type="button" class="btn sm ghost" data-li="del" aria-label="Убрать позицию">×</button>
      ${gone ? '<div class="line-warn">Этой позиции больше нет на складе — выберите другую</div>' : !r.item_id && r.q ? '<div class="line-warn">Выберите позицию из списка</div>' : short ? `<div class="line-warn">${short}</div>` : ''}</div>`;
  };
  const draw = () => {
    for (const k of ['flower', 'material']) boxes[k].innerHTML = rows.map((r, i) => (kindOf(r) === k ? rowHtml(r, i) : '')).join('');
    paintSum();
  };
  const priceHint = (mode, html) => {
    if (hint.dataset.mode !== mode) {
      hint.dataset.mode = mode;
      hint.innerHTML = mode === 'auto' ? '<div class="row"><span id="ph-t"></span><button type="button" class="btn sm" id="price-change">Изменить цену</button></div>'
        : mode === 'own' ? `<div class="row"><span id="ph-t"></span><label class="pct">или скидка <input id="price-pct" type="number" min="0" max="100" inputmode="numeric" placeholder="0" aria-label="Скидка от расчётной цены, %"> %</label><button type="button" class="btn sm" id="price-reset">Вернуть расчётную</button></div>`
          : '';
    }
    const t = $('#ph-t', hint); if (t) t.innerHTML = html;
  };
  const paintSum = () => {
    const t = total(), pk = packPrice(), sv = svcSum(), c = t + pk + sv, p = (+price.value || 0) + bonus();
    form.dataset.linesTotal = t; form.dataset.calcPrice = c;
    const flowers = rows.some(r => r.item_id && kindOf(r) === 'flower');
    sumEl.innerHTML = !flowers ? '<span class="muted">Найдите цветы по названию — посчитаем цену по розничным ценам склада. При сборке всё спишется со склада.</span>' : `По цветам: <b>${money(t)}</b>`;
    price.readOnly = auto && c > 0;
    if (!c) return priceHint('none', '');
    const pp = [t && `цветы ${money(t)}`, pk && `упаковка ${money(pk)}`, sv && `услуги ${money(sv)}`].filter(Boolean), parts = pp.join(' + ');
    if (auto) priceHint('auto', `<span class="muted">Расчётная: ${parts}${pp.length > 1 ? ` = <b>${money(c)}</b>` : ''}</span>`);
    else priceHint('own', `${p ? pvlHtml(pvl(p, c)) : ''} <span class="muted">расчётная ${money(c)}</span>`);
  };
  // в режиме «расчётная» цена следует за составом и упаковкой
  const follow = () => { if (auto && calc() > 0 && (+price.value || 0) + bonus() !== calc()) { price.value = Math.max(0, calc() - bonus()); following = true; fire(price); following = false; } paintSum(); };
  const sync = () => {
    hidden.value = linesVal(rows.filter(r => r.item_id && r.qty > 0));
    fire(hidden);
    follow();
  };
  // ---- поиск позиции склада ----
  let open = -1, found = [], active = -1;
  const listOf = i => $(`#pk-${i}`, form), inputOf = i => $(`.line[data-i="${i}"] [data-li=item]`, form);
  const closeList = () => {
    if (open < 0) return; const l = listOf(open), inp = inputOf(open);
    l?.classList.add('hide'); inp?.setAttribute('aria-expanded', 'false'); inp?.removeAttribute('aria-activedescendant'); open = -1; active = -1;
  };
  const showList = (i, q) => {
    const k = kindOf(rows[i]), l = listOf(i), inp = inputOf(i); if (!l) return;
    if (open !== i) closeList();
    found = loaded ? findStock(stock.filter(s => (s.kind || 'flower') === k), q).slice(0, 40) : [];
    active = found.length && q ? 0 : -1; open = i;
    const ql = normQ(q).split(/[\s,]+/).filter(Boolean);
    l.innerHTML = !loaded ? '<li class="none">Склад загружается…</li>' : found.length ? found.map((s, n) => {
      const byAlias = ql.length && !ql.every(w => normQ(s.name).includes(w)) && s.aliases;
      return `<li role="option" id="pk-${i}-${n}" data-n="${n}" aria-selected="${n === active}"><b>${esc(s.name)}${byAlias ? `<small>также: ${esc(s.aliases)}</small>` : ''}</b><span>${s.qty > 0 ? (s.reserved ? `свободно ${Math.max(0, freeOf(s, own[s.id]))} из ${s.qty} ${esc(s.unit)}` : `${s.qty} ${esc(s.unit)}`) : 'нет в наличии'}${k === 'flower' && s.price ? ` · ${money(s.price)}` : ''}</span></li>`;
    }).join('') : `<li class="none">Ничего не нашли${q ? ` по «${esc(q)}»` : ''}. Добавьте позицию на складе или опишите букет текстом</li>`;
    l.classList.remove('hide'); inp.setAttribute('aria-expanded', 'true');
    if (active >= 0) inp.setAttribute('aria-activedescendant', `pk-${i}-${active}`); else inp.removeAttribute('aria-activedescendant');
  };
  const moveActive = d => {
    if (!found.length) return; active = (active + d + found.length) % found.length;
    $$('[role=option]', listOf(open)).forEach(li => li.setAttribute('aria-selected', +li.dataset.n === active));
    const li = $(`#pk-${open}-${active}`, form); li?.scrollIntoView({ block: 'nearest' }); inputOf(open).setAttribute('aria-activedescendant', li?.id || '');
  };
  const pick = (i, s) => {
    closeList(); rows[i].item_id = s.id; rows[i].q = ''; if (!rows[i].qty) rows[i].qty = 1;
    draw(); sync(); const q = $(`.line[data-i="${i}"] [data-li=qty]`, form); q?.focus(); q?.select();
  };
  const onInput = e => {
    const line = e.target.closest('.line'); if (!line) return; const i = +line.dataset.i;
    if (e.target.dataset.li === 'item') {
      const had = rows[i].item_id; rows[i].q = e.target.value; rows[i].item_id = ''; e.target.dataset.picked = '';
      $('.line-sum', line).textContent = ''; $('.line-warn', line)?.remove();
      showList(i, e.target.value); if (had) sync();
      return;
    }
    if (e.target.dataset.li !== 'qty') return;
    rows[i].qty = Math.max(0, Math.min(999, parseInt(e.target.value, 10) || 0));
    const it = item(rows[i].item_id);
    $('.line-sum', line).textContent = kindOf(rows[i]) === 'flower' && it?.price && rows[i].qty ? money(it.price * rows[i].qty) : '';
    $('.line-warn', line)?.remove();
    const w = warnOf(rows[i]); if (w) line.insertAdjacentHTML('beforeend', `<div class="line-warn">${w}</div>`);
    sync();
  };
  const onKey = e => {
    if (e.target.dataset.li !== 'item') return; const i = +e.target.closest('.line').dataset.i;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (open !== i) showList(i, rows[i].item_id ? '' : e.target.value); else moveActive(e.key === 'ArrowDown' ? 1 : -1); }
    else if (e.key === 'Enter' && open === i && active >= 0) { e.preventDefault(); pick(i, found[active]); }
    else if (e.key === 'Escape' && open === i) { e.preventDefault(); e.stopPropagation(); closeList(); }
  };
  const onClick = e => {
    const li = e.target.closest('[role=option]');
    if (li) { pick(+li.closest('.line').dataset.i, found[+li.dataset.n]); return; }
    const inp = e.target.closest('[data-li=item]');
    if (inp) { const i = +inp.closest('.line').dataset.i; if (open !== i) { showList(i, rows[i].item_id ? '' : inp.value); if (rows[i].item_id) inp.select(); } return; }
    const d = e.target.closest('[data-li=del]'); if (!d) return; closeList(); rows.splice(+d.closest('.line').dataset.i, 1); draw(); sync();
  };
  for (const b of Object.values(boxes)) {
    b.addEventListener('input', onInput); b.addEventListener('keydown', onKey); b.addEventListener('click', onClick);
    b.addEventListener('mousedown', e => { if (e.target.closest('.pick-list')) e.preventDefault(); }); // не терять фокус поля до выбора
    b.addEventListener('focusin', e => { if (e.target.dataset.li === 'item') { const i = +e.target.closest('.line').dataset.i; if (open !== i) showList(i, rows[i].item_id ? '' : e.target.value); } });
    b.addEventListener('focusout', e => { if (e.target.dataset.li === 'item') { const idx = +e.target.closest('.line').dataset.i; setTimeout(() => { if (open === idx && document.activeElement !== inputOf(idx)) closeList(); if (e.target.isConnected && document.activeElement !== e.target) { const line = e.target.closest('.line'); if (line && !rows[+line.dataset.i]?.item_id && e.target.value.trim() && !$('.line-warn', line)) line.insertAdjacentHTML('beforeend', '<div class="line-warn">Выберите позицию из списка</div>'); } }, 150); } });
  }
  const add = kind => { closeList(); rows.push({ item_id: '', qty: 0, kind }); draw(); $$('[data-li=item]', boxes[kind]).at(-1)?.focus(); };
  $('#line-add', form).onclick = () => add('flower');
  $('#mat-add', form).onclick = () => add('material');
  // «Изменить цену»: своя цена или скидка в % от расчётной; «Вернуть расчётную» — снова по составу. Изменение пишется в историю заказа
  hint.addEventListener('click', e => {
    if (e.target.id === 'price-change') { auto = false; paintSum(); price.focus(); price.select(); }
    if (e.target.id === 'price-reset') { auto = true; const p = $('#price-pct', hint); if (p) p.value = ''; follow(); price.focus(); }
  });
  hint.addEventListener('input', e => {
    if (e.target.id !== 'price-pct') return;
    const pc = Math.max(0, Math.min(100, parseFloat(String(e.target.value).replace(',', '.')) || 0));
    fromPct = true; price.value = Math.max(0, Math.round(calc() * (100 - pc) / 100) - bonus()); fire(price); fromPct = false;
  });
  price.addEventListener('input', () => {
    // своя цена, введённая вручную (или скидка постоянного клиента) — режим «своя»; совпала с расчётной — снова «расчётная»
    const c = calc();
    if (!following && (c > 0 ? (+price.value || 0) + bonus() !== c : price.value !== '')) auto = false;
    if (!fromPct) { const p = $('#price-pct', hint); if (p && document.activeElement !== p) p.value = ''; }
    paintSum();
  });
  form.addEventListener('bonus:changed', paintSum);
  form.addEventListener('pack:changed', follow);
  form.addEventListener('svc:changed', follow);
  form.addEventListener('lines:reset', () => { rows = JSON.parse(hidden.value || '[]'); draw(); });
  const loadStock = () => api('GET', '/stock' + (form.dataset.branch ? '?branch=' + form.dataset.branch : '')).then(r => { stock = r.items; loaded = true; draw(); follow(); }).catch(() => { sumEl.textContent = 'Склад не загрузился — состав можно описать текстом'; });
  form.addEventListener('branch:changed', () => { rows = rows.filter(r => !r.item_id); loaded = false; draw(); loadStock(); });
  document.addEventListener('click', e => { if (open >= 0 && !e.target.closest('.pick')) closeList(); });
  loadStock();
  draw();
}
/* Цена продажи к сумме по составу: наценка или скидка. Сервер считает так же (rules.price_vs_lines) */
const pvl = (sale, lines) => (lines ? { diff: sale - lines, pct: Math.round((sale - lines) * 1000 / lines) / 10 } : null);
const pctText = n => String(Math.abs(n)).replace('.', ',');
const pvlHtml = x => (!x ? '' : !x.diff ? '<span class="pvl eq">по цене состава</span>'
  : x.diff > 0 ? `<span class="pvl up">наценка +${pctText(x.pct)} % (+${money(x.diff)})</span>` : `<span class="pvl down">скидка −${pctText(x.pct)} % (−${money(-x.diff)})</span>`);
/* Постоянный клиент: по телефону заказчика — личная скидка и бонусы. Ничего не меняется само: скидку и бонусы применяет менеджер */
function bindLoyalty(form) {
  const phone = $('#f-phone', form), price = $('#f-price', form), bonus = $('#f-bonus_used', form), box = $('#loyal', form), bbox = $('#bonus-box', form);
  if (!phone || !price || !bonus) return;
  const bonus0 = +form.dataset.bonus0 || 0; // уже списано в этом заказе (при правке) — тоже доступно
  let info = null, seq = 0, t, prevBonus = +bonus.value || 0;
  const fire = el => el.dispatchEvent(new Event('input', { bubbles: true }));
  const gross = () => (+price.value || 0) + (+bonus.value || 0);
  const cap = () => (info ? Math.floor(gross() * info.loyalty.bonus_max_pct / 100) : 0);
  const avail = () => (info ? info.client.bonus : 0) + bonus0;
  const draw = () => {
    if (!info) { box.classList.add('hide'); box.innerHTML = ''; if (!bonus0) bbox.classList.add('hide'); return; }
    const c = info.client, can = Math.min(avail(), cap());
    const parts = [`<b>Постоянный клиент</b> · ${c.orders_count} ${plural(c.orders_count, 'заказ', 'заказа', 'заказов')}`];
    if (c.discount_pct) parts.push(`личная скидка ${c.discount_pct} % <button type="button" class="btn sm" data-disc="${c.discount_pct}">Применить −${c.discount_pct} %</button>`);
    if (avail()) parts.push(`бонусов ${pts(avail())}${can ? ` <button type="button" class="btn sm" data-bmax>Списать ${money(can)}</button>` : ` <span class="muted">(сначала укажите сумму)</span>`}`);
    else if (info.loyalty.enabled) parts.push('<span class="muted">бонусов пока нет</span>');
    box.innerHTML = parts.join(' · '); box.classList.toggle('hide', !c.orders_count && !c.discount_pct && !avail());
    bbox.classList.toggle('hide', !avail() && !bonus0);
  };
  const look = async () => {
    const d = phone.value.replace(/\D/g, ''), my = ++seq;
    if (d.length !== 11) { info = null; draw(); return; }
    try { const r = await api('GET', '/client-lookup?phone=' + d, undefined, { retry: false, timeout: 5000 }); if (my === seq) { info = r.client ? r : null; draw(); } }
    catch { /* подсказка необязательна: без неё заказ сохраняется как обычно */ }
  };
  phone.addEventListener('input', () => { clearTimeout(t); t = setTimeout(look, 350); });
  // бонусы уменьшают сумму к оплате; цена букета (сумма + бонусы) остаётся прежней
  bonus.addEventListener('input', () => {
    const b = Math.max(0, parseInt(bonus.value, 10) || 0), g = (+price.value || 0) + prevBonus;
    price.value = Math.max(0, g - b); prevBonus = b; fire(price); form.dispatchEvent(new Event('bonus:changed')); draw();
  });
  price.addEventListener('input', () => { if (info) draw(); });
  box.addEventListener('click', e => {
    const dsc = e.target.closest('[data-disc]'), bm = e.target.closest('[data-bmax]');
    if (dsc) {
      const pct = +dsc.dataset.disc, base = +form.dataset.calcPrice || gross();
      if (!base) { toast('Сначала укажите сумму или состав', 'bad'); price.focus(); return; }
      const g = Math.round(base * (100 - pct) / 100);
      price.value = Math.max(0, g - (+bonus.value || 0)); fire(price); form.dispatchEvent(new Event('bonus:changed'));
      toast(`Скидка ${pct} %: ${money(base)} → ${money(g)}`, 'good');
    }
    if (bm) { bonus.value = Math.min(avail(), cap()); fire(bonus); bonus.focus(); }
  });
  if (phone.value) look();
}
function bindOrderForm(root, saved, reserving = false) {
  const form = $('#form', root);
  const fb = $('#f-branch', root);
  if (fb) fb.onchange = () => { form.dataset.branch = fb.value; form.dispatchEvent(new Event('branch:changed')); toast(`Склад точки «${brName(fb.value)}»: состав выберите заново`); };
  bindDays(root);
  bindPack(form);
  bindSvc(form);
  bindLines(form, saved, reserving);
  bindAddr(form);
  bindLoyalty(form);
  const pressed = name => $(`[data-seg="${name}"] [aria-pressed="true"]`, form)?.dataset.val;
  const setSeg = (name, val) => {
    $$(`[data-seg="${name}"] button`, form).forEach(b => b.setAttribute('aria-pressed', b.dataset.val === val));
    if (name === 'rcp') $('#rcp-box', form).classList.toggle('hide', val !== 'other');
    if (name === 'delivery') { $('[data-f=delivery]', form).value = val; $('#addr-box', form).classList.toggle('hide', val === 'pickup'); }
  };
  const fire = el => el.dispatchEvent(new Event('input', { bubbles: true }));
  form.addEventListener('click', e => {
    const b = e.target.closest('[data-seg] button');
    if (b) { const name = b.closest('[data-seg]').dataset.seg; setSeg(name, b.dataset.val); if (name === 'rcp' && b.dataset.val === 'other') $('#f-recipient_name', form).focus(); fire($('[data-f=delivery]', form)); }
    const pm = e.target.closest('[data-pm]');
    if (pm) { const h = $('#f-pay_method', form), on = h.value !== pm.dataset.pm; h.value = on ? pm.dataset.pm : '';
      $$('[data-pm]', form).forEach(x => { const sel = on && x === pm; x.classList.toggle('on', sel); x.setAttribute('aria-pressed', sel); }); fire(h); }
    const q = e.target.closest('[data-pq]');
    if (q) { const paid = $('#f-paid', form); paid.value = q.dataset.pq === 'full' ? $('#f-price', form).value : ''; fire(paid); }
  });
  const sum = () => {
    const price = +$('#f-price', form).value || 0, paid = +$('#f-paid', form).value || 0, box = $('#paysum', form);
    if (!price && !paid) { box.innerHTML = '<span class="muted">Укажите сумму заказа и сколько клиент уже внёс</span>'; return; }
    if (paid > price) { box.innerHTML = '<span class="neg"><b>Внесено больше суммы заказа.</b> Проверьте цифры.</span>'; return; }
    const st = payStatus(price, paid), bonus = +$('#f-bonus_used', form)?.value || 0, pmv = $('#f-pay_method', form)?.value;
    $$('[data-pm]', form).forEach(x => { const on = x.dataset.pm === pmv; x.classList.toggle('on', on); x.setAttribute('aria-pressed', on); });
    const note = paid > 0 ? (pmv ? `<div class="small" style="margin-top:4px">При сохранении заказа запишется: получено <b>${money(paid)}</b> · ${esc(pmv)}. Отдельно нажимать ничего не нужно — деньги попадут в «Кассу».</div>`
      : '<div class="small neg" style="margin-top:4px">Выберите, как оплатили: Kaspi, наличные, карта или перевод.</div>') : '';
    box.innerHTML = `${payBadge({ pay: st, price, paid })}<span>${bonus ? `Цена ${money(price + bonus)} − бонусы ${money(bonus)} = к оплате <b>${money(price)}</b>. ` : ''}${st === 'Оплачено' ? 'Долга нет' : `Осталось получить: <b>${money(price - paid)}</b>`}${note}</span>`;
  };
  form.addEventListener('input', sum); sum();
  return { pressed, setSeg };
}
/* Значения формы для API: скрытые разделы не отправляем «как есть», а очищаем */
function collectOrder(root) {
  const form = $('#form', root); if (!form) return {}; // страницу уже сменили (отложенная проверка дублей)
  const v = collect(form);
  if ($('[data-seg="rcp"] [aria-pressed="true"]', root)?.dataset.val !== 'other') { v.recipient_name = ''; v.recipient_phone = ''; }
  if (v.delivery === 'pickup') { v.addr = ''; v.addr_parts = '{}'; }
  if (v.paid === '') v.paid = '0';
  if (v.bonus_used === '') v.bonus_used = '0';
  return v;
}
/* Строки формы → тело запроса API (состав со склада — массивом) */
const orderBody = v => {
  const b = { ...v };
  if ('lines' in b) b.lines = JSON.parse(b.lines || '[]');
  if ('svc' in b) b.svc = JSON.parse(b.svc || '[]');
  if ('addr_parts' in b) { if (b.addr_parts) b.addr_parts = JSON.parse(b.addr_parts); else delete b.addr_parts; }
  return b;
};
function dupBanner(root, dups) {
  const box = $('#dup', root);
  if (!box) return;
  box.innerHTML = dups.length ? `<div class="alert warn"><b>Похожий заказ уже есть</b>${dups.map(d => `<a href="#order/${d.id}" target="_blank" rel="noopener">№${d.number} · ${esc(d.name)} · ${d.due_time}</a>`).join('<br>')}<div class="small" style="margin-top:4px">Если это тот же заказ, не создавайте второй: откройте существующий и поправьте его.</div></div>` : '';
}
function watchDuplicates(root, excludeId) {
  let timer, seq = 0;
  const check = async () => {
    const v = collectOrder(root); const my = ++seq;
    if (!v.due_date || !v.due_time || (!v.addr && v.phone.replace(/\D/g, '').length < 11)) return dupBanner(root, []);
    try { const r = await api('POST', '/orders/check-duplicates', { ...v, exclude_id: excludeId }, { retry: false }); if (my === seq) dupBanner(root, r.duplicates); } catch { /* подсказка необязательна */ }
  };
  root.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(check, 600); });
  return check;
}

/* ---------- вход ---------- */
pages.login = async () => {
  if (!S.cfg) { try { S.cfg = await api('GET', '/config'); } catch { /* покажем форму, повторим позже */ } }
  let mode = 'login';
  const draw = () => {
    $('#app').innerHTML = `<div class="login"><div class="box"><div class="card">
      <div class="login-lang">${I18N.picker('lang-login')}</div><div class="logo-big">${LOGO}</div><h1>Лотос CRM</h1><p class="lead">Заказы, сборка букетов, клиенты, склад и финансы цветочной студии</p>
      ${S.cfg?.demo !== false ? `<div class="stack"><p class="small muted" style="text-align:center">Попробовать без регистрации. Данные демо-студии общие для всех тестировщиков.</p>
        <button class="btn pri big" id="d-manager">Войти как менеджер</button><button class="btn big" id="d-florist">Войти как флорист</button><button class="btn big" id="d-director">Войти как директор</button></div><div class="sep">или</div>` : ''}
      <form id="lf" novalidate>${mode === 'login' ? `
        <div class="fld" data-fld="email"><label for="l-email">Почта</label><input id="l-email" name="email" type="email" autocomplete="username" placeholder="name@mail.kz"></div>
        <div class="fld" data-fld="password"><label for="l-pw">Пароль</label><input id="l-pw" name="password" type="password" autocomplete="current-password"></div>
        <button class="btn pri big" type="submit">Войти</button>
        <p class="small muted" style="text-align:center;margin-top:12px">Нет студии? <a href="#login" id="to-reg">Создать студию</a></p>` : `
        <div class="fld" data-fld="studio"><label for="r-studio">Название студии</label><input id="r-studio" name="studio" placeholder="Например, «Лотос»"></div>
        <div class="fld" data-fld="name"><label for="r-name">Ваше имя</label><input id="r-name" name="name" autocomplete="name"></div>
        <div class="fld" data-fld="email"><label for="r-email">Почта</label><input id="r-email" name="email" type="email" autocomplete="username"></div>
        <div class="fld" data-fld="password"><label for="r-pw">Пароль (от 8 символов)</label><input id="r-pw" name="password" type="password" autocomplete="new-password"></div>
        <button class="btn pri big" type="submit">Создать студию</button>
        <p class="small muted" style="text-align:center;margin-top:12px"><a href="#login" id="to-login">У меня уже есть аккаунт</a></p>`}
        <div class="alert bad hide" id="lerr" role="alert" style="margin:12px 0 0"></div></form></div></div></div>`;
    const err = m => { const e = $('#lerr'); e.textContent = m; e.classList.toggle('hide', !m); };
    const finish = res => { setSession(res); go(home(), null, true); };
    $('#lang-login').onchange = e => I18N.set(e.target.value);
    for (const role of ['manager', 'florist', 'director']) {
      const b = $('#d-' + role); if (!b) continue;
      b.onclick = async () => {
        err(''); $$('.btn.big').forEach(x => x.disabled = true); busy(b, true, 'Готовим демо…');
        try { finish(await api('POST', '/auth/demo', { role }, { timeout: 25000 })); } catch (e) { err(errMsg(e)); busy(b, false); $$('.btn.big').forEach(x => x.disabled = false); }
      };
    }
    $('#to-reg')?.addEventListener('click', e => { e.preventDefault(); mode = 'reg'; draw(); });
    $('#to-login')?.addEventListener('click', e => { e.preventDefault(); mode = 'login'; draw(); });
    $('#lf').onsubmit = async e => {
      e.preventDefault(); err(''); fieldErrors($('#lf'), {});
      const body = Object.fromEntries(new FormData(e.target));
      const btn = $('button[type=submit]', e.target); busy(btn, true, 'Входим…');
      try { finish(await api('POST', mode === 'login' ? '/auth/login' : '/auth/register', body, { timeout: 20000 })); }
      catch (x) { busy(btn, false); if (x.fields && Object.keys(x.fields).length) fieldErrors($('#lf'), x.fields); else err(errMsg(x)); }
    };
  };
  draw();
};

/* ---------- первые шаги новой студии (PRD-6) ---------- */
const FIRST_STEPS = {
  order: ['#new', 'Создайте первый заказ', 'Вставьте сообщение клиента — имя, телефон, адрес и время подставятся сами'],
  team: ['#team', 'Пригласите сотрудника', 'Ссылка в WhatsApp — пароль сотрудник придумает сам'],
  stock: ['#stock', 'Заполните склад', 'Типовые цветы и материалы из шаблона — отметьте свои'],
  fixed: ['#fixed', 'Добавьте постоянный расход', 'Аренда, связь, интернет — каждый месяц попадут в финансы'],
  payroll: ['#payroll', 'Свяжите сотрудника с зарплатой', 'Оклад и процент — ведомость посчитается сама'],
};
async function firstStepsBox(box, my) {
  if (!box || S.user.role !== 'director' || !S.tenant.first_steps) return;
  let r; try { r = await api('GET', '/first-steps'); } catch { return; }
  if (stale(my)) return;
  if (r.hidden) { S.tenant.first_steps = false; return; }
  const all = r.done === r.total;
  box.innerHTML = `<section class="card fsteps" aria-labelledby="fs-h"><div class="fs-top"><div><h2 id="fs-h">${all ? 'Студия готова к работе' : 'Первые шаги'}</h2>
      <p class="muted small">${all ? 'Все шаги пройдены. Чек-лист можно скрыть.' : 'С чего начать. Отметка ставится сама, когда шаг сделан.'}</p></div>
      <div class="fs-prog"><b>${r.done} из ${r.total}</b><span class="fs-bar" role="progressbar" aria-label="Пройдено шагов" aria-valuemin="0" aria-valuemax="${r.total}" aria-valuenow="${r.done}"><i style="width:${Math.round(r.done / r.total * 100)}%"></i></span></div></div>
    <ol class="fs-list">${r.steps.map(s => { const [h, t, d] = FIRST_STEPS[s.key]; return `<li class="${s.done ? 'done' : ''}" data-step="${s.key}"><span class="fs-ic" aria-hidden="true">${s.done ? '✓' : ''}</span><div>${s.done ? `<b>${t}</b><span class="small muted">Готово</span>` : `<a href="${h}"><b>${t}</b></a><span class="small muted">${d}</span>`}</div></li>`; }).join('')}</ol>
    <div class="fs-foot"><button class="btn sm${all ? ' pri' : ''}" id="fs-hide" type="button">${all ? 'Скрыть чек-лист' : 'Скрыть'}</button></div></section>`;
  $('#fs-hide').onclick = async e => {
    busy(e.target, true);
    try { await api('POST', '/first-steps/hide', { hidden: true }); S.tenant.first_steps = false; box.innerHTML = ''; toast('Чек-лист скрыт', 'good'); }
    catch (x) { busy(e.target, false); toast(errMsg(x), 'bad'); }
  };
}
/* Одноразовая ссылка (приглашение или сброс пароля): показывается один раз, отправляется в WhatsApp или копируется */
function shareLinkModal(title, path, text, note) {
  const url = location.origin + path;
  modal({ title, body: `<p class="muted small">${note}</p><div class="fld"><label for="sl-url">Ссылка</label><input id="sl-url" readonly value="${esc(url)}"></div>
      <p class="small"><b>Ссылка показывается один раз</b> — отправьте или скопируйте её сейчас.</p>`,
    actions: [{ label: 'Отправить в WhatsApp', cls: 'pri', stay: true, onClick: () => { window.open('https://wa.me/?text=' + encodeURIComponent(text + '\n' + url), '_blank', 'noopener'); } },
      { label: 'Скопировать', stay: true, onClick: async () => { try { await navigator.clipboard.writeText(url); toast('Ссылка скопирована', 'good'); } catch { $('#sl-url').select(); toast('Выделите ссылку и скопируйте', 'bad'); } } },
      { label: 'Готово' }],
    onOpen: () => $('#sl-url').addEventListener('focus', e => e.target.select()) });
}
function pwModal() {
  modal({ title: 'Сменить пароль', body: `<form id="pwf" novalidate><div class="fld" data-fld="old"><label for="pw-old">Текущий пароль</label><input id="pw-old" name="old" type="password" autocomplete="current-password"></div>
      <div class="fld" data-fld="new"><label for="pw-new">Новый пароль (от 8 символов)</label><input id="pw-new" name="new" type="password" autocomplete="new-password"></div>
      <p class="muted small">На других телефонах и компьютерах нужно будет войти заново.</p><button type="submit" hidden></button></form>`,
    actions: [{ label: 'Отмена' }, { label: 'Сменить пароль', cls: 'pri', stay: true, onClick: async close => {
      const f = $('#pwf'); fieldErrors(f, {});
      try { const r = await api('POST', '/me/password', Object.fromEntries(new FormData(f)), { retry: false }); setSession(r); close(); toast('Пароль изменён', 'good'); }
      catch (x) { if (x.status === 422) fieldErrors(f, x.fields); else toast(errMsg(x), 'bad'); }
    } }],
    onOpen: () => { $('#pwf').onsubmit = e => { e.preventDefault(); $('#m-actions .btn.pri').click(); }; } });
}
/* Шаблон склада: типовые позиции студии в Казахстане, с другими названиями для поиска; цены — при первой накладной */
async function stockTemplateModal(onDone) {
  let r; try { r = await api('GET', '/first-steps/stock-template'); } catch (x) { toast(errMsg(x), 'bad'); return; }
  const grp = (k, h) => `<h3 class="tpl-h">${h}</h3><div class="tpl-grid">${r.items.filter(i => i.kind === k).map(i => `<label class="tpl-i${i.exists ? ' off' : ''}"><input type="checkbox" value="${esc(i.name)}" ${i.exists ? 'disabled checked' : 'checked'}><span><b>${esc(i.name)}</b>${i.exists ? '<span class="muted small">уже есть</span>' : i.aliases ? `<span class="muted small">${esc(i.aliases)}</span>` : ''}</span></label>`).join('')}</div>`;
  const boxes = () => $$('#m-body input[type=checkbox]:not(:disabled)');
  modal({ title: 'Склад из шаблона', body: `<p class="muted small">Отметьте, что продаёте. Позиции появятся с остатком 0 и без цен — их впишете при первой накладной. Другие названия помогают найти цветок в заказе.</p>
      <div class="row wrap" style="gap:8px;margin:10px 0"><button class="btn sm" type="button" id="tpl-all">Отметить все</button><button class="btn sm" type="button" id="tpl-none">Снять все</button><span class="muted small" id="tpl-n" aria-live="polite"></span></div>
      ${grp('flower', 'Цветы и зелень')}${grp('material', 'Материалы')}<div class="alert bad hide" id="merr" role="alert"></div>`,
    actions: [{ label: 'Отмена' }, { label: 'Добавить на склад', cls: 'pri', stay: true, onClick: async close => {
      const names = boxes().filter(x => x.checked).map(x => x.value), err = $('#merr');
      if (!names.length) { err.textContent = 'Отметьте хотя бы одну позицию'; err.classList.remove('hide'); return; }
      try {
        const x = await api('POST', '/first-steps/stock-template', { names, ...(S.branch ? { branch_id: S.branch } : {}) });
        close(); toast(`На склад добавлено: ${x.added.length} ${plural(x.added.length, 'позиция', 'позиции', 'позиций')}`, 'good'); onDone?.();
      } catch (e) { err.textContent = errMsg(e); err.classList.remove('hide'); }
    } }],
    onOpen: () => {
      const cnt = () => { const n = boxes().filter(x => x.checked).length; $('#tpl-n').textContent = `Отмечено: ${n}`; };
      $('#tpl-all').onclick = () => { boxes().forEach(x => x.checked = true); cnt(); };
      $('#tpl-none').onclick = () => { boxes().forEach(x => x.checked = false); cnt(); };
      $('#m-body').addEventListener('change', cnt); cnt();
    } });
}
/* Страница по ссылке без входа: приглашение сотрудника или новый пароль */
pages.link = async (kind, token) => {
  const box = inner => { $('#app').innerHTML = `<div class="login"><div class="box"><div class="card"><div class="logo-big">${LOGO}</div>${inner}</div></div></div>`; };
  const bad = m => { box(`<h1>Ссылка не работает</h1><p class="lead">${esc(m)}</p><a class="btn pri big" href="#login">Перейти ко входу</a>`); };
  box('<h1>Лотос CRM</h1><p class="lead">Проверяем ссылку…</p>');
  let r;
  try { r = await api('GET', '/auth/link/' + encodeURIComponent(token || ''), undefined, { retry: false }); }
  catch (e) { return bad(e.status === 404 ? e.message : errMsg(e)); }
  if (r.kind !== (kind === 'join' ? 'invite' : 'reset')) return bad('Ссылка недействительна. Попросите новую.');
  const inv = r.kind === 'invite';
  box(`<h1>${inv ? `Приглашение в «${esc(r.studio)}»` : 'Новый пароль'}</h1>
    <p class="lead">${inv ? `Роль — ${ROLE_RU[r.role].toLowerCase()}. Заполните поля и сразу войдёте в студию. Почта и пароль — для входа в следующий раз.` : `${esc(r.name)} · ${esc(r.email)}. После сохранения старый пароль перестанет работать, а на других устройствах нужно будет войти заново.`}</p>
    <form id="jf" novalidate>${inv ? `<div class="fld" data-fld="name"><label for="j-name">Ваше имя</label><input id="j-name" name="name" autocomplete="name" maxlength="80"></div>
      <div class="fld" data-fld="email"><label for="j-email">Почта (логин)</label><input id="j-email" name="email" type="email" autocomplete="username" placeholder="name@mail.kz"></div>` : `<input type="email" name="username" autocomplete="username" value="${esc(r.email)}" hidden>`}
      <div class="fld" data-fld="password"><label for="j-pw">${inv ? 'Пароль' : 'Новый пароль'} (от 8 символов)</label><input id="j-pw" name="password" type="password" autocomplete="new-password"></div>
      <button class="btn pri big" type="submit">${inv ? 'Войти в студию' : 'Сохранить и войти'}</button>
      <p class="small muted" style="text-align:center;margin-top:12px">Ссылка одноразовая и действует до ${fmtWhen(r.expires_at)}.</p>
      <div class="alert bad hide" id="lerr" role="alert" style="margin:12px 0 0"></div></form>`);
  $('#jf input:not([hidden])').focus();
  $('#jf').onsubmit = async e => {
    e.preventDefault(); const f = e.target, err = $('#lerr'); fieldErrors(f, {}); err.classList.add('hide');
    const body = Object.fromEntries(new FormData(f)); delete body.username; body.token = token;
    const b = $('button[type=submit]', f); busy(b, true, inv ? 'Входим…' : 'Сохраняем…');
    try {
      const res = await api('POST', inv ? '/auth/join' : '/auth/reset', body, { timeout: 20000, retry: false });
      setSession(res); history.replaceState(null, '', '#' + home()); toast(inv ? `Добро пожаловать в «${res.tenant.name}»` : 'Пароль сохранён', 'good'); route();
    } catch (x) {
      busy(b, false);
      if (x.status === 404) return bad(x.message);
      if (x.fields && Object.keys(x.fields).length) fieldErrors(f, x.fields); else { err.textContent = errMsg(x); err.classList.remove('hide'); }
    }
  };
};

/* ---------- доска заказов ---------- */
const COLS = ['new', 'assembling', 'ready', 'delivery', 'done'];
/* Неоплаченный заказ (флористу оплата не приходит — у него не подсвечиваем) */
const isDebt = o => !!o.pay && o.pay !== 'Оплачено' && o.status !== 'cancelled' && (o.price || 0) > 0;
const debtLeft = o => Math.max(0, (o.price || 0) - (o.paid || 0));
function orderCard(o, withDay) {
  const flags = [];
  if (o.question === 'open') flags.push(QUESTION_BADGE.open);
  if (!o.overdue && o.due_date === S.today) flags.push(dueBadge(o));
  if (o.unsent) flags.push('<span class="badge b-alert">Флорист не знает об изменениях</span>');
  else if (o.unread) flags.push('<span class="badge b-warn pulse">Флорист не прочитал</span>');
  else if (o.changed && ['new', 'assembling', 'ready'].includes(o.status)) flags.push('<span class="badge b-warn">Изменён</span>');
  if (o.overdue) flags.push('<span class="badge b-alert">Просрочен</span>');
  if (o.delivery === 'pickup') flags.push('<span class="badge b-pickup">Самовывоз</span>');
  const debt = isDebt(o), left = debtLeft(o);
  if (debt) flags.push(`<span class="badge b-unpaid">${o.pay === 'Предоплата' ? esc(payText(o)) : `Не оплачено · ${money(left)}`}</span>`);
  flags.push(`<span class="badge b-ch">${esc(o.channel)}</span>`);
  if (brTag(o.branch_id)) flags.push(brTag(o.branch_id));
  if (o.reopened) flags.push('<span class="badge b-reopen" title="Директор возвращал заказ из «Выполнен» — причина в истории">Был возвращён</span>');
  return `<a class="oc${debt ? ' debt' : ''}${debt && ['delivery', 'done'].includes(o.status) ? ' hot' : ''}" href="#order/${o.id}" data-id="${o.id}" draggable="false"><div class="row between"><span class="t">${o.due_time}${withDay ? `<span class="muted small" style="font-weight:500;margin-left:6px">${fmtDay(o.due_date)}</span>` : ''}</span><span class="num">№${o.number}</span></div>
    <div class="who">${esc(o.name)}</div>${o.recipient_name ? `<div class="to">Получатель: ${esc(o.recipient_name)}</div>` : ''}<div class="what">${esc(itemsText(o))}</div><div class="flags">${flags.join('')}</div></a>`;
}
pages.board = async (_, my) => {
  const f = S.board;
  view().innerHTML = `<div id="head"></div><div id="fsteps"></div><div id="rem"></div>
    <div class="toolbar"><div class="chips" id="dates">${[['today', 'Сегодня'], ['tomorrow', 'Завтра'], ['after', 'Послезавтра'], ['all', 'Все даты']].map(([k, l]) => `<button class="chip ${f.date === k ? 'on' : ''}" data-d="${k}">${l}</button>`).join('')}</div>
      <input class="search" type="search" id="q" placeholder="Поиск: заказчик, получатель, телефон, адрес, №" value="${esc(f.q)}" aria-label="Поиск по заказам">
      <select id="ch" aria-label="Канал"><option value="">Все каналы</option>${chans().map(c => `<option ${f.channel === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>
      <label class="chip ${f.changed ? 'on' : ''}" style="display:inline-flex;gap:6px;align-items:center;margin:0"><input type="checkbox" id="chg" ${f.changed ? 'checked' : ''} style="width:auto;min-height:0"> Только изменённые</label>
      <label class="chip chip-debt ${f.debt ? 'on' : ''}" style="display:inline-flex;gap:6px;align-items:center;margin:0"><input type="checkbox" id="debt" ${f.debt ? 'checked' : ''} style="width:auto;min-height:0"> Не оплачено <span id="debt-n"></span></label></div>
    <div id="list">${skeleton(3)}</div>`;
  firstStepsBox($('#fsteps'), my);
  const load = async () => {
    // поиск ищет по всем датам: клиент звонит про заказ, а менеджер не помнит, на какой он день
    const qs = new URLSearchParams({ date: f.q ? 'all' : f.date }); if (f.q) qs.set('q', f.q); if (f.channel) qs.set('channel', f.channel); if (f.changed) qs.set('changed', '1');
    if (S.branch) qs.set('branch', S.branch);
    const data = await api('GET', '/orders?' + qs);
    if (stale(my) || S.dragging) return; // во время перетаскивания доску не перерисовываем
    S.today = data.today; draw(data.orders);
    setCount('board', data.orders.filter(o => o.question === 'open').length);
    kaspiTick(() => load());
  };
  const draw = all => {
    last = all;
    const debts = all.filter(isDebt), sum = debts.reduce((a, o) => a + debtLeft(o), 0);
    $('#debt-n').textContent = debts.length ? `(${debts.length})` : '';
    const orders = f.debt ? debts : all;
    const by = s => orders.filter(o => o.status === s);
    const active = orders.filter(o => !['done', 'cancelled'].includes(o.status));
    $('#head').innerHTML = pageHead('Заказы', `${f.q ? 'Поиск по всем датам' : f.date === 'today' ? 'Сегодня' : f.date === 'tomorrow' ? 'Завтра' : f.date === 'after' ? `Послезавтра, ${fmtDay(addDays(S.today, 2)).toLowerCase()}` : 'Все даты'}: ${orders.length ? `${orders.length} · в работе ${active.length}` : 'пока пусто'}${debts.length ? ` · <span class="debt-sum">не оплачено ${debts.length} на ${money(sum)}</span>` : ''}`, '<a class="btn pri" href="#new">+ Новый заказ</a>');
    if (!orders.length) { $('#list').innerHTML = `<div class="card empty"><b>${f.debt && all.length ? 'Все заказы оплачены' : f.q || f.channel || f.changed ? 'Ничего не найдено' : 'Заказов пока нет'}</b>${f.debt && all.length ? 'Снимите фильтр «Не оплачено», чтобы увидеть все заказы.' : f.q || f.channel || f.changed ? 'Измените поиск или фильтры.' : 'Создайте первый заказ из сообщения клиента.'}<div style="margin-top:14px"><a class="btn pri" href="#new">Создать заказ</a></div></div>`; return; }
    const cancelled = by('cancelled');
    $('#list').innerHTML = `<p class="small muted dnd-hint">Карточку можно перетащить в соседнюю колонку${matchMedia('(pointer: coarse)').matches ? ' — нажмите и подержите' : ''}: «Принят» → «Сборка» отправляет флористу, дальше — доставка и выполнен.</p><div class="cols" id="cols">${COLS.map(s => `<section class="col" data-s="${s}" aria-label="${STATUS[s]}"><h3>${STATUS[s]} <span class="n">${by(s).length}</span></h3>${['delivery', 'done'].includes(s) && by(s).some(isDebt) ? `<div class="col-debt">не оплачено: ${money(by(s).filter(isDebt).reduce((a, o) => a + debtLeft(o), 0))}</div>` : ''}${by(s).map(o => orderCard(o, f.q || f.date === 'all' || o.due_date !== S.today)).join('') || '<p class="muted small" style="padding:6px">—</p>'}</section>`).join('')}</div>
      ${cancelled.length ? `<details style="margin-top:14px"><summary class="muted">Отменённые (${cancelled.length})</summary><div style="margin-top:10px;max-width:340px">${cancelled.map(o => orderCard(o, true)).join('')}</div></details>` : ''}`;
  };
  let last = [];
  // Перетаскивание между колонками: тот же путь, что кнопки на странице заказа (сервер проверяет переход)
  bindBoardDnd($('#list'), id => last.find(o => o.id === id), async o_to => {
    const [o, to] = o_to, how = moveAction(o, to);
    if (how.err) { toast(how.err, 'bad'); return; }
    const body = { ...(how.body || {}) };
    if (needsCard(o, to)) { if (!(await confirmCard(o))) return; body.card_ok = true; }
    if (how.close) { await closeOrder(o, body); await load().catch(() => {}); return; }
    if (how.confirm && !(await confirmMove(o))) return;
    try { await api('POST', `/orders/${o.id}${how.path}`, body); toast(how.ok, 'good'); }
    catch (e) { toast(errMsg(e), 'bad'); }
    await load().catch(() => {});
  });
  $('#dates').onclick = e => { const b = e.target.closest('[data-d]'); if (!b) return; f.date = b.dataset.d; $$('#dates .chip').forEach(x => x.classList.toggle('on', x === b)); $('#list').innerHTML = skeleton(3); load().catch(e => showErr(e)); };
  let t; $('#q').oninput = e => { f.q = e.target.value.trim(); clearTimeout(t); t = setTimeout(() => load().catch(showErr), 300); };
  $('#ch').onchange = e => { f.channel = e.target.value; load().catch(showErr); };
  $('#debt').onchange = e => { f.debt = e.target.checked; e.target.parentElement.classList.toggle('on', f.debt); draw(last); };
  $('#chg').onchange = e => { f.changed = e.target.checked; e.target.parentElement.classList.toggle('on', f.changed); load().catch(showErr); };
  const showErr = e => { $('#list').innerHTML = `<div class="errbox"><b>${esc(errMsg(e))}</b><div style="margin-top:12px"><button class="btn pri" id="retry">Повторить</button></div></div>`; $('#retry').onclick = () => { $('#list').innerHTML = skeleton(3); load().catch(showErr); }; };
  S.pollFn = load; startPoll(load, 10000);
  remindersBox($('#rem'), { compact: true }); // не ждём: доска важнее
  await load();
};

/* Куда можно перетащить заказ и что это значит. Остальное объясняем: «Собран» отмечает флорист после проверки 4 из 4 */
function moveAction(o, to) {
  if (o.status === 'new' && to === 'assembling') return { path: '/send', ok: `№${o.number} отправлен флористу` };
  if (to === 'delivery' && o.status === 'ready') return { path: '/status', body: { status: 'delivery' }, ok: `№${o.number} передан в доставку` };
  if (to === 'done' && ['ready', 'delivery'].includes(o.status)) return { close: true };
  if (to === 'ready' && ['new', 'assembling'].includes(o.status)) return { path: '/status', body: { status: 'ready' }, ok: `№${o.number}: букет собран` };
  if (to === 'done' || to === 'delivery') return { err: 'Сначала флорист должен собрать букет' };
  if (to === 'assembling' && o.status !== 'new') return { err: 'Заказ уже у флориста. Изменения отправляются со страницы заказа' };
  return { err: 'Назад по этапам заказ не переносится. Чтобы отменить, откройте заказ' };
}
const canMove = (o, to) => { const m = moveAction(o, to); return !!(m.path || m.close); };
/* Открытку подписывает и вкладывает менеджер: спрашиваем, когда собранный букет уходит из студии */
const needsCard = (o, to) => o.status === 'ready' && ['delivery', 'done'].includes(to) && !!(o.card || '').trim();
function confirmCard(o) {
  return new Promise(res => {
    let done = false; const fin = v => { if (!done) { done = true; res(v); } };
    modal({ title: 'Открытка вложена?', body: `<p>В заказе №${o.number} есть открытка. Подпишите её и вложите в букет, прежде чем отдать.</p><div class="card-text" style="margin-top:10px">${esc(o.card)}</div>`,
      actions: [{ label: 'Ещё нет', onClick: async () => fin(false) }, { label: 'Да, открытка вложена', cls: 'pri', onClick: async () => fin(true) }], onClose: () => fin(false) });
  });
}
/* «Выполнен» — последний шаг, его не отменить: спрашиваем, особенно если не всё оплачено */
/* Способ оплаты — кнопками в ряд: одно нажатие вместо списка */
const pmChips = (sel, attr = 'data-pm') => `<div class="chips pm-chips" role="group" aria-label="Как оплатили">${(S.cfg?.pay_methods || ['Kaspi', 'Наличные', 'Карта', 'Перевод']).map(m =>
  `<button type="button" class="chip ${sel === m ? 'on' : ''}" ${attr}="${esc(m)}" aria-pressed="${sel === m}">${esc(m)}</button>`).join('')}</div>`;
function bindPmChips(root, attr, onPick) {
  root.addEventListener('click', e => { const b = e.target.closest(`[${attr}]`); if (!b) return;
    $$(`[${attr}]`, root).forEach(x => { const on = x === b; x.classList.toggle('on', on); x.setAttribute('aria-pressed', on); }); onPick(b.getAttribute(attr)); });
}
/* Закрыть заказ: если оплачен не полностью — принять доплату или явно закрыть с долгом (причина обязательна) */
function closeOrder(o, base = {}) {
  const left = Math.max(0, (o.price || 0) - (o.paid || 0));
  return new Promise(res => {
    let fin = false, method = o.pay_method || 'Kaspi', debt = false;
    const end = v => { if (!fin) { fin = true; res(v); } };
    const send = async (body, close) => {
      try { const r = await api('POST', `/orders/${o.id}/status`, { ...base, status: 'done', ...body }); close(); toast(`№${o.number} выполнен`, 'good'); end(r); }
      catch (e) { $('#merr').textContent = e.fields?.reason || e.fields?.pay || errMsg(e); }
      return false;
    };
    if (!left) {
      modal({ title: `Заказ №${o.number} выполнен?`, body: `<p>${esc(o.name)} · ${esc(itemsText(o))}</p><p class="pos" style="margin-top:8px"><b>Оплачен полностью</b></p><div class="errtxt" id="merr" role="alert"></div>`,
        actions: [{ label: 'Нет', onClick: async () => end(null) }, { label: 'Да, выполнен', cls: 'pri', stay: true, onClick: close => send({}, close) }], onClose: () => end(null) });
      return;
    }
    // до открытия окна поля ещё нет — в нём будет весь остаток
    const label = () => { const a = $('#cl-amt') ? +$('#cl-amt').value || 0 : left; return a >= left ? `Принять ${money(a)} и закрыть` : a > 0 ? `Принять ${money(a)}, остаток в долг` : 'Закрыть с долгом'; };
    modal({ title: `Заказ №${o.number}: оплачен не полностью`,
      body: `<dl class="kv"><dt>Сумма заказа</dt><dd>${money(o.price)}</dd><dt>Получено</dt><dd>${money(o.paid)}</dd><dt>Осталось</dt><dd><b class="neg">${money(left)}</b></dd></dl>
        <div class="fld" style="margin-top:12px"><label for="cl-amt">Клиент доплатил сейчас, ₸</label><input id="cl-amt" type="number" min="0" max="${left}" step="500" inputmode="numeric" value="${left}"></div>
        <div class="fld"><span class="lbl">Как оплатил</span>${pmChips(method, 'data-cpm')}</div>
        <div class="fld hide" id="cl-why"><label for="cl-reason">Почему закрываем с долгом</label><input id="cl-reason" type="text" maxlength="200" placeholder="Например: доплатит в пятницу"></div>
        <div class="errtxt" id="merr" role="alert"></div>`,
      onOpen: root => {
        bindPmChips(root, 'data-cpm', m => { method = m; });
        const sync = () => { const a = +$('#cl-amt').value || 0; debt = a < left; $('#cl-why').classList.toggle('hide', !debt); const b = $('#m-actions .pri'); if (b) b.textContent = label(); };
        $('#cl-amt').addEventListener('input', () => { $('#merr').textContent = ''; sync(); }); setTimeout(sync);
      },
      onClose: () => end(null),
      actions: [{ label: 'Отмена', onClick: async () => end(null) }, { label: label(), cls: 'pri', stay: true, onClick: close => {
        const a = +$('#cl-amt').value || 0, why = $('#cl-reason').value.trim();
        if (a < 0 || a > left || !Number.isInteger(a)) { $('#merr').textContent = `Доплата — от 0 до ${money(left)}`; return false; }
        if (a < left && !why) { $('#cl-why').classList.remove('hide'); $('#cl-reason').focus(); $('#merr').textContent = 'Напишите, почему заказ закрывается с долгом'; return false; }
        return send({ ...(a ? { pay: { amount: a, method } } : {}), ...(a < left ? { debt_ok: true, reason: why } : {}) }, close);
      } }] });
  });
}
function askReady(o) {
  return new Promise(res => {
    let fin = false; const end = v => { if (!fin) { fin = true; res(v); } };
    modal({ title: `Букет №${o.number} собран?`, body: `<p>${esc(itemsText(o))}</p><p class="muted small" style="margin-top:8px">${o.sent_rev ? 'Отметите вместо флориста — в истории будет видно, кто отметил.' : 'Заказ не передавали флористу: отметите, что собрали сами.'}${(o.lines || []).length ? ' Цветы и материалы спишутся со склада.' : ''}</p>`,
      actions: [{ label: 'Нет', onClick: async () => end(false) }, { label: 'Да, собран', cls: 'pri', onClick: async () => end(true) }], onClose: () => end(false) });
  });
}
function confirmMove(o) {
  const left = Math.max(0, (o.price || 0) - (o.paid || 0));
  return new Promise(res => {
    let done = false; const fin = v => { if (!done) { done = true; res(v); } };
    modal({ title: `Заказ №${o.number} выполнен?`, body: `<p>${esc(o.name)} · ${esc(itemsText(o))}</p>${o.pay !== 'Оплачено' ? `<div class="alert bad" style="margin-top:10px"><b>Не оплачено: осталось получить ${money(left)}</b>Оплату можно отметить и после выполнения — на странице заказа.</div>` : ''}`,
      actions: [{ label: 'Нет', onClick: async () => fin(false) }, { label: 'Да, выполнен', cls: 'pri', onClick: async () => fin(true) }], onClose: () => fin(false) });
  });
}
/* Перетаскивание карточек мышью и пальцем (pointer events). Палец: удержание 0,3 с, иначе это прокрутка.
   Подсвечиваем только колонки, куда переход разрешён. Esc — отмена. */
function bindBoardDnd(root, getOrder, onDrop, { cards = '.cols .oc', box = '#cols', can = canMove, locked = o => ['done', 'cancelled'].includes(o.status) } = {}) {
  let st = null, st_auto = 0;
  const cols = () => $$('.col[data-s]', root);
  const colAt = (x, y) => document.elementFromPoint(x, y)?.closest('.col[data-s]');
  const finish = drop => {
    if (!st) return;
    const { card, ghost, o, over, started, home } = st; st = null; S.dragging = false;
    clearTimeout(card._lp); clearInterval(st_auto); if (ghost) ghost.parentNode?.removeChild(ghost);
    card.classList.remove('dragging'); document.body.classList.remove('dnd');
    cols().forEach(c => c.classList.remove('drop-ok', 'drop-no', 'over', 'home'));
    if (started) { card.dataset.dragged = '1'; setTimeout(() => { delete card.dataset.dragged; }, 50); }
    if (drop && started && over && over.dataset.s !== home) onDrop([o, over.dataset.s]);
  };
  const begin = () => {
    const r = st.card.getBoundingClientRect();
    st.ghost = st.card.cloneNode(true); st.ghost.classList.add('ghost'); st.ghost.style.width = r.width + 'px';
    st.dx = st.x0 - r.left; st.dy = st.y0 - r.top; document.body.appendChild(st.ghost);
    st.card.classList.add('dragging'); document.body.classList.add('dnd'); st.started = true; S.dragging = true;
    const home = st.card.closest('.col[data-s]')?.dataset.s;
    st.home = home;
    cols().forEach(c => c.classList.add(c.dataset.s === home ? 'home' : can(st.o, c.dataset.s) ? 'drop-ok' : 'drop-no'));
    if (navigator.vibrate && st.touch) navigator.vibrate(15);
    // у края экрана страница сама прокручивается (на телефоне колонки идут друг под другом)
    st_auto = setInterval(() => { if (!st?.started) return; const y = st.ly, h = innerHeight, d = y < 70 ? -14 : y > h - 70 ? 14 : 0; if (d) { scrollBy(0, d); follow(st.lx, st.ly); } }, 16);
  };
  const follow = (x, y) => {
    st.lx = x; st.ly = y;
    st.ghost.style.transform = `translate(${x - st.dx}px, ${y - st.dy}px) rotate(1.5deg)`;
    const c = colAt(x, y); if (c !== st.over) { st.over?.classList.remove('over'); st.over = c; c?.classList.add('over'); }
    const bx = $(box, root); if (bx) { const b = bx.getBoundingClientRect(); if (x > b.right - 40) bx.scrollLeft += 12; else if (x < b.left + 40) bx.scrollLeft -= 12; }
  };
  root.addEventListener('pointerdown', e => {
    const card = e.target.closest(cards); if (!card || e.button > 0 || st) return;
    const o = getOrder(card.dataset.id); if (!o || locked(o)) return;
    st = { card, o, x0: e.clientX, y0: e.clientY, touch: e.pointerType !== 'mouse', id: e.pointerId };
    if (st.touch) card._lp = setTimeout(() => { if (st && !st.moved) { begin(); follow(st.x0, st.y0); } }, 300);
  });
  window.addEventListener('pointermove', e => {
    if (!st || e.pointerId !== st.id) return;
    const far = Math.hypot(e.clientX - st.x0, e.clientY - st.y0) > 6;
    if (!st.started) { if (!far) return; if (st.touch) { st.moved = true; clearTimeout(st.card._lp); st = null; return; } begin(); }
    e.preventDefault(); follow(e.clientX, e.clientY);
  }, { passive: false });
  window.addEventListener('touchmove', e => { if (st?.started) e.preventDefault(); }, { passive: false }); // пока тянем — страница не прокручивается
  window.addEventListener('pointerup', e => { if (st && e.pointerId === st.id) finish(true); });
  window.addEventListener('pointercancel', () => finish(false));
  window.addEventListener('keydown', e => { if (e.key === 'Escape' && st?.started) finish(false); });
  root.addEventListener('click', e => { const c = e.target.closest(cards); if (c?.dataset.dragged) { e.preventDefault(); e.stopPropagation(); } }, true);
  root.addEventListener('contextmenu', e => { if (st) e.preventDefault(); });
  root.addEventListener('dragstart', e => { if (e.target.closest?.(cards)) e.preventDefault(); }); // встроенное перетаскивание ссылки мешает нашему // долгое нажатие на телефоне — не меню ссылки
}
/* Заказы из Kaspi: пока открыта доска, раз в 2 минуты спрашиваем сервер, нет ли новых. Запрос в фоне — доска не ждёт.
   Если площадка не подключена, до следующего входа больше не спрашиваем. */
function kaspiTick(reload, force = false) {
  if (S.kaspi === false || S.kaspiBusy || (!force && Date.now() - (S.kaspiAt || 0) < 120000)) return Promise.resolve(null);
  S.kaspiBusy = true; S.kaspiAt = Date.now();
  return api('POST', '/integrations/kaspi/sync', {}, { retry: false, timeout: 15000 }).then(r => {
    if (!r.connected) S.kaspi = false;
    if (r.created?.length) { toast(r.created.length === 1 ? `Новый заказ из Kaspi: №${r.created[0].number}` : `Новых заказов из Kaspi: ${r.created.length}`, 'good'); reload?.(); }
    return r;
  }).catch(() => null).finally(() => { S.kaspiBusy = false; });
}

/* ---------- новый заказ ---------- */
pages.new = async () => {
  const pre = S.prefill || {}; S.prefill = null;
  const st = { channel: chans().includes(pre.channel) ? pre.channel : chans()[0], tags: {}, missing: [], parsed: false, formId: newId(), parseId: null };
  view().innerHTML = pageHead('Новый заказ', 'Вставьте переписку — карточка заполнится сама. Проверьте отмеченные поля и сохраните.') + `
    <div class="two new-order"><div class="card" id="left"><h2>Переписка с клиентом</h2>
      <div class="fld"><span class="lbl" id="ch-l">Откуда заказ</span><div class="chips" id="chs" role="group" aria-labelledby="ch-l">${chans().map(c => `<button type="button" class="chip ${st.channel === c ? 'on' : ''}" data-ch="${esc(c)}" aria-pressed="${st.channel === c}">${esc(c)}</button>`).join('')}${S.user.role === 'director' ? '<a class="chip" href="#channels">Настроить список</a>' : ''}</div></div>
      <div class="fld"><label for="client">Имя в чате <span class="muted">(необязательно)</span></label><input id="client" type="text" placeholder="Например, Асель М." autocomplete="off"></div>
      <div class="fld"><label for="msg">Текст переписки</label><textarea id="msg" rows="7" maxlength="3000" placeholder="Вставьте сообщение клиента"></textarea></div>
      <div class="row wrap"><button class="btn pri" id="parse" type="button">Разобрать сообщение</button><button class="btn ghost" id="sample" type="button">Вставить пример</button></div>
      <ul class="legend"><li><span class="tag chat">из чата</span>взято из переписки</li><li><span class="tag check">проверьте</span>угадано — сверьте</li><li><span class="tag miss">заполните</span>в переписке нет</li></ul>
      <section class="osum" id="osum" aria-label="Сводка заказа" aria-live="polite"></section></div>
    <div class="card" id="right"><h2>Карточка заказа</h2><div id="dup"></div>${orderFormHtml(pre)}
      <div class="form-actions"><button class="btn pri grow" id="save-send" type="button">Сохранить и отправить флористу</button><button class="btn" id="save" type="button">Сохранить без отправки</button></div></div></div>`;
  const root = view(), form = $('#form');
  const of = bindOrderForm(root);
  // сводка под перепиской: на широком экране заполняет пустое место и помогает сверить заказ перед сохранением
  const sumRow = (cls, label, val) => `<div class="osum-r ${cls}"><span>${label}</span><b>${val || '<span class="muted">—</span>'}</b></div>`;
  const pickedLines = () => $$('#lines-box .line, #mat-box .line', form).map(l => { const o = $('[data-li=item]', l); return o.dataset.picked ? { name: o.value, qty: $('[data-li=qty]', l).value } : null; }).filter(Boolean);
  const paintOsum = () => {
    if (!$('#osum') || !form.isConnected) return; // уже ушли со страницы
    const v = collect(form), t = +form.dataset.linesTotal || 0, pr = +v.price || 0, picked = pickedLines();
    const when = [v.due_date ? fmtDay(v.due_date) : '', v.due_time, v.delivery === 'pickup' ? '' : v.addr].filter(Boolean).join(', ');
    $('#osum').innerHTML = `<h3>Сводка</h3>${sumRow('s-client', 'Заказчик', esc([v.name, v.phone].filter(Boolean).join(', ')))}${sumRow('s-recip', 'Получатель', esc(v.recipient_name || (v.name ? 'сам заказчик' : '')))}
      ${sumRow('s-deliv', v.delivery === 'pickup' ? 'Самовывоз' : 'Доставка', esc(when))}
      ${sumRow('s-bouq', 'Букет', esc([linesText(picked), v.items].filter(Boolean).join('. ')) + (picked.length && t ? ` <span class="muted">· по цветам ${money(t)}</span>` : ''))}
      ${sumRow('s-pay', 'Цена', pr ? `${money(pr)}${t ? ' ' + pvlHtml(pvl(pr + (+v.bonus_used || 0), t)) : ''}` : t ? '<span class="warn-t">не принята</span>' : '')}`;
  };
  let osT;
  form.addEventListener('input', () => { clearTimeout(osT); osT = setTimeout(paintOsum, 120); });
  form.addEventListener('change', () => setTimeout(paintOsum, 0));
  form.addEventListener('click', () => setTimeout(paintOsum, 0));
  setTimeout(paintOsum, 300);
  const checkDup = watchDuplicates(root);
  const started = watchStart(root, form, 'new', st.formId);
  if (pre.items || pre.name || pre.lines?.length) started('repeat');
  const paint = () => {
    for (const f of FIELDS) {
      const w = $(`[data-fld="${f.k}"]`, form); if (!w) continue;
      const tag = $(`[data-tag="${f.k}"]`, form), val = $(`[data-f="${f.k}"]`, form)?.value.trim(); if (!tag) continue;
      w.classList.remove('s-chat', 's-check'); tag.className = 'tag'; tag.textContent = '';
      if (st.tags[f.k] === 'chat' && val) { w.classList.add('s-chat'); tag.classList.add('chat'); tag.textContent = 'из чата'; }
      else if (st.tags[f.k] === 'check' && val) { w.classList.add('s-check'); tag.classList.add('check'); tag.textContent = 'проверьте'; }
      else if (st.parsed && st.missing.includes(f.k) && !val) { tag.classList.add('miss'); tag.textContent = 'заполните'; }
    }
  };
  const w_clear = k => { const w = $(`[data-fld="${k}"]`, form); if (!w) return; w.classList.remove('err'); $('.errtxt', w)?.remove(); };
  form.addEventListener('input', e => { const k = e.target.dataset.f; if (k) { delete st.tags[k]; st.missing = st.missing.filter(x => x !== k); w_clear(k); paint(); } });
  $('#chs').onclick = e => { const b = e.target.closest('[data-ch]'); if (!b) return; st.channel = b.dataset.ch; $$('#chs .chip').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); }); };
  const parse = async () => {
    const message = $('#msg').value.trim();
    if (!message) { $('#msg').focus(); return toast('Вставьте сообщение клиента', 'bad'); }
    const btn = $('#parse'); busy(btn, true, 'Разбираем…');
    try {
      const r = await api('POST', '/orders/parse', { message, client: $('#client').value.trim() });
      st.tags = r.tags; st.missing = r.missing; st.parsed = true; st.parseId = r.parse_id || null;
      for (const [k, v] of Object.entries(r.fields)) {
        if (k === 'delivery') { of.setSeg('delivery', v); continue; }
        const el = $(`[data-f="${k}"]`, form); if (el) { el.value = k === 'phone' ? fmtPhone(v) : v; w_clear(k); }
        if (k === 'addr') { $('[data-f=addr_parts]', form).value = ''; form.dispatchEvent(new Event('addr:reset')); }
      }
      paint(); checkDup();
      if (window.innerWidth <= 900) $('#right').scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (r.known_client) toast(`Знакомый заказчик: ${r.known_client.name}. История — в разделе «Клиенты».`, 'good');
      else if (!r.missing.length) toast('Всё нашли. Проверьте жёлтые поля.', 'good'); else toast(`Заполните вручную: ${r.missing.map(k => (OF[k]?.label || k).toLowerCase()).join(', ')}`);
    } catch (e) { toast(errMsg(e), 'bad'); } finally { busy(btn, false); }
  };
  $('#parse').onclick = parse;
  $('#sample').onclick = () => { $('#client').value = 'Алия К.'; $('#msg').value = 'Здравствуйте! Хочу 15 красных роз на завтра к 18:00, привезти на ул. Абая 10, кв. 5. Упаковку лучше крафт. Открытку напишите: «С днём рождения, мама!»'; parse(); };
  const submit = async (send, confirm = false) => {
    const btn = $(send ? '#save-send' : '#save'); $('#save').disabled = $('#save-send').disabled = true; busy(btn, true, 'Сохраняем…');
    const body = { ...orderBody(collectOrder(root)), channel: st.channel, send, form_id: st.formId };
    if (st.parseId) body.parse_id = st.parseId;
    if (body.price === '') delete body.price;
    if (confirm) body.confirm_duplicate = true;
    if ($('#form')?.dataset.branch) body.branch_id = $('#form').dataset.branch;
    try {
      const r = await api('POST', '/orders', body, { timeout: 20000 });
      toast(r.repeat ? `Заказ №${r.order.number} уже сохранён` : send ? `Заказ №${r.order.number} создан и отправлен флористу` : `Заказ №${r.order.number} сохранён`, 'good');
      go('order', r.order.id);
    } catch (e) {
      busy(btn, false); $('#save').disabled = $('#save-send').disabled = false;
      if (e.code === 'duplicate') {
        const d = e.data.duplicates;
        modal({ title: 'Похожий заказ уже есть', body: `<p>${d.map(x => `№${x.number} · ${esc(x.name)} · ${x.due_time}${x.addr ? ' · ' + esc(x.addr) : ''}`).join('<br>')}</p><p class="muted small" style="margin-top:8px">Тот же адрес или телефон в это время. Возможно, клиент пишет повторно.</p>`,
          actions: [{ label: 'Открыть существующий', onClick: () => go('order', d[0].id) }, { label: 'Это другой заказ, создать', cls: 'pri', onClick: () => submit(send, true) }] });
      } else if (e.status === 422) { fieldErrors(root, e.fields); toast('Проверьте выделенные поля', 'bad'); }
      else toast(errMsg(e), 'bad');
    }
  };
  $('#save-send').onclick = () => submit(true);
  $('#save').onclick = () => submit(false);
  if (pre.items || pre.name) { st.tags = {}; paint(); }
};

/* Этапы заказа: где он сейчас, когда прошёл каждый шаг (из истории) и что дальше */
function orderSteps(o, events = []) {
  const pickup = o.delivery === 'pickup';
  const steps = [['new', 'Принят'], ['assembling', 'Сборка'], ['ready', 'Собран'], ...(pickup ? [] : [['delivery', 'В доставке']]), ['done', pickup ? 'Выдан' : 'Доставлен']];
  const last = (f) => events.filter(f).map(e => e.at).sort().pop();
  const when = {
    new: last(e => e.kind === 'created' || (e.kind === 'status' && /→ Принят/.test(e.text))),
    assembling: last(e => e.kind === 'send'), ready: last(e => e.kind === 'complete'),
    delivery: last(e => e.kind === 'status' && /→ Доставка/.test(e.text)), done: last(e => e.kind === 'status' && /→ Выполнен/.test(e.text)),
  };
  const acked = when.assembling && last(e => e.kind === 'ack' && e.at >= when.assembling);
  const cancelled = o.status === 'cancelled';
  // у отменённого показываем, до какого шага дошли
  const reached = cancelled ? Math.max(0, ...steps.map(([k], i) => (when[k] ? i : 0))) : steps.findIndex(([k]) => k === o.status);
  const NEXT = { new: 'отправить флористу', assembling: o.unread ? 'флорист должен прочитать заказ' : 'флорист собирает букет', ready: pickup ? 'выдать клиенту' : 'передать в доставку', delivery: 'отметить «Доставлен»' };
  const day = d => new Date(d).toLocaleDateString(I18N.locale, { timeZone: TZ });
  const t = at => at ? new Date(at).toLocaleString(I18N.locale, { timeZone: TZ, hour: '2-digit', minute: '2-digit', ...(day(at) !== day(Date.now()) ? { day: 'numeric', month: 'short' } : {}) }) : '';
  return `<nav class="steps${cancelled ? ' off' : ''}" aria-label="Этапы заказа"><ol>${steps.map(([k, l], i) => {
    const st = i < reached || (i === reached && (o.status === 'done' || cancelled)) ? 'past' : i === reached ? 'now' : 'next';
    return `<li class="${st}" data-step="${k}"${st === 'now' ? ' aria-current="step"' : ''}><span class="dot" aria-hidden="true">${st === 'past' ? '✓' : i + 1}</span><span class="sl">${l}</span><span class="st">${st === 'next' ? '' : esc(t(when[k]))}${k === 'assembling' && st !== 'next' && acked ? `<span class="muted"> · прочитал ${esc(t(acked))}</span>` : ''}</span></li>`;
  }).join('')}</ol>${cancelled ? '<p class="steps-note cancel">Заказ отменён</p>' : NEXT[o.status] ? `<p class="steps-note">Дальше: ${NEXT[o.status]}</p>` : ''}</nav>`;
}
/* ---------- карточка заказа (менеджер) ---------- */
/* Готовые сообщения в WhatsApp: текст подставляется, менеджер только нажимает «Отправить» */
function contactCard(o) {
  const day = fmtDay(o.due_date).toLowerCase(), left = Math.max(0, o.price - o.paid), first = (o.name || '').split(' ')[0];
  const forCustomer = [
    ['Заказ принят', `Здравствуйте, ${first}! Заказ №${o.number} принят: ${itemsText(o)}. ${o.delivery === 'pickup' ? 'Самовывоз' : 'Доставка'} ${day} в ${o.due_time}.${o.pay !== 'Оплачено' && left ? ` К оплате: ${money(left)}.` : ''}`],
    o.delivery === 'pickup' ? ['Букет готов', `Здравствуйте, ${first}! Ваш букет по заказу №${o.number} готов, можно забирать.`]
      : ['Курьер выехал', `Здравствуйте, ${first}! Курьер выехал с вашим заказом №${o.number}, будет около ${o.due_time}.`],
    ...(o.pay !== 'Оплачено' && left ? [['Напомнить об оплате', `Здравствуйте, ${first}! По заказу №${o.number} осталось оплатить ${money(left)}. Можно через Kaspi.`]] : []),
  ];
  const forRecipient = o.recipient_phone ? [['Предупредить о доставке', `Здравствуйте! Для вас букет, курьер привезёт ${day} около ${o.due_time}. Вам удобно принять?`]] : [];
  const links = (phone, list) => list.map(([l, t]) => `<a class="btn sm" href="${esc(waLink(phone, t))}" target="_blank" rel="noopener">${esc(l)}</a>`).join('');
  return `<div class="card" id="contact"><h2>Написать в WhatsApp</h2>
    <div class="kv-h" style="margin-top:0">Заказчику · ${esc(o.name)}</div><div class="row wrap">${links(o.phone, forCustomer)}</div>
    ${forRecipient.length ? `<div class="kv-h">Получателю · ${esc(o.recipient_name || fmtPhone(o.recipient_phone))}</div><div class="row wrap">${links(o.recipient_phone, forRecipient)}</div>` : ''}
    <p class="muted small" style="margin-top:10px">Откроется WhatsApp с готовым текстом — проверьте и отправьте.</p></div>`;
}
function timeline(events) {
  const ICON = { created: 'Создан', edit: 'Изменён', payment: 'Оплата', send: 'Флористу', ack: 'Прочитано', complete: 'Собран', status: 'Статус', question: 'Вопрос флориста', answer: 'Ответ менеджера', stock: 'Склад' };
  return `<ul class="tl">${[...events].reverse().map(e => `<li class="${e.kind}"><div><b>${esc(['question', 'answer'].includes(e.kind) ? ICON[e.kind] : e.text && e.kind !== 'edit' ? e.text : ICON[e.kind] || e.kind)}</b></div>${['question', 'answer'].includes(e.kind) ? `<div class="qa-text">${esc(e.text)}</div>` : ''}${['edit', 'payment'].includes(e.kind) && e.changes?.length ? diffHtml(e.changes) : ''}<div class="when">${esc(e.actor_name)} · ${fmtWhen(e.at)}</div></li>`).join('')}</ul>`;
}
/* Главное о заказе одной строкой: когда, куда, что, сколько осталось получить. Плитка ведёт к своему разделу */
function orderFocus(o) {
  const left = Math.max(0, o.price - o.paid), p = o.addr_parts || {};
  const where = o.delivery === 'pickup' ? 'Самовывоз из студии' : p.street ? [p.street, p.house].filter(Boolean).join(', ') : o.addr || 'Адрес не указан';
  const pay = o.status === 'cancelled' ? '' : o.pay === 'Оплачено' ? 'Оплачено полностью' : `Осталось ${money(left)}`;
  const tile = (jump, label, value, extra = '', cls = '') => `<button type="button" class="ftile ${cls}" data-jump="${jump}"><span class="ftile-l">${label}</span><span class="ftile-v">${value}</span>${extra}</button>`;
  return `<div class="ofocus" id="ofocus">
    ${tile('s-delivery', 'Когда', `${esc(fmtDay(o.due_date))}, ${o.due_time}`, dueBadge(o))}
    ${tile('s-delivery', o.delivery === 'pickup' ? 'Получение' : 'Куда', esc(where), o.delivery !== 'pickup' && (p.apt || p.entrance) ? `<span class="ftile-s">${esc([p.entrance && 'подъезд ' + p.entrance, p.apt && (p.kind === 'office' ? 'офис ' : 'кв. ') + p.apt].filter(Boolean).join(', '))}</span>` : '', o.delivery !== 'pickup' && !o.addr ? 'is-bad' : '')}
    ${tile('s-bouquet', 'Букет', esc(itemsText(o) || '—'), '', 'clamp')}
    ${tile('payment', 'Оплата', esc(pay || '—'), payBadge(o), o.status !== 'cancelled' && o.pay !== 'Оплачено' ? 'is-due' : '')}
  </div>`;
}
/* Адрес для курьера: главная строка крупно, подъезд/этаж/квартира/домофон — отдельными плашками */
function addrView(o) {
  if (!o.addr) return '';
  const p = o.addr_parts || {}, slug = p.city === 'Астана' ? 'astana' : 'almaty';
  const map = `<a class="btn sm" href="https://2gis.kz/${slug}/search/${encodeURIComponent(o.addr)}" target="_blank" rel="noopener">на карте 2GIS</a>`;
  if (!p.street) return `${esc(o.addr)} ${map}`;
  const facts = [['Подъезд', p.entrance], ['Этаж', p.floor], [p.kind === 'office' ? 'Офис' : 'Квартира', p.apt], ['Домофон', p.intercom]].filter(([, v]) => v);
  return `<div class="addr-main">${esc([p.street, p.house].filter(Boolean).join(', '))}<span class="muted small"> · ${esc([p.city, p.kind === 'house' ? 'частный дом' : p.kind === 'office' ? 'офис' : ''].filter(Boolean).join(', '))}</span></div>${facts.length ? `<div class="addr-facts">${facts.map(([l, v]) => `<span><small>${l}</small><b>${esc(v)}</b></span>`).join('')}</div>` : ''}<div style="margin-top:8px">${map}</div>`;
}
pages.order = async (id, my) => {
  let d = null, editing = false;
  const load = async () => { const nd = await api('GET', '/orders/' + id); if (stale(my)) return; d = nd; if (!editing && !$('#ans')?.value) draw(); };
  const call = async (path, body, okMsg, btn) => {
    busy(btn, true); S.busy = true;
    try { const r = await api('POST', `/orders/${id}${path}`, body || {}); if (okMsg) toast(okMsg, 'good'); await load(); return r; }
    catch (e) { toast(errMsg(e), 'bad'); if (e.status === 409) load().catch(() => {}); } finally { S.busy = false; busy(btn, false); }
  };
  const draw = () => {
    const o = d.order, closed = ['done', 'cancelled'].includes(o.status), inWork = ['assembling', 'ready'].includes(o.status);
    let alerts = '';
    if (o.unsent) alerts += `<div class="alert warn"><b>Флорист ещё не знает об изменениях</b>${diffHtml(d.unsent_changes.flatMap(e => e.changes))}<div style="margin-top:10px"><button class="btn pri sm" data-act="send">Отправить флористу</button></div></div>`;
    else if (o.unread) alerts += '<div class="alert info"><b>Флорист ещё не прочитал изменения</b>Когда прочитает, здесь и в журнале появится отметка.</div>';
    if (o.status === 'cancelled') alerts += '<div class="alert bad"><b>Заказ отменён</b>Его можно вернуть в работу.</div>';
    if (o.reopened) alerts += `<div class="alert bad reopen-mark"><b>Заказ возвращали из «Выполнен»${o.reopened > 1 ? ` — ${o.reopened} ${plural(o.reopened, 'раз', 'раза', 'раз')}` : ''}</b>Кто и почему — в истории ниже, красным.</div>`;
    if (o.status === 'done' && S.user.role !== 'director') alerts += '<p class="muted small reopen-hint">Если заказ отмечен выполненным по ошибке, вернуть его может только директор.</p>';
    if (o.question === 'open') alerts += `<div class="alert warn" id="qbox"><b>Флорист спрашивает</b>${qaThread(d.events.slice(-6))}
      <div class="fld" style="margin:10px 0 8px"><label for="ans">Ваш ответ</label><textarea id="ans" rows="2" maxlength="300" placeholder="Например: да, замените на бордовые"></textarea></div>
      <div class="chips" style="margin-bottom:10px">${['Да, можно', 'Нет, оставьте как в заказе', 'Сейчас позвоню'].map(t => `<button type="button" class="chip" data-quick="${esc(t)}">${esc(t)}</button>`).join('')}</div>
      <button class="btn pri" data-act="answer">Ответить флористу</button></div>`;
    const acts = [];
    if (o.status === 'new') acts.push(['send', 'Отправить флористу', 'pri']);
    if (['new', 'assembling'].includes(o.status)) acts.push(['ready', 'Букет собран', '']);
    if (o.unsent) acts.push(['send', 'Отправить изменения флористу', 'pri']);
    if (o.status === 'ready') acts.push(['delivery', 'Передать в доставку', 'pri'], ['done', 'Выдан клиенту', '']);
    if (o.status === 'delivery') acts.push(['done', 'Доставлен', 'pri']);
    if (o.status === 'cancelled') acts.push(['restore', 'Вернуть в работу', 'pri']);
    if (o.status === 'done' && S.user.role === 'director') acts.push(['reopen', 'Вернуть из выполненных', 'danger']);
    if (!closed) acts.push(['edit', 'Изменить', ''], ['cancel', 'Отменить заказ', 'danger']);
    const kv = (k, v) => `<dt>${k}</dt><dd>${v || '<span class="muted">—</span>'}</dd>`;
    const SN = { client: 1, recipient: 2, delivery: 3, bouquet: 4 };
    const osect = (id, title, rows) => `<section class="card osect" id="s-${id}" aria-labelledby="h-${id}"><h2 id="h-${id}"><span class="sn" aria-hidden="true">${SN[id]}</span>${title}</h2><dl class="kv">${rows}</dl></section>`;
    const legacy = o.pay === 'Предоплата' && !o.paid, canPay = o.status !== 'cancelled' && o.pay !== 'Оплачено';
    view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#board">← Все заказы</a></p>
      ${pageHead(`Заказ №${o.number} ${statusBadge(o.status)}`, `${fmtDay(o.due_date)}, ${o.due_time} · ${DELIVERY_RU[o.delivery] || ''} · ${esc(o.channel)}`, acts.map(([a, l, c]) => `<button class="btn ${c}" data-act="${a}">${l}</button>`).join(''))}
      ${multi() ? `<p class="br-line">${icon('pin')}Точка: <b>${esc(brName(o.branch_id))}</b>${o.status === 'new' && !o.sent_rev && !o.stock_done && !S.myBranch ? ' <button class="linkbtn" data-act="branch">перенести</button>' : ''}</p>` : ''}${orderSteps(o, d.events)}${alerts}${orderFocus(o)}<div class="two"><div class="stack"><div id="details" class="osects">
        <div class="osect-pair">${osect('client', 'Заказчик', kv('Имя', `${esc(o.name)}${o.client_id ? ` · <a href="#client/${o.client_id}">профиль и история</a>` : ''}`) + kv('Телефон', phoneLink(o.phone)) + kv('Откуда', esc(o.channel)))}
        ${osect('recipient', 'Получатель', o.recipient_name || o.recipient_phone ? kv('Имя', `${esc(o.recipient_name)}${o.recipient_id ? ` · <a href="#recipient/${o.recipient_id}">профиль</a>` : ''}`) + kv('Телефон', o.recipient_phone ? phoneLink(o.recipient_phone) : '<span class="warn-t">Нет телефона — курьер позвонит заказчику</span>') : kv('Кто', 'Сам заказчик'))}</div>
        ${osect('delivery', DELIVERY_RU[o.delivery] || 'Получение', `${kv('Когда', `${fmtDay(o.due_date)}, ${o.due_time} ${dueBadge(o)}`)}${o.delivery === 'pickup' ? kv('Где', 'Заберут в студии') : kv('Адрес', addrView(o))}${kv('Комментарий', esc(o.comment))}`)}
        ${osect('bouquet', 'Букет', (o.lines?.length ? kv('Со склада', `<ul class="lines-list">${o.lines.map(x => `<li><span>${esc(x.name)} × ${x.qty} ${esc(x.unit)}</span><span class="muted">${x.price ? money(x.price * x.qty) : ''}</span></li>`).join('')}</ul><div class="muted small">По цветам: ${money(o.lines_total)}${o.stock_done ? ' · списано со склада' : ' · спишется, когда букет соберут'}</div>${o.price_vs_lines ? `<div class="small" style="margin-top:4px">Продаётся за <b>${money(o.price + (o.bonus_used || 0))}</b> ${pvlHtml(o.price_vs_lines)}</div>` : ''}`) : '') + kv(o.lines?.length ? 'Описание' : 'Состав', esc(o.items)) + kv('Упаковка', esc(o.pack)) + (o.svc?.length ? kv('Услуги', `<ul class="lines-list">${o.svc.map(x => `<li><span>${esc(x.name)} × ${x.qty}</span><span class="muted">${x.price != null ? money(x.price * x.qty) : ''}</span></li>`).join('')}</ul>`) : '') + (o.services ? kv(o.svc?.length ? 'К услугам' : 'Услуги', esc(o.services)) : '') + kv('Открытка', o.card ? `<span class="card-text">${esc(o.card)}</span>` : ''))}</div>
        <div class="card osect" id="payment"><div class="row between wrap"><h2 style="margin:0"><span class="sn" aria-hidden="true">5</span>Оплата</h2>${payBadge(o)}</div>
          <dl class="kv" style="margin-top:12px">${o.bonus_used ? kv('Цена букета', money(o.price + o.bonus_used)) + kv('Оплачено бонусами', `−${money(o.bonus_used)}`) : ''}${kv(o.bonus_used ? 'К оплате деньгами' : 'Сумма заказа', money(o.price))}${kv('Внесено', legacy ? 'Предоплата, сумма не указана' : `${money(o.paid)}${o.paid && o.pay_method ? ' · ' + esc(o.pay_method) : ''}`)}${o.pay !== 'Оплачено' ? kv('Осталось получить', legacy ? 'уточните у заказчика' : `<b>${money(Math.max(0, o.price - o.paid))}</b>`) : ''}${o.bonus_accrued ? kv('Начислено бонусов', `+${pts(o.bonus_accrued)}`) : ''}</dl>
          ${canPay ? `<button class="btn ${o.status === 'done' ? 'pri' : ''}" data-act="pay" style="margin-top:12px">Отметить оплату</button>` : ''}</div>
        ${o.status !== 'cancelled' ? contactCard(o) : ''}${S.cfg?.photos && o.status !== 'cancelled' ? '<div id="photos-slot"></div>' : ''}</div>
        <div class="card"><h2>История изменений</h2>${timeline(d.events)}</div></div>`;
    mountPhotos(o, false);
    view().onclick = e => {
      const q = e.target.closest('[data-quick]'); if (q) { $('#ans').value = q.dataset.quick; $('#ans').focus(); return; }
      const j = e.target.closest('[data-jump]'); if (j) { const t = $('#' + j.dataset.jump); t?.scrollIntoView({ behavior: 'smooth', block: 'start' }); t?.classList.add('flash'); setTimeout(() => t?.classList.remove('flash'), 1200); return; }
      const b = e.target.closest('[data-act]'); if (!b) return;
      const a = b.dataset.act;
      if (a === 'send') call('/send', {}, 'Флорист получил заказ', b);
      else if (a === 'ready') (async () => { if (await askReady(d.order)) call('/status', { status: 'ready' }, 'Букет отмечен собранным', b); })();
      else if (a === 'done') (async () => {
        const body = {};
        if (needsCard(d.order, 'done')) { if (!(await confirmCard(d.order))) return; body.card_ok = true; }
        if (await closeOrder(d.order, body)) await load();
      })();
      else if (a === 'delivery' || a === 'restore') {
        const to = a === 'restore' ? 'new' : a, body = { status: to };
        (async () => {
          if (needsCard(d.order, to)) { if (!(await confirmCard(d.order))) return; body.card_ok = true; }
          call('/status', body, { delivery: 'Заказ передан в доставку', restore: 'Заказ возвращён в работу' }[a], b);
        })();
      }
      else if (a === 'edit') startEdit();
      else if (a === 'reopen') reopenModal(d.order, load);
      else if (a === 'pay') payModal();
      else if (a === 'branch') modal({ title: `Перенести заказ №${o.number}`, body: `<div class="fld"><label for="mv-br">Какая точка соберёт заказ</label><select id="mv-br">${brOptions(o.branch_id)}</select></div><p class="muted small">Цветы в составе должны быть со склада этой точки.</p><div class="errtxt" id="merr" role="alert"></div>`,
        actions: [{ label: 'Отмена' }, { label: 'Перенести', cls: 'pri', stay: true, onClick: async close => { try { await api('POST', `/orders/${id}/branch`, { branch_id: $('#mv-br').value }); close(); toast(`Заказ передан в точку «${brName($('#mv-br')?.value) || ''}»`, 'good'); await load(); } catch (x) { $('#merr').textContent = errMsg(x); return false; } } }] });
      else if (a === 'answer') {
        const text = $('#ans').value.trim();
        if (!text) { $('#ans').focus(); return toast('Напишите ответ', 'bad'); }
        $('#ans').value = ''; call('/answer', { text }, 'Ответ отправлен флористу', b).then(r => { if (!r && $('#ans')) $('#ans').value = text; });
      }
      else if (a === 'cancel') { const o = d.order; modal({ title: 'Отменить заказ?', body: `<div class="fld"><label for="rs">Причина (необязательно)</label><input id="rs" type="text" maxlength="200" placeholder="Клиент передумал"></div>
          ${o.stock_done ? '<label class="chk-inline"><input type="checkbox" id="rs-stock" checked> Вернуть цветы на склад</label><p class="muted small">Снимите галочку, если цветы уже не продать (букет собран, цветы испорчены).</p>' : ''}
          ${o.bonus_used ? `<p class="small">Бонусы (${pts(o.bonus_used)}) вернутся клиенту.</p>` : ''}`,
        actions: [{ label: 'Не отменять' }, { label: 'Отменить заказ', cls: 'coral', onClick: async close => { await call('/status', { status: 'cancelled', reason: $('#rs').value.trim(), return_stock: $('#rs-stock') ? $('#rs-stock').checked : true }, 'Заказ отменён'); } }] }); }
    };
  };
  /* Оплата: «получили сейчас» прибавляется к уже внесённому — так проще, чем пересчитывать итог в уме */
  const payModal = () => {
    const o = d.order, left = Math.max(0, o.price - o.paid);
    setTimeout(() => { const r = $('#m-body'); if (r) bindPmChips(r, 'data-xpm', m => { $('#x-pay_method').value = m; }); });
    formModal({ title: `Оплата заказа №${o.number}`, submit: 'Принять оплату', okMsg: 'Оплата принята',
      body: `<dl class="kv" style="margin-bottom:12px"><dt>Сумма заказа</dt><dd>${money(o.price)}</dd><dt>Уже получено</dt><dd>${money(o.paid)}</dd><dt>Осталось</dt><dd><b>${money(left)}</b></dd></dl>${fld('amount', 'Получили сейчас, ₸', `<input id="x-amount" data-k="amount" type="number" min="1" step="500" inputmode="numeric" value="${left || ''}">`)}<div class="fld"><span class="lbl">Как оплатили</span><input type="hidden" data-k="pay_method" id="x-pay_method" value="${esc(o.pay_method || 'Kaspi')}">${pmChips(o.pay_method || 'Kaspi', 'data-xpm')}</div>`,
      onOk: async v => {
        const amt = parseInt(v.amount, 10);
        if (!(amt > 0)) throw new ApiErr(422, { message: 'Введите сумму больше нуля', fields: { amount: 'Введите сумму больше нуля' } });
        try { await api('PATCH', '/orders/' + id, { paid: o.paid + amt, pay_method: v.pay_method, base_rev: o.rev }); }
        catch (e) { if (e.fields?.paid) throw new ApiErr(422, { message: e.fields.paid, fields: { amount: `${e.fields.paid}: осталось ${money(left)}` } }); throw e; }
        await load();
      } });
  };
  const startEdit = () => {
    editing = true; const o = d.order, notifyable = ['assembling', 'ready'].includes(o.status) && o.sent_rev > 0;
    const vals = { ...o, phone: fmtPhone(o.phone), recipient_phone: fmtPhone(o.recipient_phone) };
    $('#payment')?.classList.add('hide'); $('#ofocus')?.classList.add('hide');
    $('#details').className = 'card'; $('#details').innerHTML = `<h2>Изменить заказ</h2>${orderFormHtml(vals, { edit: true })}
      ${notifyable ? `<label class="chk on" style="margin-top:6px"><input type="checkbox" id="notify" checked><span>Сразу сообщить флористу об изменениях<br><span class="muted small">Он увидит, что поменялось, и подтвердит прочтение</span></span></label>` : ''}
      <div id="stale"></div>
      <div class="form-actions"><button class="btn pri grow" id="save">Сохранить</button><button class="btn" id="cancel">Отмена</button></div>`;
    const of = bindOrderForm($('#details'), o.lines, ['new', 'assembling'].includes(o.status) && !o.stock_done);
    const formId = newId(); watchStart($('#details'), $('#form'), 'edit', formId);
    /* Отправляем только изменённые поля и версию, с которой начали (base_rev): чужие правки не затираются */
    let baseRev = o.rev, baseline = collectOrder($('#details'));
    $('#cancel').onclick = () => { editing = false; draw(); };
    $('#save').onclick = async () => {
      const now = collectOrder($('#details')), changed = Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== baseline[k]));
      if (changed.price === '') delete changed.price;
      if (!Object.keys(changed).length) { editing = false; toast('Изменений нет'); draw(); return; }
      const btn = $('#save'); busy(btn, true, 'Сохраняем…'); S.busy = true;
      const body = { ...orderBody(changed), base_rev: baseRev, form_id: formId }; if (notifyable) body.notify = $('#notify').checked;
      try {
        const r = await api('PATCH', '/orders/' + id, body);
        editing = false; toast(!r.changed ? 'Изменений нет' : r.notified ? 'Сохранено. Флорист уведомлён' : 'Сохранено', 'good'); await load(); draw();
      } catch (e) {
        busy(btn, false);
        if (e.status === 409 && e.code === 'stale') {
          // Заказ изменил другой сотрудник: поля, которые вы не трогали, берём свежие; ваши спорные значения оставляем
          const fresh = { ...e.data.order, phone: fmtPhone(e.data.order.phone), recipient_phone: fmtPhone(e.data.order.recipient_phone), lines: linesVal(e.data.order.lines), svc: svcVal(e.data.order.svc),
            addr_parts: Object.keys(e.data.order.addr_parts || {}).length ? apVal(e.data.order.addr_parts) : '' };
          $$('[data-f]', $('#form')).forEach(el => { const k = el.dataset.f; if (now[k] === baseline[k] && k in fresh) el.value = fresh[k] ?? ''; });
          $('#form').dispatchEvent(new Event('lines:reset')); $('#form').dispatchEvent(new Event('svc:reset')); $('#form').dispatchEvent(new Event('addr:reset'));
          of.setSeg('delivery', $('[data-f=delivery]', $('#form')).value);
          of.setSeg('rcp', $('#f-recipient_name').value || $('#f-recipient_phone').value ? 'other' : 'self');
          d.order = e.data.order; baseRev = e.data.order.rev;
          // адрес после обновления раскладывается по полям заново: нетронутый адрес сравниваем с тем, что стало в форме
          const after = collectOrder($('#details'));
          baseline = Object.fromEntries(Object.keys(now).map(k => [k, ['addr', 'addr_parts'].includes(k) && now[k] === baseline[k] ? after[k] : String(fresh[k] ?? '')]));
          $('#stale').innerHTML = `<div class="alert warn" role="alert" style="margin-top:10px"><b>Пока вы редактировали, заказ изменили</b>${diffHtml(e.data.theirs)}<div class="small" style="margin-top:4px">${esc([...new Set(e.data.theirs.map(c => c.actor))].join(', '))}. Проверьте выделенные поля: оставьте своё значение или исправьте и сохраните ещё раз.</div></div>`;
          fieldErrors($('#details'), e.fields);
        } else if (e.status === 422) { fieldErrors($('#details'), e.fields); toast('Проверьте выделенные поля', 'bad'); } else toast(errMsg(e), 'bad');
      }
      finally { S.busy = false; }
    };
  };
  S.pollFn = load; startPoll(load, 8000);
  await load();
};

/* ---------- флорист: очередь и сборка ---------- */
/* Канбан флориста: «Новые» (не прочитаны) → «Собираю» → «Собран». На телефоне колонки листаются вбок.
   Перетащить в «Собираю» = «Прочитал» (если заказ пришёл впервые; изменения сначала читаем на странице заказа).
   В «Собран» — только через проверку 4 из 4: открываем заказ на проверке. */
const FCOLS = [['new', 'Новые'], ['work', 'Собираю'], ['ready', 'Собран']];
const fcol = o => (o.status === 'ready' ? 'ready' : o.unread ? 'new' : 'work');
function fcardHtml(o) {
  return `<a class="fcard" href="#work/${o.id}" data-id="${o.id}" draggable="false"><div class="row between"><span class="t">${o.due_time}</span><span class="muted">${fmtDay(o.due_date)} · №${o.number}</span></div>
      <div class="fwhat">${esc(itemsText(o))}</div><div class="muted">${esc(o.pack || 'Без упаковки')}${o.svc?.length ? ' · ' + esc(o.svc.map(x => x.name).join(', ')) : ''}${o.card ? ' · открытка' : ''}</div>
      <div class="flags" style="margin-top:8px">${dueBadge(o, ['assembling'])}${o.question === 'answered' && o.status === 'assembling' ? '<span class="badge b-ready">Менеджер ответил</span>' : o.question === 'open' ? '<span class="badge b-warn">Ждёт ответа менеджера</span>' : ''}${o.delivery === 'pickup' ? '<span class="badge b-pickup">Самовывоз</span>' : ''}${o.unread ? (o.ack_rev ? '<span class="badge b-alert pulse">Заказ изменили: прочитайте</span>' : '<span class="badge b-new">Новый</span>') : o.status === 'ready' ? '<span class="badge b-ready">Собран</span>' : o.changed ? '<span class="badge b-warn">Были изменения</span>' : ''}</div></a>`;
}
const floristMove = (o, to) => (fcol(o) === 'new' && to === 'work') || (fcol(o) === 'work' && to === 'ready');
pages.assembly = async (_, my) => {
  let orders = [];
  view().innerHTML = `<div id="head"></div><div class="chips fjump" id="tabs"></div><p class="small muted dnd-hint">Перетащите карточку дальше: в «Собираю» — принять заказ, в «Собран» — проверка букета.</p><div class="fcols" id="fcols">${skeleton(3)}</div>`;
  const draw = () => {
    const by = k => orders.filter(o => fcol(o) === k), todo = orders.filter(o => o.status === 'assembling');
    setCount('assembly', todo.length);
    const late = todo.filter(o => minsLeft(o) < 0).length;
    $('#head').innerHTML = pageHead('К сборке', todo.length ? `Нужно собрать: ${todo.length}${late ? ` · опаздывают: ${late}` : ''}` : 'Всё собрано');
    $('#tabs').innerHTML = FCOLS.map(([k, l]) => `<button class="chip" data-t="${k}">${l} (${by(k).length})</button>`).join('');
    $('#fcols').innerHTML = FCOLS.map(([k, l]) => `<section class="col fcol" data-s="${k}" id="fc-${k}" aria-label="${l}"><h3>${l} <span class="n">${by(k).length}</span></h3>${by(k).map(fcardHtml).join('')
      || `<p class="muted small" style="padding:6px">${k === 'new' ? 'Новые заказы появятся здесь, когда менеджер отправит их на сборку.' : k === 'work' ? 'Перетащите сюда новый заказ — или откройте его и нажмите «Прочитал».' : 'Собранных пока нет.'}</p>`}</section>`).join('');
  };
  $('#tabs').onclick = e => { const b = e.target.closest('[data-t]'), box = $('#fcols'), c = b && $('#fc-' + b.dataset.t); if (c) box.scrollTo({ left: c.offsetLeft - box.firstElementChild.offsetLeft, behavior: 'smooth' }); };
  bindBoardDnd(view(), id => orders.find(o => o.id === id), async ([o, to]) => {
    if (!floristMove(o, to)) { toast(to === 'ready' ? 'Сначала примите заказ: перетащите в «Собираю»' : 'Назад заказ не переносится', 'bad'); return; }
    if (to === 'ready') { toast('Проверьте букет: отметьте все пункты и нажмите «Букет собран»'); go('work/' + o.id); return; }
    if (o.ack_rev) { toast('Заказ изменили — прочитайте изменения', 'bad'); go('work/' + o.id); return; }
    try { await api('POST', `/orders/${o.id}/ack`, { rev: o.sent_rev }); toast(`№${o.number}: принят в работу`, 'good'); }
    catch (e) { toast(errMsg(e), 'bad'); }
    await load().catch(() => {});
  }, { cards: '.fcols .fcard', box: '#fcols', can: floristMove, locked: o => fcol(o) === 'ready' });
  const load = async () => { const r = await api('GET', '/orders?date=all&queue=1' + brQ()); if (stale(my) || S.dragging) return; S.today = r.today; orders = r.orders; draw(); };
  S.pollFn = load; startPoll(load, 8000); await load();
};
/* Пункты проверки приходят с сервера: только то, что есть в этом заказе (открытку вкладывает менеджер) */
pages.work = async (id, my) => {
  let d = null, ticks = [], lastKey = null, lastJson = '';
  const load = async () => {
    let nd;
    try { nd = await api('GET', '/orders/' + id); } catch (e) {
      if (e.status === 404) { if (!stale(my)) view().innerHTML = `<div class="fl"><div class="card empty"><b>Заказ больше не на сборке</b><a class="btn pri" href="#assembly">К списку заказов</a></div></div>`; return; }
      throw e;
    }
    if (stale(my)) return;
    const key = `${nd.order.sent_rev}:${nd.order.status}`;
    if (lastKey && key !== lastKey) { ticks = []; if (nd.order.status === 'assembling') toast('Заказ изменили. Прочитайте обновление.', 'bad', 6000); }
    if (d && d.order.question === 'open' && nd.order.question === 'answered') toast('Менеджер ответил на вопрос', 'good', 6000);
    lastKey = key;
    const j = JSON.stringify(nd); if (j === lastJson) return; lastJson = j; d = nd;
    const n = (nd.order.checks || []).length; if (ticks.length !== n) ticks = Array(n).fill(false);
    draw();
  };
  const draw = () => {
    const o = d.order, ready = o.status === 'ready', unread = o.unread, edits = d.events.filter(e => e.kind === 'edit');
    const kv = (k, v, big) => v ? `<div style="margin-bottom:14px"><div class="muted small">${k}</div><div style="${big ? 'font-size:22px;font-weight:700' : 'font-size:17px'};white-space:pre-wrap">${esc(v)}</div></div>` : '';
    const all = ticks.every(Boolean);
    view().innerHTML = `<div class="fl"><p class="small" style="margin-bottom:8px"><a href="#assembly">← К сборке</a></p>
      <div class="row between" style="align-items:flex-end"><div><div class="big-time">${o.due_time}</div><div class="muted">${fmtDay(o.due_date)} · заказ №${o.number}</div></div>${statusBadge(o.status)}</div>
      <div class="flags" style="margin-top:10px"><span class="badge ${o.delivery === 'pickup' ? 'b-pickup' : 'b-delivery'}">${o.delivery === 'pickup' ? 'Самовывоз: заберут в студии' : 'Доставка курьером'}</span></div>
      ${unread ? `<div class="alert warn" style="margin-top:14px"><b>Заказ изменили. Прочитайте, что поменялось:</b>${diffHtml(d.unread_changes.flatMap(e => e.changes))}<button class="btn pri big" id="ack" style="margin-top:12px">Прочитал(а)</button></div>` : ''}
      ${o.question !== 'none' ? `<div class="card qa-card" style="margin-top:14px"><h2>Вопрос менеджеру</h2>${qaThread(d.events)}${o.question === 'open' ? '<p class="muted small" style="margin-top:8px">Менеджер увидит вопрос на доске заказов. Ответ появится здесь.</p>' : ''}</div>` : ''}
      <div class="card" style="margin:14px 0">${o.lines?.length ? `<div style="margin-bottom:14px"><div class="muted small">Цветы и материалы</div><ul class="lines-list big">${o.lines.map(x => `<li><span>${esc(x.name)}</span><b>${x.qty} ${esc(x.unit)}</b></li>`).join('')}</ul></div>` : ''}${kv(o.lines?.length ? 'Описание' : 'Состав', o.items, !o.lines?.length)}${kv('Кому букет', o.recipient_name || o.name)}${kv('Упаковка', o.pack || 'Без упаковки')}${o.svc?.length ? kv('Услуги', o.svc.map(x => `${x.name} × ${x.qty}`).join(', ')) : ''}${o.services ? kv('К услугам', o.services) : ''}${o.card ? `<div class="muted small">Текст открытки</div><div class="card-text" style="margin-bottom:14px">${esc(o.card)}</div>` : ''}${kv('Комментарий', o.comment)}
        ${edits.length && !unread ? `<details><summary class="muted small">История изменений (${edits.length})</summary>${timeline(edits)}</details>` : ''}
        ${!ready ? '<button class="btn" id="ask" style="margin-top:6px">Вопрос менеджеру</button>' : ''}</div>
      ${S.cfg?.photos ? '<div id="photos-slot"></div>' : ''}
      ${ready ? `<div class="alert good"><b>Букет собран</b>Менеджер передаст его в доставку.</div><a class="btn big" href="#assembly">К списку</a>`
        : `<h2 style="margin:18px 0 10px">Проверка перед отправкой</h2>${d.order.checks.map((c, i) => `<label class="chk ${ticks[i] ? 'on' : ''} ${unread ? 'off' : ''}"><input type="checkbox" data-i="${i}" ${ticks[i] ? 'checked' : ''} ${unread ? 'disabled' : ''}><span>${c}</span></label>`).join('')}
        <div class="sticky-cta"><button class="btn pri big" id="done" ${unread || !all ? 'disabled' : ''}>Букет собран</button>
        ${unread ? '<p class="small muted" style="margin-top:6px;text-align:center">Сначала нажмите «Прочитал(а)»</p>' : !all ? `<p class="small muted" style="margin-top:6px;text-align:center">Отмечено ${ticks.filter(Boolean).length} из ${ticks.length}</p>` : ''}</div>`}</div>`;
    $$('[data-i]').forEach(c => c.onchange = () => { ticks[+c.dataset.i] = c.checked; draw(); });
    mountPhotos(o, true);
    $('#ack')?.addEventListener('click', async e => {
      busy(e.currentTarget, true, 'Подтверждаем…'); S.busy = true;
      try { await api('POST', `/orders/${id}/ack`, { rev: o.sent_rev }); lastJson = ''; await load(); } catch (x) { toast(errMsg(x), 'bad'); lastJson = ''; load().catch(() => {}); } finally { S.busy = false; }
    });
    $('#ask')?.addEventListener('click', () => {
      const PRESETS = ['Нет нужных цветов — чем заменить?', 'Уточните текст открытки', 'Уточните упаковку', 'Не успеваю ко времени'];
      modal({ title: `Вопрос по заказу №${o.number}`, body: `<div class="chips" style="margin-bottom:10px">${PRESETS.map(t => `<button type="button" class="chip" data-pre="${esc(t)}">${esc(t)}</button>`).join('')}</div>
        <div class="fld"><label for="qtext">Вопрос</label><textarea id="qtext" rows="3" maxlength="300" placeholder="Что нужно уточнить?"></textarea></div><div class="errtxt" id="merr" role="alert"></div>`,
        onOpen: root => { root.addEventListener('click', e => { const p = e.target.closest('[data-pre]'); if (p) { $('#qtext').value = p.dataset.pre; $('#qtext').focus(); } }); },
        actions: [{ label: 'Отмена' }, { label: 'Отправить менеджеру', cls: 'pri', stay: true, onClick: async close => {
          const text = $('#qtext').value.trim();
          if (!text) { $('#merr').textContent = 'Напишите вопрос'; return false; }
          try { await api('POST', `/orders/${id}/question`, { text }); close(); toast('Вопрос отправлен менеджеру', 'good'); lastJson = ''; await load(); }
          catch (x) { $('#merr').textContent = errMsg(x); return false; } } }] });
    });
    $('#done')?.addEventListener('click', async e => {
      busy(e.currentTarget, true, 'Отправляем…'); S.busy = true;
      try { await api('POST', `/orders/${id}/complete`, { rev: o.sent_rev, checklist: ticks }); toast(`Заказ №${o.number} собран`, 'good'); go('assembly'); }
      catch (x) { toast(errMsg(x), 'bad'); lastJson = ''; load().catch(() => {}); } finally { S.busy = false; }
    });
  };
  S.pollFn = load; startPoll(load, 6000); await load();
};

/* ---------- клиенты ---------- */
S.cf = null;  // фильтр клиентов: живёт, пока открыта вкладка
const CF_MSG = 'Здравствуйте, {имя}! Это студия «{студия}». ';
const cfDefaults = () => ({ sum_min: '', sum_max: '', from: `${(S.today || '').slice(0, 4)}-01-01`, to: S.today, orders_min: '', idle_days: '', flower: '', sort: 'sum', msg: CF_MSG });
pages.clients = async (_, my) => {
  const f = S.cf || cfDefaults(), dir = S.user.role === 'director';
  const presets = [['big', '100 000 ₸ и больше за год'], ['lost', 'Не заказывали 90 дней'], ['loyal', '3 заказа и больше за год']];
  view().innerHTML = pageHead('Клиенты', 'Все, кто хоть раз заказывал', dir ? '<button class="btn" id="loyBtn">Бонусы и скидки</button>' : '') + `<div id="rem" style="margin-bottom:14px"></div>
    <details class="card cf" id="cf" ${S.cf ? 'open' : ''}><summary><b>Подобрать клиентов</b> <span class="muted small">— кому написать о свежей поставке или напомнить о себе</span></summary>
      <div class="chips cf-pre">${presets.map(([k, l]) => `<button type="button" class="chip" data-pre="${k}">${l}</button>`).join('')}</div>
      <form id="cff" class="cf-grid" novalidate>
        <div class="fld" data-fld="sum_min"><label for="cf-min">Сумма выполненных заказов от, ₸</label><input id="cf-min" data-c="sum_min" type="text" inputmode="numeric" placeholder="100 000" value="${esc(f.sum_min)}"></div>
        <div class="fld" data-fld="sum_max"><label for="cf-max">до, ₸</label><input id="cf-max" data-c="sum_max" type="text" inputmode="numeric" placeholder="без ограничения" value="${esc(f.sum_max)}"></div>
        <div class="fld" data-fld="from"><label for="cf-from">За период с</label><input id="cf-from" data-c="from" type="date" value="${esc(f.from)}"></div>
        <div class="fld" data-fld="to"><label for="cf-to">по</label><input id="cf-to" data-c="to" type="date" value="${esc(f.to)}"></div>
        <div class="fld" data-fld="orders_min"><label for="cf-cnt">Заказов за период от</label><input id="cf-cnt" data-c="orders_min" type="number" min="0" inputmode="numeric" placeholder="1" value="${esc(f.orders_min)}"></div>
        <div class="fld" data-fld="idle_days"><label for="cf-idle">Не заказывали, дней</label><input id="cf-idle" data-c="idle_days" type="number" min="1" inputmode="numeric" placeholder="например 90" value="${esc(f.idle_days)}"></div>
        <div class="fld" data-fld="flower"><label for="cf-fl">Цветок в составе</label><input id="cf-fl" data-c="flower" type="text" maxlength="40" placeholder="пионы" value="${esc(f.flower)}"><div class="hint">Из позиций склада в заказе</div></div>
        <div class="fld"><label for="cf-sort">Сначала</label><select id="cf-sort" data-c="sort"><option value="sum" ${f.sort === 'sum' ? 'selected' : ''}>Больше сумма</option><option value="last" ${f.sort === 'last' ? 'selected' : ''}>Недавно заказывали</option></select></div>
        <div class="fld cf-msg"><label for="cf-msg">Заготовка сообщения</label><textarea id="cf-msg" data-c="msg" rows="2" maxlength="500">${esc(f.msg)}</textarea><div class="hint">{имя} заменится на имя клиента. Пишете каждому сами, по одному — без рассылок.</div></div>
        <div class="form-actions cf-act"><button class="btn pri" type="submit">Показать</button><button class="btn ghost" type="button" id="cf-reset">Сбросить</button></div>
      </form></details>
    <div class="toolbar"><input class="search" type="search" id="q" placeholder="Имя или телефон" aria-label="Поиск клиента" ${S.cf ? 'disabled' : ''}></div><div id="list">${skeleton(4)}</div>`;
  const plain = c => `<a class="list-row" href="#client/${c.id}" style="color:inherit"><div class="grow"><b>${esc(c.name)}</b><div class="muted small">${esc(fmtPhone(c.phone))}${c.last_order ? ` · последний заказ ${fmtDay(c.last_order)}` : ''}</div></div><div style="text-align:right"><b>${c.orders_count} зак.</b><div class="muted small">${money(c.total)}</div></div></a>`;
  const msgFor = c => (S.cf.msg || '').replaceAll('{имя}', c.name.split(' ')[0]).replaceAll('{студия}', S.tenant.name);
  const hit = c => `<div class="list-row cf-row"><a class="grow" href="#client/${c.id}" style="color:inherit"><b>${esc(c.name)}</b><div class="muted small">${esc(fmtPhone(c.phone))} · ${c.last_order ? `последний заказ ${fmtDay(c.last_order)}` : 'заказов нет'}${c.bonus > 0 ? ` · бонусов ${c.bonus}` : ''}</div></a>
      <div class="cf-sum"><b>${money(c.total)}</b><div class="muted small">${c.orders_count} ${plural(c.orders_count, 'заказ', 'заказа', 'заказов')}</div></div>
      <a class="btn sm" href="${esc(waLink(c.phone, msgFor(c)))}" target="_blank" rel="noopener" aria-label="Написать ${esc(c.name)} в WhatsApp">WhatsApp</a></div>`;
  const load = async () => {
    if (stale(my) || !$('#q')) return; // поиск отложен на 0,3 с — за это время могли уйти на другую страницу
    if (S.cf) {
      const qs = new URLSearchParams(Object.entries(S.cf).filter(([k, v]) => k !== 'msg' && String(v).trim() !== '').map(([k, v]) => [k, String(v).replace(/\s/g, k === 'flower' ? ' ' : '')]));
      if (![...qs.keys()].some(k => !['sort', 'from', 'to'].includes(k))) qs.set('sum_min', '0');
      let r; try { r = await api('GET', '/clients?' + qs); } catch (e) { if (e.fields) fieldErrors($('#cff'), e.fields); $('#list').innerHTML = ''; toast(errMsg(e), 'bad'); return; }
      if (stale(my)) return; fieldErrors($('#cff'), {});
      const sum = r.clients.reduce((a, c) => a + c.total, 0);
      $('#list').innerHTML = r.clients.length ? `<p class="small cf-count"><b>${r.clients.length} ${plural(r.clients.length, 'клиент', 'клиента', 'клиентов')}</b> · заказы за ${fmtDay(r.filter.from)} — ${fmtDay(r.filter.to)} на ${money(sum)}${r.clients.length >= 500 ? ' · показаны первые 500' : ''}</p><div class="card" style="padding:4px 18px">${r.clients.map(hit).join('')}</div>`
        : '<div class="card empty"><b>Под фильтр никто не подходит</b>Уменьшите сумму или расширьте период.</div>';
      return;
    }
    const q = $('#q').value.trim(); const r = await api('GET', '/clients' + (q ? '?q=' + encodeURIComponent(q) : '')); if (stale(my)) return;
    $('#list').innerHTML = r.clients.length ? `<div class="card" style="padding:4px 18px">${r.clients.map(plain).join('')}</div>`
      : `<div class="card empty"><b>${q ? 'Никого не нашли' : 'Клиентов пока нет'}</b>Клиенты появляются автоматически при создании заказа.</div>`;
  };
  const read = () => Object.fromEntries($$('#cff [data-c]').map(i => [i.dataset.c, i.value.trim()]));
  const fill = v => $$('#cff [data-c]').forEach(i => { i.value = v[i.dataset.c] ?? ''; });
  $('#cff').onsubmit = e => { e.preventDefault(); S.cf = read(); $('#q').disabled = true; $('#q').value = ''; load(); };
  $('#cf-reset').onclick = () => { S.cf = null; fill(cfDefaults()); fieldErrors($('#cff'), {}); $('#q').disabled = false; load(); };
  $('.cf-pre').onclick = e => {
    const b = e.target.closest('[data-pre]'); if (!b) return;
    const y = new Date(Date.UTC(+S.today.slice(0, 4) - 1, +S.today.slice(5, 7) - 1, +S.today.slice(8, 10) + 1)).toISOString().slice(0, 10);
    const v = { ...cfDefaults(), msg: $('#cf-msg').value, from: y, ...{ big: { sum_min: '100000' }, lost: { idle_days: '90', sort: 'last', from: '2000-01-01' }, loyal: { orders_min: '3' } }[b.dataset.pre] };
    fill(v); S.cf = read(); $('#q').disabled = true; load();
  };
  let t; $('#q').oninput = () => { clearTimeout(t); t = setTimeout(() => load().catch(e => toast(errMsg(e), 'bad')), 300); };
  if (dir) $('#loyBtn').onclick = () => loyaltySettings();
  remindersBox($('#rem'));
  await load();
};
/* Бонусы и скидки (директор) — раньше были в «Каналах и городе» (PRD-4) */
async function loyaltySettings() {
  const loy = await api('GET', '/loyalty'), ro = S.tenant.is_demo;
  modal({ title: 'Бонусы постоянным клиентам', body: `<p class="muted small">За выполненный заказ клиент получает процент от оплаченной суммы бонусами (1 бонус = 1 ₸) и может оплатить ими часть следующего заказа. 0 % — бонусы выключены. Личную скидку клиенту ставят в его профиле.</p>
      ${ro ? '<p class="muted small">В демо-студии правила не меняются: начисляем 5 %, оплатить можно до 30 % заказа.</p>' : ''}
      <form id="loyf" novalidate><div class="grid2"><div class="fld" data-fld="cashback_pct"><label for="cb">Начислять, % от оплаты</label><input id="cb" type="text" inputmode="decimal" value="${pctText(loy.cashback_pct)}" ${ro ? 'disabled' : ''}><div class="hint">Например 5 или 2,5; до 30</div></div>
        <div class="fld" data-fld="bonus_max_pct"><label for="bm">Оплатить бонусами можно до, % заказа</label><input id="bm" type="number" min="0" max="100" inputmode="numeric" value="${loy.bonus_max_pct}" ${ro ? 'disabled' : ''}></div></div></form>`,
    actions: ro ? [{ label: 'Закрыть' }] : [{ label: 'Отмена' }, { label: 'Сохранить правила', cls: 'pri', stay: true, onClick: async close => {
      const f = $('#loyf'); fieldErrors(f, {});
      try { const x = await api('PUT', '/settings/loyalty', { cashback_pct: $('#cb').value, bonus_max_pct: $('#bm').value }); close(); toast(x.enabled ? `Бонусы включены: ${pctText(x.cashback_pct)} %` : 'Бонусы выключены', 'good'); }
      catch (x) { if (x.fields) fieldErrors(f, x.fields); toast(errMsg(x), 'bad'); return false; }
    } }] });
}
/* Возврат из «Выполнен» (PRD-5): только директор, причина обязательна. Бонусы за заказ откатываются, оплаты и склад не меняются. */
function reopenModal(o, reload) {
  const oldMonth = (o.due_date || '').slice(0, 7) < (S.today || '').slice(0, 7);
  modal({ title: `Вернуть заказ №${o.number} из «Выполнен»?`,
    body: `<div class="fld"><span class="lbl" id="ro-l">Куда вернуть</span>${seg('ro', [['delivery', 'Доставка'], ['ready', 'Собран']], o.delivery === 'pickup' ? 'ready' : 'delivery', 'Куда вернуть')}</div>
      <div class="fld" data-fld="reason"><label for="ro-r">Причина <span class="req">*</span></label><textarea id="ro-r" rows="3" maxlength="300" placeholder="Например: менеджер отметил не тот заказ"></textarea><div class="hint">Видна всем в истории заказа и в журнале</div></div>
      <ul class="small muted ro-what"><li>Бонусы, начисленные клиенту за этот заказ, спишутся${o.bonus_accrued ? ` (${o.bonus_accrued})` : ''}.</li><li>Оплаты и касса не меняются, цветы на склад не возвращаются.</li><li>В истории появится красная метка с вашим именем.</li></ul>
      ${oldMonth ? `<div class="alert warn" style="margin:8px 0 0"><b>Заказ прошлого месяца</b>Выручка ${esc(fmtDay(o.due_date))} уменьшится, пока заказ снова не станет «Выполнен».</div>` : ''}
      <div class="errtxt" id="ro-err" role="alert"></div>`,
    actions: [{ label: 'Отмена' }, { label: 'Вернуть', cls: 'danger', stay: true, onClick: async close => {
      const to = $('[data-seg=ro] [aria-pressed=true]').dataset.val, reason = $('#ro-r').value.trim();
      if (!reason) { $('#ro-err').textContent = 'Напишите причину'; $('#ro-r').focus(); return false; }
      try { await api('POST', `/orders/${o.id}/reopen`, { status: to, reason }); close(); toast(`№${o.number} возвращён: ${STATUS[to]}`, 'good'); await reload(); }
      catch (x) { $('#ro-err').textContent = x.fields?.reason || x.fields?.status || errMsg(x); return false; }
    } }] });
  $('[data-seg=ro]').onclick = e => { const b = e.target.closest('[data-val]'); if (!b) return; $$('[data-seg=ro] button').forEach(x => x.setAttribute('aria-pressed', x === b)); };
  setTimeout(() => $('#ro-r')?.focus(), 50);
}
/* Повтор заказа: всё, кроме даты, времени и оплаты; можно подменить получателя или дату */
const prefillOf = (o, extra = {}) => ({ name: o.name, phone: fmtPhone(o.phone), recipient_name: o.recipient_name, recipient_phone: fmtPhone(o.recipient_phone), delivery: o.delivery,
  addr: o.addr, addr_parts: o.addr_parts, items: o.items, lines: o.lines, svc: o.svc, pack: o.pack, card: o.card, comment: o.comment, price: o.price || '', channel: o.channel, ...extra });
const daysText = n => (n === 0 ? 'сегодня' : n === 1 ? 'завтра' : `через ${n} ${plural(n, 'день', 'дня', 'дней')}`);
const dateTitle = x => `${x.title}${x.recipient_name && !x.title.toLowerCase().includes(x.recipient_name.toLowerCase()) ? ` · ${x.recipient_name}` : ''}${x.age ? ` · ${x.age} ${plural(x.age, 'год', 'года', 'лет')}` : ''}`;
/* «Скоро праздники»: даты заказчиков на 2 недели вперёд. Пора связаться — подсвечено; «Связались» убирает до следующего года */
async function remindersBox(box, { compact = false } = {}) {
  let r; try { r = await api('GET', '/reminders', undefined, { retry: false }); } catch { box.innerHTML = ''; return; }
  if (!box.isConnected) return;
  const items = r.items, due = items.filter(x => x.due), shown = compact ? due : items, anniv = r.anniv || [];
  if (!items.length && !anniv.length) { box.innerHTML = compact ? '' : '<div class="card empty"><b>В ближайшие две недели праздников нет</b>Добавляйте дни рождения и годовщины в профиль клиента — здесь появится напоминание.</div>'; return; }
  const row = x => `<div class="rem ${x.due ? 'due' : ''}" data-rid="${x.id}"><div class="grow"><b>${esc(daysText(x.days_left))} · ${esc(dateTitle(x))}</b>
      <div class="muted small">Заказчик: <a href="#client/${x.client_id}">${esc(x.client_name)}</a> · ${phoneLink(x.client_phone)} · ${esc(fmtDay(x.next))}</div></div>
    <div class="row wrap"><button class="btn sm pri" data-rnew="${x.id}">Новый заказ</button><a class="btn sm" href="${esc(waLink(x.client_phone, `Здравствуйте, ${x.client_name.split(' ')[0]}! ${fmtDay(x.next)} — ${x.title.toLowerCase()}${x.recipient_name ? ` (${x.recipient_name})` : ''}. Подготовить букет${x.last_order_id ? ', как в прошлый раз' : ''}? Доставим к нужному времени.`))}" target="_blank" rel="noopener">WhatsApp</a><button class="btn sm ghost" data-rdone="${x.id}">Связались</button></div></div>`;
  const arow = x => `<div class="rem due anniv" data-aid="${x.id}"><div class="grow"><b>${esc(daysText(x.days_left))} · год с заказа №${x.number}</b>
      <div class="small">${esc(x.client_name)}${x.recipient_name ? ` → ${esc(x.recipient_name)}` : ''} · ${esc(fmtDay(x.was))}: ${esc(x.lines.length ? x.lines.join(', ') : x.items || 'букет')}</div>
      <div class="muted small">${phoneLink(x.client_phone)} · похоже на повод: день рождения, годовщина, праздник</div></div>
    <div class="row wrap"><button class="btn sm pri" data-arep="${x.id}">Повторить заказ</button><a class="btn sm" href="${esc(waLink(x.client_phone, `Здравствуйте, ${x.client_name.split(' ')[0]}! Год назад, ${fmtDay(x.was)}, вы заказывали у нас букет${x.recipient_name ? ` для ${x.recipient_name}` : ''}. Подготовить букет и в этот раз? Доставим к нужному времени.`))}" target="_blank" rel="noopener">WhatsApp</a><button class="btn sm ghost" data-ahide="${x.id}">Скрыть</button></div></div>`;
  box.innerHTML = shown.length || anniv.length || compact === false ? `<div class="card rems"><div class="row between wrap"><h2 style="margin:0">Скоро праздники</h2>${compact && items.length > shown.length ? `<a class="small" href="#clients">ещё ${items.length - shown.length} в ближайшие ${r.days} дней</a>` : ''}</div>${anniv.map(arow).join('')}${shown.map(row).join('')}</div>`
    : `<p class="small muted rem-more">Скоро праздники: ${items.length} в ближайшие ${r.days} дней — <a href="#clients">посмотреть</a></p>`;
  box.onclick = async e => {
    const n = e.target.closest('[data-rnew]'), d = e.target.closest('[data-rdone]'), ar = e.target.closest('[data-arep]'), ah = e.target.closest('[data-ahide]');
    if (ar) {
      const x = anniv.find(i => i.id === ar.dataset.arep); busy(ar, true);
      try { const o = (await api('GET', '/orders/' + x.id)).order; S.prefill = { ...prefillOf(o, { price: '' }), due_date: x.next }; go('new'); } catch (err) { busy(ar, false); toast(errMsg(err), 'bad'); }
    }
    if (ah) { busy(ah, true); try { await api('POST', `/reminders/anniv/${ah.dataset.ahide}/hide`, {}); toast('Скрыто: по этому заказу больше не напомним', 'good'); remindersBox(box, { compact }); } catch (err) { busy(ah, false); toast(errMsg(err), 'bad'); } }
    if (n) {
      const x = items.find(i => i.id === n.dataset.rnew); busy(n, true);
      try {
        const o = x.last_order_id ? (await api('GET', '/orders/' + x.last_order_id)).order : null;
        S.prefill = o ? prefillOf(o, { price: '' }) : { name: x.client_name, phone: fmtPhone(x.client_phone), recipient_name: x.recipient_name, recipient_phone: fmtPhone(x.recipient_phone) };
        S.prefill.due_date = x.next; go('new');
      } catch (err) { busy(n, false); toast(errMsg(err), 'bad'); }
    }
    if (d) { busy(d, true); try { await api('POST', `/reminders/${d.dataset.rdone}/done`, {}); toast('Отмечено: до следующего года не напомним', 'good'); remindersBox(box, { compact }); } catch (err) { busy(d, false); toast(errMsg(err), 'bad'); } }
  };
}
/* Важные даты в профиле: список и добавление (день и месяц обязательны, год — чтобы показать «исполняется N лет») */
function datesCard(dates, recipients, { clientId, recipientId = null }) {
  return `<div class="card" id="dates"><h2>Важные даты</h2>${dates.length ? dates.map(x => `<div class="list-row"><div class="grow"><b>${esc(x.title)}</b>${x.recipient_name && !recipientId ? ` <span class="muted">· ${esc(x.recipient_name)}</span>` : ''}<div class="muted small">${String(x.day).padStart(2, '0')}.${String(x.month).padStart(2, '0')}${x.year ? '.' + x.year : ''} · ${esc(daysText(x.days_left))}${x.due ? ' · <b class="warn-t">пора связаться</b>' : ''}</div></div><button class="btn sm ghost" data-ddel="${x.id}" aria-label="Удалить дату: ${esc(x.title)}">×</button></div>`).join('') : '<p class="muted small">Дней рождения и годовщин пока нет. За 3 дня до даты напоминание появится на доске заказов.</p>'}
    <form id="datef" class="date-form" novalidate><div class="fld" data-fld="title"><label for="dt-title">Что за дата</label><input id="dt-title" type="text" maxlength="80" placeholder="День рождения мамы" list="date-titles"></div>
      <div class="fld" data-fld="date"><label for="dt-date">Дата</label><input id="dt-date" type="date"><div class="hint">Год можно не знать — поставьте любой</div></div>
      ${!recipientId && recipients.length ? `<div class="fld"><label for="dt-rec">Для кого</label><select id="dt-rec"><option value="">Сам заказчик</option>${recipients.map(r => `<option value="${r.id}">${esc(r.name || fmtPhone(r.phone))}</option>`).join('')}</select></div>` : ''}
      <label class="chk-inline"><input type="checkbox" id="dt-noyear"> Год неизвестен</label>
      <button class="btn" type="submit">+ Добавить дату</button></form>
    <datalist id="date-titles">${['День рождения', 'День рождения мамы', 'Годовщина свадьбы', 'День рождения жены', 'День рождения мужа', '8 Марта'].map(t => `<option value="${t}">`).join('')}</datalist></div>`;
}
function bindDates(root, clientId, recipientId, reload) {
  const f = $('#datef', root); if (!f) return;
  f.onsubmit = async e => {
    e.preventDefault(); fieldErrors(f, {});
    const v = $('#dt-date', f).value, btn = $('button[type=submit]', f);
    const body = { title: $('#dt-title', f).value.trim(), date: v && $('#dt-noyear', f).checked ? v.slice(5) : v, recipient_id: recipientId || $('#dt-rec', f)?.value || null };
    busy(btn, true);
    try { await api('POST', `/clients/${clientId}/dates`, body); toast('Дата добавлена', 'good'); await reload(); }
    catch (x) { busy(btn, false); if (x.fields && Object.keys(x.fields).length) fieldErrors(f, x.fields); else toast(errMsg(x), 'bad'); }
  };
  $('#dates', root).addEventListener('click', async e => { // карточка пересоздаётся при каждой перерисовке — обработчик не копится
    const b = e.target.closest('[data-ddel]'); if (!b) return;
    busy(b, true); try { await api('DELETE', `/clients/${clientId}/dates/${b.dataset.ddel}`); toast('Дата удалена'); await reload(); } catch (x) { busy(b, false); toast(errMsg(x), 'bad'); }
  });
}
/* Бонусы и личная скидка клиента. Ручное начисление — только директор, с причиной */
const BONUS_KIND = { accrue: 'Начислено', revoke: 'Отменено начисление', redeem: 'Оплата бонусами', refund: 'Возврат бонусов', manual: 'Вручную' };
function loyaltyCard(L) {
  const dir = S.user.role === 'director';
  return `<div class="card" id="loy"><h2>Бонусы и скидка</h2>
    <div class="loy-bal"><span>Бонусов на счёте</span><b>${pts(L.bonus)}</b></div>
    <p class="muted small">${+L.cashback_pct ? `Начисляем ${pctText(L.cashback_pct)} % от оплаченных заказов; бонусами можно оплатить до ${L.bonus_max_pct} % заказа. 1 бонус = 1 ₸.` : `Начисление бонусов выключено${dir ? ' — включите в <a href="#clients">«Клиенты» → «Бонусы и скидки»</a>' : ' (включает директор)'}.`}</p>
    <form id="discf" class="disc-form" novalidate><div class="fld" data-fld="discount_pct"><label for="disc">Личная скидка, %</label><input id="disc" type="number" min="0" max="50" inputmode="numeric" value="${L.discount_pct || 0}"><div class="hint">Предложим в новом заказе этого клиента; применяет менеджер</div></div><button class="btn" type="submit">Сохранить скидку</button></form>
    ${dir ? `<details class="loy-manual"><summary>Начислить или списать вручную</summary><form id="bonf" novalidate><div class="grid2"><div class="fld" data-fld="delta"><label for="bon-d">Бонусов</label><input id="bon-d" type="number" inputmode="numeric" placeholder="1000 или -500"></div>
      <div class="fld" data-fld="note"><label for="bon-n">Причина</label><input id="bon-n" type="text" maxlength="200" placeholder="Подарок на день рождения"></div></div><button class="btn" type="submit">Провести</button></form></details>` : ''}
    ${L.moves.length ? `<ul class="loy-moves">${L.moves.slice(0, 8).map(m => `<li><b class="${m.delta > 0 ? 'pos' : ''}">${m.delta > 0 ? '+' : '−'}${pts(Math.abs(m.delta))}</b><span class="grow">${BONUS_KIND[m.kind] || m.kind}${m.number ? ` · <a href="#order/${m.order_id}">№${m.number}</a>` : ''}${m.note && m.kind === 'manual' ? ` · ${esc(m.note)}` : ''}</span><span class="muted small">${esc(fmtWhen(m.at))}</span></li>`).join('')}</ul>` : ''}</div>`;
}
function bindLoyaltyCard(cid, reload) {
  $('#discf').onsubmit = async e => {
    e.preventDefault(); const f = e.target, b = $('button', f); fieldErrors(f, {}); busy(b, true);
    try { const r = await api('PUT', `/clients/${cid}/discount`, { discount_pct: $('#disc').value }); toast(r.discount_pct ? `Личная скидка ${r.discount_pct} % сохранена` : 'Личная скидка убрана', 'good'); }
    catch (x) { if (x.fields) fieldErrors(f, x.fields); toast(errMsg(x), 'bad'); } finally { busy(b, false); }
  };
  const bf = $('#bonf'); if (!bf) return;
  bf.onsubmit = async e => {
    e.preventDefault(); const b = $('button[type=submit]', bf); fieldErrors(bf, {}); busy(b, true);
    try { const r = await api('POST', `/clients/${cid}/bonus`, { delta: $('#bon-d').value, note: $('#bon-n').value }); toast(`Готово. Бонусов на счёте: ${pts(r.bonus)}`, 'good'); await reload(); }
    catch (x) { busy(b, false); if (x.fields) fieldErrors(bf, x.fields); toast(errMsg(x), 'bad'); }
  };
}
const orderRows = orders => orders.length ? orders.map(o => `<div class="list-row"><a href="#order/${o.id}" class="grow" style="color:inherit"><b>№${o.number} · ${fmtDay(o.due_date)}</b> ${statusBadge(o.status)}<div class="muted small">${esc(itemsText(o))}${o.recipient_name ? ' · для ' + esc(o.recipient_name) : ''} · ${money(o.price)}</div></a><button class="btn sm" data-rep="${o.id}">Повторить</button></div>`).join('') : '<p class="muted">Заказов нет</p>';
pages.client = async (id, my) => {
  const load = async () => {
    const r = await api('GET', `/clients/${id}/profile`); if (stale(my)) return;
    const c = r.client, st = r.stats, first = c.name.split(' ')[0];
    view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#clients">← Клиенты</a></p>${pageHead(esc(c.name), `${phoneLink(c.phone)}${st.first_order ? ` · клиент с ${esc(fmtDate(st.first_order))}` : ''}`, `<button class="btn pri" id="again">Новый заказ</button><a class="btn" href="${esc(waLink(c.phone, `Здравствуйте, ${first}!`))}" target="_blank" rel="noopener">WhatsApp</a>`)}
      <div class="kpis">${kpi('Заказов', st.orders_count, st.cancelled ? `ещё отменено: ${st.cancelled}` : st.last_order ? `последний ${fmtDay(st.last_order).toLowerCase()}` : '')}${kpi('Сумма заказов', money(st.total), st.top_channel ? `чаще через ${esc(st.top_channel)}` : '')}${kpi('Средний чек', money(st.avg_check), st.every_days ? `заказывает примерно раз в ${st.every_days} ${plural(st.every_days, 'день', 'дня', 'дней')}` : '')}${kpi('Не оплачено', money(st.unpaid), st.unpaid ? 'по всем заказам' : 'долгов нет', st.unpaid ? 'bad' : 'good')}</div>
      <div class="two"><div class="stack">
        <div class="card" id="recs"><h2>Кому дарит</h2>${r.recipients.length ? r.recipients.map(x => `<div class="list-row"><a class="grow" href="#recipient/${x.id}" style="color:inherit"><b>${esc(x.name || 'Без имени')}</b><div class="muted small">${esc(fmtPhone(x.phone) || 'без телефона')} · ${x.orders_count} ${plural(x.orders_count, 'заказ', 'заказа', 'заказов')}${x.last_order ? ` · последний ${esc(fmtDay(x.last_order).toLowerCase())}` : ''}${x.note ? ` · ${esc(x.note.slice(0, 60))}` : ''}</div></a><button class="btn sm" data-forrec="${x.id}" aria-label="Новый заказ для ${esc(x.name || fmtPhone(x.phone))}">Новый заказ</button></div>`).join('') : '<p class="muted small">Заказывает для себя. Получатели появятся сами, когда в заказе указан другой человек.</p>'}</div>
        ${datesCard(r.dates, r.recipients, { clientId: c.id })}
        <div class="card"><h2>Адреса доставки</h2>${r.addresses.length ? r.addresses.map((a, i) => `<div class="list-row"><div class="grow"><b>${esc(a.addr)}</b><div class="muted small">${a.recipient_name ? esc(a.recipient_name) + ' · ' : ''}${a.cnt} ${plural(a.cnt, 'раз', 'раза', 'раз')} · последний ${esc(fmtDay(a.last).toLowerCase())}</div></div><button class="btn sm" data-addr="${i}">Заказ сюда</button></div>`).join('') : '<p class="muted small">Доставок ещё не было.</p>'}</div>
        <div class="card"><h2>История заказов (${r.orders.length})</h2>${orderRows(r.orders)}</div></div>
      <div class="stack">${loyaltyCard(r.loyalty)}<div class="card"><h2>О клиенте</h2><div class="fld"><label for="note">Заметка</label><textarea id="note" rows="4" maxlength="500" placeholder="Любит пионы, не любит гипсофилу. Звонить после 12:00">${esc(c.note)}</textarea><div class="hint">Видят менеджеры и директор, флорист — нет</div></div><button class="btn pri" id="saveC">Сохранить заметку</button></div>
        <div class="card"><h2>Чаще всего берёт</h2>${r.favorites.length ? `<ul class="lines-list">${r.favorites.map(x => `<li><span>${esc(x.name)}</span><span class="muted">${x.orders} ${plural(x.orders, 'заказ', 'заказа', 'заказов')} · ${x.qty} шт</span></li>`).join('')}</ul>` : '<p class="muted small">Появится, когда в заказах будут цветы со склада.</p>'}</div></div></div>`;
    const last = r.orders.find(o => o.status !== 'cancelled') || r.orders[0];
    view().onclick = e => {
      const rp = e.target.closest('[data-rep]'); if (rp) { S.prefill = prefillOf(r.orders.find(o => o.id === rp.dataset.rep)); go('new'); return; }
      const fr = e.target.closest('[data-forrec]');
      if (fr) { const x = r.recipients.find(i => i.id === fr.dataset.forrec), lo = r.orders.find(o => o.recipient_id === x.id); S.prefill = lo ? prefillOf(lo, { price: '' }) : { name: c.name, phone: fmtPhone(c.phone), recipient_name: x.name, recipient_phone: fmtPhone(x.phone) }; go('new'); return; }
      const ad = e.target.closest('[data-addr]');
      if (ad) { const a = r.addresses[+ad.dataset.addr]; S.prefill = { name: c.name, phone: fmtPhone(c.phone), delivery: 'delivery', addr: a.addr, addr_parts: a.addr_parts, channel: last?.channel }; go('new'); }
    };
    $('#again').onclick = () => { S.prefill = last ? { name: last.name, phone: fmtPhone(last.phone), delivery: last.delivery, addr: last.addr, addr_parts: last.addr_parts, channel: last.channel } : { name: c.name, phone: fmtPhone(c.phone) }; go('new'); };
    $('#saveC').onclick = async e => { busy(e.currentTarget, true); try { await api('PATCH', '/clients/' + id, { note: $('#note').value }); toast('Заметка сохранена', 'good'); } catch (x) { toast(errMsg(x), 'bad'); } finally { busy(e.currentTarget, false); } };
    bindDates(view(), c.id, null, load);
    bindLoyaltyCard(c.id, load);
  };
  await load();
};
pages.recipient = async (id, my) => {
  const load = async () => {
    const r = await api('GET', '/recipients/' + id); if (stale(my)) return;
    const x = r.recipient;
    view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#client/${x.client_id}">← ${esc(x.client_name)}</a></p>${pageHead(esc(x.name || fmtPhone(x.phone)), `${x.phone ? phoneLink(x.phone) + ' · ' : ''}получатель букетов от <a href="#client/${x.client_id}">${esc(x.client_name)}</a>`, '<button class="btn pri" id="again">Новый заказ для получателя</button>')}
      <div class="kpis small3">${kpi('Букетов', x.orders_count)}${kpi('На сумму', money(x.total))}${kpi('Последний', x.last_order ? esc(fmtDay(x.last_order)) : '—')}</div>
      <div class="two"><div class="stack"><div class="card"><h2>Заказы</h2>${orderRows(r.orders)}</div></div>
        <div class="stack"><div class="card"><h2>О получателе</h2><div class="fld"><label for="rname">Имя</label><input id="rname" type="text" maxlength="120" value="${esc(x.name)}"></div>
          <div class="fld" data-fld="note"><label for="rnote">Заметка</label><textarea id="rnote" rows="3" maxlength="500" placeholder="Любит белые цветы, аллергия на лилии, домофон не работает">${esc(x.note)}</textarea></div><button class="btn pri" id="saveR">Сохранить</button></div>
          ${datesCard(r.dates, [], { clientId: x.client_id, recipientId: x.id })}</div></div>`;
    view().onclick = e => { const rp = e.target.closest('[data-rep]'); if (rp) { S.prefill = prefillOf(r.orders.find(o => o.id === rp.dataset.rep)); go('new'); } };
    $('#again').onclick = () => { const o = r.orders.find(i => i.status !== 'cancelled'); S.prefill = o ? prefillOf(o, { price: '' }) : { name: x.client_name, phone: fmtPhone(x.client_phone), recipient_name: x.name, recipient_phone: fmtPhone(x.phone) }; go('new'); };
    $('#saveR').onclick = async e => { const b = e.currentTarget; busy(b, true); try { await api('PATCH', '/recipients/' + id, { name: $('#rname').value, note: $('#rnote').value }); toast('Сохранено', 'good'); } catch (err) { if (err.fields) fieldErrors(view(), err.fields); toast(errMsg(err), 'bad'); } finally { busy(b, false); } };
    bindDates(view(), x.client_id, x.id, load);
  };
  await load();
};

/* ---------- склад ---------- */
const WRITEOFF = ['Увяли', 'Сломаны при сборке', 'Брак поставщика', 'Использовано вне заказа', 'Другое'];
const KINDS = [['flower', 'Цветы и зелень', 'из их цен считается цена букета'], ['material', 'Материалы', 'упаковка, ленты, коробки — списываются, в цену букета не входят']];
const kindSelect = (id, v = 'flower') => `<div class="seg" role="radiogroup" aria-label="Тип позиции">${KINDS.map(([k, t]) => `<label class="seg-o"><input type="radio" name="${id}" value="${k}" ${v === k ? 'checked' : ''}> ${k === 'flower' ? 'Цветы' : 'Материалы'}</label>`).join('')}</div>`;
pages.stock = async (_, my) => {
  const isM = isMgr(), isD = S.user.role === 'director'; let items = [], neg = false, resDays = null;
  view().innerHTML = pageHead('Склад', 'Остатки цветов и материалов', (isM ? '<a class="btn pri" href="#receive">Приход по накладной</a>' : '') + '<a class="btn" href="#writeoff">Акт списания</a>' + (isM ? '<a class="btn" href="#losses">Потери</a><button class="btn" id="addItem">+ Позиция</button>' : ''))
    + `<div id="list">${skeleton(4)}</div>${isM ? '<details style="margin-top:16px" id="docsBox"><summary class="muted">Накладные и акты списания</summary><div id="docs" style="margin-top:10px"></div></details>' : ''}
    <details style="margin-top:12px" id="movesBox"><summary class="muted">История движений</summary><div id="moves" style="margin-top:10px"></div></details>
    ${isD ? `<div class="card neg-set"><label class="chk"><input type="checkbox" id="negOk"> <span><b>Разрешить минус по складу</b><span class="muted small">Если цветы продали раньше, чем провели накладную: сборка спишет всё, остаток уйдёт в минус (виден красным), накладная его погасит. По умолчанию выключено.</span></span></label>
      <div class="fld res-set"><label for="resDays"><b>Резерв под заказы</b></label><select id="resDays"><option value="">Все открытые заказы</option>${[3, 7, 14, 30].map(n => `<option value="${n}">Заказы на ${n} ${plural(n, 'день', 'дня', 'дней')} вперёд</option>`).join('')}</select>
        <div class="hint">Что считается «в резерве» и вычитается из «свободно». Заказы на дальние даты можно не резервировать: цветы к ним ещё привезут.</div></div></div>` : ''}`;
  const draw = () => {
    const low = items.filter(i => i.low).length, minus = items.filter(i => i.qty < 0).length;
    if ($('#negOk')) $('#negOk').checked = neg;
    if ($('#resDays')) $('#resDays').value = resDays ?? '';
    $('#list').innerHTML = items.length ? `${minus ? `<div class="alert bad"><b>В минусе: ${minus}</b>Цветы продали раньше накладной — проведите приход, чтобы погасить минус.</div>` : ''}${low ? `<div class="alert warn"><b>Заканчивается: ${low}</b>Позиции ниже минимального остатка отмечены красным.</div>` : ''}${KINDS.map(([k, title, note]) => { const g = items.filter(i => (i.kind || 'flower') === k); return g.length ? `<h2 class="stock-h">${title} <span class="muted small">${note}</span></h2><div class="card st-list" style="padding:4px 18px">${g.map(i => `<div class="list-row"><div class="grow"><b>${esc(i.name)}</b> ${i.low ? '<span class="badge b-alert">Мало</span>' : ''}<div class="bar ${i.low ? 'low' : ''}"><i style="width:${Math.min(100, Math.round(i.qty / Math.max(i.min_qty * 2, i.qty, 1) * 100))}%"></i></div>${i.aliases ? `<div class="muted small">также: ${esc(i.aliases)}</div>` : ''}<div class="muted small">минимум ${i.min_qty} ${esc(i.unit)}${isM ? ` · ${i.price ? `цена ${money(i.price)} за ${esc(i.unit)}` : 'цена не указана'}${i.last_cost ? ` · закупка ${money(i.last_cost)}` : ''}` : ''}</div></div>
      <div class="st-qty"><b class="${i.qty < 0 ? 'neg' : ''}">${i.qty}</b> <span class="muted">${esc(i.unit)}</span>${i.reserved ? `<span class="st-res">в резерве ${i.reserved} · <b class="${i.free < 0 ? 'neg' : ''}">свободно ${i.free}</b></span>` : ''}</div><div class="row">${isM ? `<button class="btn sm" data-price="${i.id}">Цена и тип</button><button class="btn sm" data-recv="${i.id}">Приход</button>` : ''}<button class="btn sm" data-off="${i.id}">Списать</button></div></div>`).join('')}</div>` : ''; }).join('')}`
      : `<div class="card empty"><b>Склад пуст</b>${isM ? 'Заполните его шаблоном типовых цветов и материалов или добавьте позиции по одной.<div style="margin-top:14px"><button class="btn pri" data-tpl>Заполнить из шаблона</button></div>' : 'Позиции добавляет менеджер.'}</div>`;
    if (isM && items.length) $('#list').insertAdjacentHTML('beforeend', '<p style="margin-top:10px"><button class="btn sm" data-tpl>Добавить типовые позиции из шаблона</button></p>');
    $$('[data-tpl]').forEach(b => b.onclick = () => stockTemplateModal(load));
  };
  const load = async () => { const r = await api('GET', '/stock' + brQ('?')); if (stale(my)) return; items = r.items; neg = !!r.allow_negative; resDays = r.reserve_days ?? null; draw(); };
  $('#negOk')?.addEventListener('change', async e => {
    const v = e.target.checked;
    try { await api('PATCH', '/settings/stock', { allow_negative: v }); neg = v; toast(v ? 'Минус по складу разрешён' : 'Минус по складу выключен', 'good'); }
    catch (err) { e.target.checked = !v; toast(errMsg(err), 'bad'); }
  });
  $('#resDays')?.addEventListener('change', async e => {
    const v = e.target.value ? +e.target.value : null;
    try { const x = await api('PATCH', '/settings/stock', { reserve_days: v }); resDays = x.reserve_days; toast(v ? `Резерв: заказы на ${v} ${plural(v, 'день', 'дня', 'дней')} вперёд` : 'Резерв: все открытые заказы', 'good'); await load(); }
    catch (err) { e.target.value = resDays ?? ''; toast(errMsg(err), 'bad'); }
  });
  const loadDocs = async () => {
    const r = await api('GET', '/stock/docs' + brQ('?'));
    $('#docs').innerHTML = r.docs.length ? `<div class="card" style="padding:4px 18px">${r.docs.map(d => `<div class="list-row"><div class="grow"><b>${d.kind === 'receipt' ? `Накладная${d.number ? ' №' + esc(d.number) : ''}${d.supplier ? ' · ' + esc(d.supplier) : ''}` : `Акт списания · ${esc(d.reason)}`}</b>${d.cancelled_at ? ' <span class="badge b-cancelled">Отменена</span>' : ''}
      ${d.cancelled_at ? `<div class="small neg">Отменил(а) ${esc(d.cancelled_by)} ${fmtWhen(d.cancelled_at)}: ${esc(d.cancel_reason)}</div>` : ''}
      <div class="muted small">${d.doc_date ? `от ${fmtDay(d.doc_date)} · ` : ''}${d.lines} ${plural(d.lines, 'позиция', 'позиции', 'позиций')} · ${esc(d.actor_name)}${d.account ? ' · ' + esc(d.account) : ''}${d.note ? ' · ' + esc(d.note) : ''}</div></div>
      <div style="text-align:right">${d.total ? `<b>${money(d.total)}</b>${d.kind === 'writeoff' ? '<div class="muted small">потери по закупке</div>' : ''}` : '<span class="muted small">без цен</span>'}${d.doc_total != null && d.doc_total !== d.total && d.total ? `<div class="small neg">по документу ${money(d.doc_total)}</div>` : ''}<div class="muted small">${fmtWhen(d.at)}</div>${isD && d.kind === 'receipt' && !d.cancelled_at ? `<button class="linkbtn small" data-dcancel="${d.id}">Отменить</button>` : ''}</div></div>`).join('')}</div>` : '<p class="muted">Документов пока нет</p>';
    docs = r.docs;
  };
  let docs = [];
  $('#docs')?.addEventListener('click', e => {
    const b = e.target.closest('[data-dcancel]'); if (!b) return; const d = docs.find(x => x.id === b.dataset.dcancel);
    modal({ title: `Отменить накладную${d.number ? ' №' + d.number : ''}?`, body: `<p class="small">Всё, что пришло по накладной, уйдёт со склада, расход «Закуп цветов»${d.total ? ` на ${money(d.total)}` : ''} удалится из финансов. Цены позиций не изменятся.</p>
        <p class="muted small">Отменить можно, только пока цветы из накладной не проданы и не списаны.</p>
        <div class="fld"><label for="dc-r">Причина <span class="req">*</span></label><input id="dc-r" type="text" maxlength="200" placeholder="Например: провели дважды"></div><div class="errtxt" id="merr" role="alert"></div>`,
      actions: [{ label: 'Не отменять' }, { label: 'Отменить накладную', cls: 'danger', stay: true, onClick: async close => {
        const reason = $('#dc-r').value.trim(); if (!reason) { $('#merr').textContent = 'Напишите причину'; $('#dc-r').focus(); return false; }
        try { await api('POST', `/stock/docs/${d.id}/cancel`, { reason }); close(); toast('Накладная отменена', 'good'); await load(); await loadDocs(); }
        catch (x) { $('#merr').textContent = errMsg(x); return false; }
      } }] });
    setTimeout(() => $('#dc-r')?.focus(), 50);
  });
  if ($('#docsBox')) $('#docsBox').ontoggle = e => { if (e.target.open) loadDocs().catch(x => toast(errMsg(x), 'bad')); };
  const op = (kind, item) => modal({
    title: `${kind === 'off' ? 'Списание' : 'Приход'}: ${item.name}`,
    body: `<div class="fld"><label for="qty">Количество (${esc(item.unit)})</label><input id="qty" type="number" min="1" inputmode="numeric" placeholder="${kind === 'off' ? (neg ? 'можно уйти в минус' : `не больше ${item.qty}`) : '10'}"></div>
      ${kind === 'off' ? '' : `<div class="fld"><label for="cost">Сумма закупа, ₸ (необязательно)</label><input id="cost" type="number" min="0" step="500" inputmode="numeric" placeholder="0"><div class="hint">Если указать, закуп сразу попадёт в расходы студии</div></div>`}<div class="fld"><label for="why">${kind === 'off' ? 'Причина' : 'Комментарий'}</label>${kind === 'off' ? `<select id="why">${WRITEOFF.map(w => `<option>${w}</option>`).join('')}</select>` : '<input id="why" type="text" placeholder="Поставка">'}</div><div class="errtxt" id="merr" role="alert"></div>`,
    actions: [{ label: 'Отмена' }, { label: kind === 'off' ? 'Списать' : 'Принять', cls: 'pri', stay: true, onClick: async close => {
      const qty = parseInt($('#qty').value, 10);
      if (!(qty > 0)) { $('#merr').textContent = 'Введите количество больше нуля'; return false; }
      try { await api('POST', `/stock/${item.id}/${kind === 'off' ? 'writeoff' : 'receive'}`, { qty, reason: $('#why').value.trim() || (kind === 'off' ? 'Другое' : 'Поставка'), ...(kind === 'off' ? {} : { cost: $('#cost').value.trim() || null }) }); close(); toast(kind === 'off' ? 'Списано' : 'Принято', 'good'); await load(); if ($('#movesBox').open) loadMoves(); }
      catch (e) { $('#merr').textContent = errMsg(e); return false; } } }] });
  const priceModal = item => modal({ title: `Цена: ${item.name}`, body: `<div class="fld"><label for="pr">Цена продажи за ${esc(item.unit)}, ₸</label><input id="pr" type="number" min="0" step="100" inputmode="numeric" value="${item.price || ''}" placeholder="0"><div class="hint">Из этой цены считается сумма букета, когда цветок выбран в заказе. Цены в уже сохранённых заказах не меняются.</div></div><div class="fld"><span class="lbl">Тип</span>${kindSelect('pk', item.kind)}<div class="hint">Материалы списываются со склада, но в цену букета не входят.</div></div><div class="fld"><label for="pa">Другие названия <span class="muted">— необязательно</span></label><input id="pa" type="text" maxlength="200" value="${esc(item.aliases || '')}" placeholder="диантус, carnation"><div class="hint">Через запятую. По ним цветок тоже найдётся в заказе</div></div><div class="errtxt" id="merr" role="alert"></div>`,
    actions: [{ label: 'Отмена' }, { label: 'Сохранить', cls: 'pri', stay: true, onClick: async close => { try { await api('PATCH', `/stock/${item.id}`, { price: $('#pr').value.trim() || 0, kind: $('[name=pk]:checked').value, aliases: $('#pa').value }); close(); toast('Сохранено', 'good'); await load(); } catch (e) { $('#merr').textContent = e.fields?.price || errMsg(e); return false; } } }] });
  $('#list').onclick = e => { const o = e.target.closest('[data-off]'), r = e.target.closest('[data-recv]'), pr = e.target.closest('[data-price]'); if (o) op('off', items.find(i => i.id === o.dataset.off)); if (r) op('in', items.find(i => i.id === r.dataset.recv)); if (pr) priceModal(items.find(i => i.id === pr.dataset.price)); };
  $('#addItem')?.addEventListener('click', () => modal({ title: 'Новая позиция', body: `<div class="fld"><label for="nm">Название</label><input id="nm" type="text" maxlength="80" placeholder="Эустома белая"></div><div class="grid2"><div class="fld"><label for="nq">Сейчас на складе</label><input id="nq" type="number" min="0" value="0"></div><div class="fld"><label for="nmin">Минимум</label><input id="nmin" type="number" min="0" value="5"></div><div class="fld"><label for="nu">Единица</label><input id="nu" type="text" value="шт" maxlength="10"></div><div class="fld"><label for="np">Цена продажи, ₸</label><input id="np" type="number" min="0" step="100" inputmode="numeric" placeholder="0"></div></div><div class="fld"><span class="lbl">Тип</span>${kindSelect('nk')}</div><div class="fld"><label for="na">Другие названия <span class="muted">— необязательно</span></label><input id="na" type="text" maxlength="200" value="" placeholder="диантус, carnation"><div class="hint">Через запятую. По ним цветок тоже найдётся в заказе</div></div>${multi() && !S.myBranch ? `<div class="fld"><label for="nbr">Точка</label><select id="nbr">${brOptions(S.branch || S.branches[0].id)}</select></div>` : ''}<div class="errtxt" id="merr" role="alert"></div>`,
    actions: [{ label: 'Отмена' }, { label: 'Добавить', cls: 'pri', stay: true, onClick: async close => { try { await api('POST', '/stock', { branch_id: $('#nbr')?.value || S.branch || undefined, name: $('#nm').value.trim(), qty: $('#nq').value || 0, min_qty: $('#nmin').value || 0, unit: $('#nu').value.trim() || 'шт', price: $('#np').value.trim() || 0, kind: $('[name=nk]:checked').value, aliases: $('#na').value }); close(); toast('Позиция добавлена', 'good'); await load(); } catch (e) { $('#merr').textContent = e.fields?.name || e.fields?.qty || e.fields?.price || errMsg(e); return false; } } }] }));
  const loadMoves = async () => { const r = await api('GET', '/stock/moves' + brQ('?')); $('#moves').innerHTML = r.moves.length ? `<div class="card" style="padding:4px 18px">${r.moves.map(m => `<div class="list-row"><div><b>${esc(m.item)}</b> <span class="${m.delta < 0 ? 'badge b-alert' : 'badge b-ready'}">${m.delta > 0 ? '+' : ''}${m.delta} ${esc(m.unit)}</span><div class="muted small">${esc(m.reason)} · ${esc(m.actor_name)}</div></div><span class="muted small">${fmtWhen(m.at)}</span></div>`).join('')}</div>` : '<p class="muted">Движений пока нет</p>'; };
  $('#movesBox').ontoggle = e => { if (e.target.open) loadMoves().catch(x => toast(errMsg(x), 'bad')); };
  S.pollFn = load; startPoll(load, 15000); await load();
};

/* Приход по накладной (PRD-1): в строке — пришло, закупка за единицу, сумма строки и продажная цена (текущая видна серым:
   не трогали — остаётся). Итог складывается сам и сверяется с суммой по документу. Всё или ничего; повтор не проведёт дважды. */
const ACCOUNTS = ['Наличные', 'Kaspi', 'Расчётный счёт'];
const numIn = (attrs, v, ph, label) => `<input type="number" min="0" inputmode="numeric" ${attrs} value="${v ?? ''}" placeholder="${ph}" aria-label="${esc(label)}">`;
pages.receive = async (_, my) => {
  const r = await api('GET', '/stock' + brQ('?')); if (stale(my)) return;
  let items = r.items, q = '', extra = [];
  const idem = newId(), qty = {}, cost = {}, sale = {};
  const dirty = () => Object.values(qty).some(v => v > 0) || extra.some(x => x.name || x.qty);
  view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#stock">← Склад</a></p>${pageHead('Приход по накладной', 'Пришло, закупка и продажа — в одной строке. Итог посчитается сам')}
    <div class="card rcv-head"><div class="rcv-hgrid"><div class="fld"><label for="rc-num">№ накладной</label><input id="rc-num" type="text" maxlength="40" placeholder="17"></div>
      <div class="fld" data-fld="doc_date"><label for="rc-date">Дата накладной</label><input id="rc-date" type="date" value="${S.today}" max="${S.today}" min="${addDays(S.today, -60)}"><div class="hint">Этой датой запишется расход</div></div>
      <div class="fld"><label for="rc-why">Поставщик</label><input id="rc-why" type="text" maxlength="80" placeholder="Голландия"></div>
      <div class="fld"><label for="rc-acc">Оплата</label><select id="rc-acc">${ACCOUNTS.map(a => `<option>${a}</option>`).join('')}</select></div>
      <div class="fld"><label for="rc-cost">Сумма по документу, ₸</label><input id="rc-cost" type="number" min="0" step="1" inputmode="numeric" placeholder="необязательно"><div class="hint">Сверим с итогом по строкам</div></div></div>
      <input class="search" type="search" id="rc-q" placeholder="Найти позицию: роза, эвкалипт…" aria-label="Найти позицию"></div>
    <div id="rc-list"></div>
    <div class="card"><h2>Новые позиции</h2><p class="muted small">Если в накладной есть то, чего ещё нет на складе.</p><div id="rc-new"></div><button type="button" class="btn sm" id="rc-add">+ Новая позиция</button></div>
    ${multi() ? `<p class="br-line">${icon('pin')}Приход на склад точки: <b>${S.branch ? esc(brName(S.branch)) : 'выберите точку в меню'}</b></p>` : ''}<div class="sticky-cta rcv-cta"><span id="rc-sum" class="muted" aria-live="polite"></span><button class="btn pri big" id="rc-save">Провести приход</button></div><div class="errtxt" id="rc-err" role="alert"></div>`;
  const lineSum = id => (qty[id] > 0 && cost[id] != null ? qty[id] * cost[id] : 0);
  const totals = () => {
    const n = Object.values(qty).filter(v => v > 0).length + extra.filter(x => x.name && x.qty > 0).length;
    const t = Object.keys(qty).reduce((a, id) => a + lineSum(id), 0) + extra.reduce((a, x) => a + (x.qty > 0 && x.cost ? x.qty * x.cost : 0), 0);
    const doc = parseInt($('#rc-cost').value, 10) || 0;
    return { n, t, doc, diff: t && doc ? t - doc : 0 };
  };
  const paintSum = () => {
    const { n, t, doc, diff } = totals();
    $('#rc-sum').innerHTML = !n ? 'Впишите количество хотя бы у одной позиции'
      : `Позиций в приходе: ${n}${t ? ` · итог <b>${money(t)}</b>` : doc ? ` · сумма ${money(doc)}` : ''}${diff ? ` <span class="rc-diff">расходится с документом на ${money(Math.abs(diff))}</span>` : t && doc ? ' <span class="rc-ok">совпадает с документом</span>' : ''}`;
    $('#rc-save').disabled = !n || (multi() && !S.branch);
  };
  const rowHtml = i => `<div class="rcv-row ${qty[i.id] > 0 ? 'on' : ''}" data-id="${i.id}"><span class="rcv-name">${esc(i.name)}<span class="muted small">сейчас ${i.qty} ${esc(i.unit)}</span></span>
    <span class="rcv-c" data-l="Пришло, ${esc(i.unit)}">${numIn(`max="100000" data-q="${i.id}"`, qty[i.id] || '', '0', `Пришло: ${i.name}`)}</span>
    <span class="rcv-c" data-l="Закупка за ${esc(i.unit)}, ₸">${numIn(`max="10000000" data-c="${i.id}"`, cost[i.id], i.last_cost || '—', `Закупочная цена: ${i.name}`)}</span>
    <span class="rcv-c rcv-s" data-l="Сумма" data-s="${i.id}">${lineSum(i.id) ? money(lineSum(i.id)) : '—'}</span>
    <span class="rcv-c" data-l="Продажа за ${esc(i.unit)}, ₸">${numIn(`max="10000000" data-p="${i.id}" class="${sale[i.id] != null ? 'chg' : ''}"`, sale[i.id], i.price || '—', `Продажная цена: ${i.name}, сейчас ${i.price || 0}`)}</span></div>`;
  const drawList = () => {
    const f = q ? findStock(items, q) : items;
    $('#rc-list').innerHTML = KINDS.map(([k, title]) => { const g = f.filter(i => (i.kind || 'flower') === k); return g.length ? `<div class="card rcv"><h2>${title}</h2>
      <div class="rcv-row rcv-th" aria-hidden="true"><span>Позиция</span><span>Пришло</span><span>Закупка за ед.</span><span>Сумма</span><span>Продажа за ед.</span></div>${g.map(rowHtml).join('')}</div>` : ''; }).join('')
      || '<div class="card empty"><b>Ничего не найдено</b>Добавьте позицию ниже, в «Новые позиции».</div>';
  };
  const drawNew = () => {
    $('#rc-new').innerHTML = extra.map((x, i) => `<div class="rcv-newrow" data-n="${i}"><input type="text" maxlength="80" data-nf="name" value="${esc(x.name)}" placeholder="Название" aria-label="Название новой позиции">
      <input type="number" min="1" inputmode="numeric" data-nf="qty" value="${x.qty || ''}" placeholder="Кол-во" aria-label="Количество"><input type="text" maxlength="10" data-nf="unit" value="${esc(x.unit)}" aria-label="Единица">
      <input type="number" min="0" inputmode="numeric" data-nf="cost" value="${x.cost || ''}" placeholder="Закупка, ₸" aria-label="Закупочная цена за единицу">
      <input type="number" min="0" step="100" inputmode="numeric" data-nf="price" value="${x.price || ''}" placeholder="Продажа, ₸" aria-label="Цена продажи за единицу">
      <select data-nf="kind" aria-label="Тип"><option value="flower" ${x.kind === 'flower' ? 'selected' : ''}>Цветы</option><option value="material" ${x.kind === 'material' ? 'selected' : ''}>Материалы</option></select>
      <button type="button" class="btn sm ghost" data-ndel="${i}" aria-label="Убрать строку">×</button><div class="errtxt" data-nerr="${i}"></div></div>`).join('');
  };
  const num = v => (String(v).trim() === '' ? undefined : Math.max(0, parseInt(v, 10) || 0));
  $('#rc-q').oninput = e => { q = e.target.value.trim(); drawList(); };
  $('#rc-cost').oninput = paintSum;
  $('#rc-list').addEventListener('input', e => {
    const t = e.target, id = t.dataset.q || t.dataset.c || t.dataset.p; if (!id) return;
    if (t.dataset.q) { qty[id] = num(t.value) || 0; t.closest('.rcv-row').classList.toggle('on', qty[id] > 0); }
    if (t.dataset.c) { const v = num(t.value); if (v === undefined) delete cost[id]; else cost[id] = v; }
    if (t.dataset.p) { const v = num(t.value); if (v === undefined) delete sale[id]; else sale[id] = v; t.classList.toggle('chg', v !== undefined); }
    const cell = $(`[data-s="${id}"]`); if (cell) cell.textContent = lineSum(id) ? money(lineSum(id)) : '—';
    paintSum();
  });
  // Enter — к следующей строке в той же колонке, как в таблице
  $('#rc-list').addEventListener('keydown', e => {
    const t = e.target, col = t.dataset.q ? 'q' : t.dataset.c ? 'c' : t.dataset.p ? 'p' : ''; if (e.key !== 'Enter' || !col) return;
    e.preventDefault(); const all = $$(`[data-${col}]`), i = all.indexOf(t); (all[i + 1] || $('#rc-save')).focus(); all[i + 1]?.select?.();
  });
  $('#rc-new').addEventListener('input', e => { const row = e.target.closest('[data-n]'); if (!row) return; const x = extra[+row.dataset.n], f = e.target.dataset.nf; x[f] = ['qty', 'price', 'cost'].includes(f) ? (parseInt(e.target.value, 10) || 0) : e.target.value; paintSum(); });
  $('#rc-new').addEventListener('change', e => { if (e.target.dataset.nf === 'kind') extra[+e.target.closest('[data-n]').dataset.n].kind = e.target.value; });
  $('#rc-new').addEventListener('click', e => { const d = e.target.closest('[data-ndel]'); if (d) { extra.splice(+d.dataset.ndel, 1); drawNew(); paintSum(); } });
  $('#rc-add').onclick = () => { extra.push({ name: q || '', qty: 0, unit: 'шт', price: 0, cost: 0, kind: 'flower' }); drawNew(); $$('[data-nf=name]', $('#rc-new')).at(-1).focus(); };
  const confirmDiff = ({ t, doc, diff }) => new Promise(res => modal({ title: 'Сумма не совпадает с документом',
    body: `<p>Итог по строкам <b>${money(t)}</b>, по документу <b>${money(doc)}</b> — разница <b>${money(Math.abs(diff))}</b>.</p><p class="muted">Проверьте количество и цены. Если ошибка в бумажной накладной, проведите как есть: в журнале будут видны обе суммы.</p>`,
    actions: [{ label: 'Проверить строки', onClick: () => res(false) }, { label: 'Провести всё равно', cls: 'pri', onClick: () => res(true) }], onClose: () => res(false) }));
  $('#rc-save').onclick = async () => {
    const b = $('#rc-save'), sums = totals();
    const ids = Object.keys(qty).filter(id => qty[id] > 0), rows = ids.map(item_id => ({ item_id, qty: qty[item_id], cost: cost[item_id] ?? null, price: sale[item_id] ?? null }));
    const fresh = extra.filter(x => x.name.trim() || x.qty);
    $('#rc-err').textContent = ''; $$('[data-nerr]').forEach(x => { x.textContent = ''; }); $$('.rcv-row.err').forEach(x => x.classList.remove('err'));
    if (sums.diff && !(await confirmDiff(sums))) return;
    busy(b, true, 'Проводим…');
    try {
      const res = await api('POST', '/stock/receive-batch', { branch_id: S.branch || undefined, idem, rows, new: fresh.map(x => ({ ...x, name: x.name.trim(), cost: x.cost || null })),
        number: $('#rc-num').value.trim(), doc_date: $('#rc-date').value || null, supplier: $('#rc-why').value.trim(), account: $('#rc-acc').value, doc_total: $('#rc-cost').value.trim() || null, doc_ok: !!sums.diff }, { timeout: 20000 });
      toast(res.duplicate ? 'Эта накладная уже проведена' : `Приход проведён: ${res.received} ${plural(res.received, 'позиция', 'позиции', 'позиций')}${res.total ? ` на ${money(res.total)}` : ''}`, 'good');
      for (const k in qty) delete qty[k]; extra = []; go('stock');
    } catch (e) {
      busy(b, false);
      $('#rc-err').textContent = errMsg(e);
      Object.entries(e.fields || {}).forEach(([k, v]) => { const [kind, i] = k.split('.'); if (kind === 'new') { const el = $(`[data-nerr="${extra.indexOf(fresh[+i])}"]`); if (el) el.textContent = v; } else if (kind === 'rows') { $(`.rcv-row[data-id="${rows[+i]?.item_id}"]`)?.classList.add('err'); } });
      toast(errMsg(e), 'bad');
    }
  };
  const guard = e => { if (dirty()) { e.preventDefault(); e.returnValue = ''; } };
  addEventListener('beforeunload', guard); addEventListener('hashchange', () => removeEventListener('beforeunload', guard), { once: true });
  drawList(); drawNew(); paintSum(); $('[data-q]')?.focus();
};

/* Акт списания (PRD-2): несколько позиций одним документом, одна причина. Всё или ничего: строка больше остатка — подсветка,
   ничего не списано. Доступен всем ролям, как и разовое списание. */
/* Отчёт «Потери» (PRD-2): списания актами за месяц — по причинам и позициям, по закупочной цене. Списания в заказах и отмены накладных — не потери. */
S.lossMonth = null;
pages.losses = async (_, my) => {
  const m = S.lossMonth || (S.today || '').slice(0, 7);
  const r = await api('GET', `/stock/losses?month=${m}` + brQ('&')); if (stale(my)) return;
  const label = new Date(m + '-01T00:00:00Z').toLocaleDateString(I18N.locale, { month: 'long', year: 'numeric', timeZone: 'UTC' });
  view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#stock">← Склад</a></p>${pageHead('Потери', 'Что списали актами: увяло, сломалось, брак. Сумма — по закупочной цене')}
    ${monthNav(label[0].toUpperCase() + label.slice(1), d => { const [y, mm] = m.split('-').map(Number); const x = new Date(Date.UTC(y, mm - 1 + d, 1)); S.lossMonth = x.toISOString().slice(0, 7); pages.losses(_, my); })}
    ${r.groups.length ? `<div class="kpis">${kpi('Потери за месяц', money(r.total), r.estimated ? 'часть — по текущей закупочной цене' : '')}${r.groups.slice(0, 3).map(g => kpi(esc(g.reason), money(g.amount), `${g.lines} ${plural(g.lines, 'позиция', 'позиции', 'позиций')}`)).join('')}</div>
      ${r.groups.map(g => `<div class="card loss-g"><div class="row between"><h2 style="margin:0">${esc(g.reason)}</h2><b>${money(g.amount)}</b></div>
        <ul class="lines-list">${g.items.map(i => `<li><span>${esc(i.name)} — ${i.qty} ${esc(i.unit)}</span><span class="muted">${i.amount ? money(i.amount) : 'без закупочной цены'}${i.estimated ? ' *' : ''}</span></li>`).join('')}</ul></div>`).join('')}
      ${r.estimated ? '<p class="muted small">* Списание без закупочной цены в момент списания — посчитано по последней закупочной цене позиции.</p>' : ''}
      ${r.groups.some(g => g.items.some(i => !i.amount)) ? '<p class="muted small">У части позиций нет закупочной цены — их потери в деньгах не посчитаны. Укажите закупку в накладной.</p>' : ''}`
    : '<div class="card empty"><b>Потерь за месяц нет</b>Когда что-то спишут актом списания, здесь появятся суммы по причинам.</div>'}`;
};
pages.writeoff = async (_, my) => {
  const r = await api('GET', '/stock' + brQ('?')); if (stale(my)) return;
  const items = r.items, neg = !!r.allow_negative, idem = newId(), qty = {}; let q = '';
  view().innerHTML = `<p class="small" style="margin-bottom:8px"><a href="#stock">← Склад</a></p>${pageHead('Акт списания', 'Впишите, сколько списать, — проведём одним документом')}
    <div class="card rcv-head"><div class="grid2"><div class="fld"><span class="lbl" id="wo-why-l">Причина</span><div class="chips" role="radiogroup" aria-labelledby="wo-why-l">${WRITEOFF.map((w, i) => `<label class="chip"><input type="radio" name="wo-why" value="${w}" ${i ? '' : 'checked'}> ${w}</label>`).join('')}</div></div>
      <div class="fld"><label for="wo-note">Комментарий <span class="muted">— необязательно</span></label><input id="wo-note" type="text" maxlength="200" placeholder="Например: жара, не довезли воду"></div></div>
      <input class="search" type="search" id="wo-q" placeholder="Найти позицию: роза, эвкалипт…" aria-label="Найти позицию"></div>
    <div id="wo-list"></div>
    <div class="sticky-cta rcv-cta"><span id="wo-sum" class="muted" aria-live="polite"></span><button class="btn pri big" id="wo-save">Провести акт</button></div><div class="errtxt" id="wo-err" role="alert"></div>`;
  const over = id => !neg && qty[id] > (items.find(i => i.id === id)?.qty ?? 0);
  const paint = () => {
    const ids = Object.keys(qty).filter(id => qty[id] > 0), bad = ids.filter(over).length;
    $('#wo-sum').innerHTML = ids.length ? `Позиций в акте: ${ids.length}${bad ? ` · <span class="rc-diff">больше остатка: ${bad}</span>` : ''}` : 'Впишите количество хотя бы у одной позиции';
    $('#wo-save').disabled = !ids.length || bad > 0;
  };
  const draw = () => {
    const f = (q ? findStock(items, q) : items).filter(i => i.qty > 0 || neg || qty[i.id]);
    $('#wo-list').innerHTML = KINDS.map(([k, title]) => { const g = f.filter(i => (i.kind || 'flower') === k); return g.length ? `<div class="card rcv"><h2>${title}</h2><div class="rcv-grid">${g.map(i => `<label class="wo-row ${qty[i.id] > 0 ? 'on' : ''} ${over(i.id) ? 'err' : ''}" data-id="${i.id}"><span class="rcv-name">${esc(i.name)}<span class="muted small" data-w="${i.id}">${over(i.id) ? `на складе только ${i.qty} ${esc(i.unit)}` : `на складе ${i.qty} ${esc(i.unit)}`}</span></span><span class="rcv-in">${numIn(`max="100000" data-q="${i.id}"`, qty[i.id] || '', '0', `Списать: ${i.name}`)}<span class="muted small">${esc(i.unit)}</span></span></label>`).join('')}</div></div>` : ''; }).join('')
      || '<div class="card empty"><b>Нечего списывать</b>На складе нет позиций с остатком.</div>';
  };
  $('#wo-q').oninput = e => { q = e.target.value.trim(); draw(); };
  $('#wo-list').addEventListener('input', e => {
    const id = e.target.dataset.q; if (!id) return; qty[id] = Math.max(0, parseInt(e.target.value, 10) || 0);
    const it = items.find(i => i.id === id), row = e.target.closest('.wo-row');
    row.classList.toggle('on', qty[id] > 0); row.classList.toggle('err', over(id));
    $(`[data-w="${id}"]`).textContent = over(id) ? `на складе только ${it.qty} ${it.unit}` : `на складе ${it.qty} ${it.unit}`;
    paint();
  });
  $('#wo-list').addEventListener('keydown', e => { if (e.key !== 'Enter' || !e.target.dataset.q) return; e.preventDefault(); const all = $$('[data-q]'), i = all.indexOf(e.target); (all[i + 1] || $('#wo-save')).focus(); all[i + 1]?.select?.(); });
  $('#wo-save').onclick = async () => {
    const b = $('#wo-save'), rows = Object.keys(qty).filter(id => qty[id] > 0).map(item_id => ({ item_id, qty: qty[item_id] }));
    $('#wo-err').textContent = ''; busy(b, true, 'Проводим…');
    try {
      const res = await api('POST', '/stock/writeoff-batch', { idem, rows, reason: $('[name=wo-why]:checked').value, note: $('#wo-note').value.trim() });
      toast(res.duplicate ? 'Этот акт уже проведён' : `Списано: ${res.written_off} ${plural(res.written_off, 'позиция', 'позиции', 'позиций')}`, 'good');
      for (const k in qty) delete qty[k]; go('stock');
    } catch (e) {
      busy(b, false); $('#wo-err').textContent = errMsg(e); toast(errMsg(e), 'bad');
      Object.keys(e.fields || {}).forEach(k => { const id = rows[+k.split('.')[1]]?.item_id; $(`.wo-row[data-id="${id}"]`)?.classList.add('err'); });
    }
  };
  draw(); paint(); $('[data-q]')?.focus();
};


/* ---------- уведомления ---------- */
const NCATS = [['all', 'Все'], ['orders', 'Заказы'], ['florist', 'Флористы'], ['stock', 'Склад'], ['new', 'Что нового']];
const NICON = { orders: 'orders', florist: 'flower', stock: 'box' };
function notifHtml(n) {
  const no = n.number ? `<a href="#order/${n.order_id}"><b>№${n.number}</b></a>` : '', who = n.client ? ` · ${esc(n.client)}` : '';
  let head, body = '';
  if (n.src === 'stock') {
    head = `${n.kind === 'receive' ? 'Приход на склад' : 'Списание со склада'}${n.text ? ': ' + esc(n.text) : ''}`;
    body = `<div class="n-items">${(n.items || []).map(x => `${esc(x.item)} <b>${x.delta > 0 ? '+' : '−'}${Math.abs(x.delta)} ${esc(x.unit)}</b>`).join(', ')}</div>`;
  } else {
    const T = { created: `Новый заказ ${no}${who}`, edit: `Изменён заказ ${no}${who}`, send: `${no} отправлен флористу`, ack: `Флорист прочитал заказ ${no}`,
      complete: `Букет ${no} собран`, question: `Вопрос флориста по заказу ${no}`, answer: `Ответ флористу по заказу ${no}`, payment: `Оплата по заказу ${no}${who}`,
      status: `Заказ ${no}: ${esc(n.text)}`, stock: `Заказ ${no}: ${esc(n.text)}` };
    head = T[n.kind] || `${no} · ${esc(n.text)}`;
    if (['edit', 'payment'].includes(n.kind) && n.changes?.length) body = diffHtml(n.changes);
    else if (['question', 'answer'].includes(n.kind)) body = `<div class="n-q">«${esc(n.text)}»</div>`;
    else if (n.kind === 'created' && n.text) body = `<div class="muted small">${esc(n.text)}</div>`;
  }
  return `<li class="n-it c-${n.cat}${n.unread ? ' unread' : ''}${n.kind === 'question' ? ' n-ask' : ''}"><span class="n-ic" aria-hidden="true">${icon(NICON[n.cat] || 'bell')}</span>
    <div class="n-tx"><div class="n-h">${head}${n.unread ? '<span class="n-new">новое</span>' : ''}</div>${body}<div class="when">${esc(n.actor || 'Система')} · ${fmtWhen(n.at)}</div></div></li>`;
}
function releasesHtml(r) {
  return r.releases.map((x, i) => `<article class="card rel${x.v === r.latest && r.seen !== r.latest ? ' rel-new' : ''}"><div class="rel-h"><h2>${esc(x.title)}</h2><span class="muted small">${new Date(x.date + 'T00:00:00Z').toLocaleDateString(I18N.locale, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })}${i === 0 ? ' · последнее обновление' : ''}</span></div>
    <ul>${x.items.map(t => `<li>${esc(t)}</li>`).join('')}</ul></article>`).join('');
}
pages.notify = async (_, my) => {
  const cat = NCATS.some(c => c[0] === S.notifCat) ? S.notifCat : 'all';
  const head = n => pageHead('Уведомления', 'Что сделали флористы и коллеги. Ваши действия сюда не попадают.', '<a class="btn ghost sm" href="#log">Вся история заказов</a>') +
    `<div class="chips" id="ncat" role="group" aria-label="Показать">${NCATS.map(([k, l]) => `<button class="chip${k === cat ? ' on' : ''}" data-cat="${k}" aria-pressed="${k === cat}">${l}${k === 'new' && n?.whatsnew ? ' <span class="count dot">•</span>' : ''}</button>`).join('')}</div>`;
  const bind = () => { $$('#ncat [data-cat]').forEach(b => b.onclick = () => { S.notifCat = b.dataset.cat; route(); }); };
  if (cat === 'new') {
    const r = await api('GET', '/whatsnew'); if (stale(my)) return;
    view().innerHTML = head({ whatsnew: false }) + `<div class="rels">${releasesHtml(r)}</div>`;
    bind();
    if (r.seen !== r.latest) api('POST', '/whatsnew/seen', {}).then(() => refreshNotif()).catch(() => {});
    return;
  }
  const load = async first => {
    const r = await api('GET', '/notifications?cat=' + cat); if (stale(my)) return;
    const shown = first ? r.items : r.items.map(x => ({ ...x, unread: x.unread || S.notifShown?.has(x.id) }));
    if (first) S.notifShown = new Set(r.items.filter(x => x.unread).map(x => x.id));  // подсветка «новое» остаётся, пока страница открыта
    const days = [];
    shown.forEach(n => { const d = new Date(n.at).toLocaleDateString('sv-SE', { timeZone: TZ }); (days.at(-1)?.d === d ? days.at(-1).items : (days.push({ d, items: [] }), days.at(-1).items)).push(n); });
    const banner = r.whatsnew && cat === 'all' ? `<div class="alert info n-rel"><span>Программа обновилась — посмотрите, что нового.</span><button class="btn sm" id="n-rel">Что нового</button></div>` : '';
    view().innerHTML = head(r) + banner + (shown.length ? days.map(g => `<section class="n-day"><h2 class="n-dh">${fmtDay(g.d)}</h2><ul class="n-list card">${g.items.map(notifHtml).join('')}</ul></section>`).join('') + '<a class="n-more" href="#log">Вся история заказов, включая ваши действия →</a>'
      : `<div class="card empty"><b>Новых событий нет</b><p class="muted">Здесь появится, когда флорист соберёт букет или задаст вопрос, коллега изменит заказ или проведёт приход на склад. Показываем последние две недели.</p></div>`);
    bind();
    if ($('#n-rel')) $('#n-rel').onclick = () => { S.notifCat = 'new'; route(); };
    if (r.items.length && r.unread) api('POST', '/notifications/seen', { at: r.items[0].at }).then(paintNotif.bind(null, { ...r, unread: 0 })).catch(() => {});
    else paintNotif(r);
  };
  await load(true);
  S.pollFn = () => load(false); startPoll(S.pollFn, 15000);
};

/* ---------- фото готового букета: флорист снимает, менеджер отправляет клиенту ---------- */
const PH = { urls: new Map(), lists: new Map() };  // кэш: фото → адрес в памяти браузера; заказ → список фото
async function photoBlob(pid) {
  const r = await fetch('/api/photos/' + pid, { headers: { Authorization: 'Bearer ' + S.token } });
  if (!r.ok) throw new ApiErr(r.status, { message: 'Фото не загрузилось' });
  return r.blob();
}
async function photoUrl(pid) {
  if (!PH.urls.has(pid)) PH.urls.set(pid, URL.createObjectURL(await photoBlob(pid)));
  return PH.urls.get(pid);
}
/* уменьшаем снимок в браузере: до 1600 px, JPEG — быстрее отправка по мобильному интернету, нет EXIF и геометки */
async function shrinkPhoto(file, max = 1600, q = 0.82) {
  let img;
  try { img = await createImageBitmap(file, { imageOrientation: 'from-image' }); }
  catch { img = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = URL.createObjectURL(file); }); }
  const k = Math.min(1, max / Math.max(img.width, img.height));
  const cv = document.createElement('canvas'); cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k);
  cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
  return new Promise((ok, bad) => cv.toBlob(b => (b ? ok(b) : bad(new Error('jpeg'))), 'image/jpeg', q));
}
async function uploadPhoto(oid, file) {
  const blob = await shrinkPhoto(file);
  const r = await fetch(`/api/orders/${oid}/photos`, { method: 'POST', body: blob, headers: { Authorization: 'Bearer ' + S.token, 'Content-Type': 'image/jpeg' } });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiErr(r.status, data?.error || { message: r.status === 413 ? 'Фото слишком большое' : `Не удалось сохранить фото (${r.status})` });
  return data.photos;
}
async function mountPhotos(o, florist) {
  const slot = $('#photos-slot'); if (!slot) return;
  const canDel = p => isMgr() || p.author_id === S.user.id;
  const paint = list => {
    if (!slot.isConnected) return;
    const full = list.length >= 6;
    slot.innerHTML = `<div class="card ph-card"><div class="row between wrap"><h2 style="margin:0">Фото букета</h2>${list.length ? `<span class="muted small">${list.length} из 6</span>` : ''}</div>
      <p class="muted small" style="margin:6px 0 12px">${florist ? 'Сфотографируйте готовый букет — менеджер отправит фото клиенту.' : list.length ? 'Нажмите на фото, чтобы отправить клиенту или скачать.' : 'Флорист ещё не добавил фото. Можно добавить самому.'}</p>
      <div class="ph-grid">${list.map(p => `<button type="button" class="ph-th" data-ph="${p.id}" aria-label="Фото от ${esc(p.author_name)}, ${fmtWhen(p.at)}"><img alt="" data-src="${p.id}"></button>`).join('')}
      ${o.status !== 'cancelled' && !full ? `<label class="ph-add" tabindex="0" role="button">${icon('plus')}<span>${list.length ? 'Ещё фото' : 'Сфотографировать'}</span><input type="file" accept="image/*" capture="environment" multiple hidden></label>` : ''}</div></div>`;
    slot.querySelectorAll('img[data-src]').forEach(im => photoUrl(im.dataset.src).then(u => { im.src = u; }).catch(() => { im.alt = 'нет файла'; }));
    const add = slot.querySelector('.ph-add'), inp = add?.querySelector('input');
    add?.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inp.click(); } });
    inp?.addEventListener('change', async () => {
      const files = [...inp.files].slice(0, 6 - list.length); if (!files.length) return;
      add.classList.add('busy'); add.querySelector('span').textContent = 'Сохраняем…';
      let cur = list;
      try { for (const f of files) cur = await uploadPhoto(o.id, f); PH.lists.set(o.id, cur); toast(files.length > 1 ? 'Фото сохранены' : 'Фото сохранено', 'good'); }
      catch (e) { toast(errMsg(e), 'bad'); }
      paint(cur);
    });
    slot.querySelectorAll('[data-ph]').forEach(b => b.onclick = () => openPhoto(o, list.find(p => p.id === b.dataset.ph), canDel, paint));
  };
  if (PH.lists.has(o.id)) paint(PH.lists.get(o.id));
  try { const r = await api('GET', `/orders/${o.id}/photos`); PH.lists.set(o.id, r.photos); paint(r.photos); } catch { /* фото — не главное на странице */ }
}
function openPhoto(o, p, canDel, repaint) {
  const name = `zakaz-${o.number}-${p.id.slice(0, 6)}.jpg`;
  let ready = null;
  const share = async () => {
    const file = new File([ready || await photoBlob(p.id)], name, { type: 'image/jpeg' });
    if (navigator.canShare?.({ files: [file] })) { try { await navigator.share({ files: [file], title: `Букет, заказ №${o.number}` }); } catch { /* отменили */ } return; }
    const a = document.createElement('a'); a.href = await photoUrl(p.id); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    toast('Фото скачано — прикрепите его в чате с клиентом');
  };
  const acts = [{ label: navigator.canShare ? 'Отправить клиенту' : 'Скачать', cls: 'pri', stay: true, onClick: () => { share().catch(e => toast(errMsg(e), 'bad')); return false; } }];
  if (canDel(p) && o.status !== 'cancelled') acts.push({ label: 'Удалить', cls: 'danger', stay: true, onClick: async close => {
    try { const r = await api('DELETE', '/photos/' + p.id); PH.lists.set(o.id, r.photos); close(); repaint(r.photos); toast('Фото удалено'); } catch (e) { toast(errMsg(e), 'bad'); }
    return false;
  } });
  acts.push({ label: 'Закрыть' });
  modal({ title: `Фото букета · заказ №${o.number}`, body: `<img class="ph-big" alt="Фото букета" id="ph-big"><p class="muted small" style="margin-top:8px">${esc(p.author_name)} · ${fmtWhen(p.at)}</p>`,
    onOpen: () => { photoUrl(p.id).then(u => { const im = $('#ph-big'); if (im) im.src = u; }).catch(() => {}); photoBlob(p.id).then(b => { ready = b; }).catch(() => {}); }, actions: acts });
}


/* ---------- точки студии (директор): список, добавление, сводка за месяц ---------- */
pages.branches = async (_, my) => {
  const ro = S.tenant.is_demo;
  const month = S.brMonth || S.today.slice(0, 7);
  const [list, sum] = await Promise.all([loadBranches(true), multi() ? api('GET', '/branches/summary?month=' + month) : null]); if (stale(my)) return;
  renderShell('branches');
  const mName = new Date(month + '-15T12:00:00Z').toLocaleDateString(I18N.locale, { month: 'long', year: 'numeric', timeZone: 'UTC' });
  const row = b => `<tr><td><b>${esc(b.name)}</b>${b.addr ? `<div class="muted small">${esc(b.addr)}</div>` : ''}</td><td>${b.orders}</td><td>${money(b.amount)}</td><td>${money(b.received)}</td><td>${b.orders ? money(b.avg) : '—'}</td>
    <td>${b.low_stock ? `<span class="badge b-warn">${b.low_stock}</span>` : '<span class="muted">нет</span>'}</td><td>${b.staff}</td>${ro ? '' : `<td><button class="btn sm" data-edit="${b.id}">Изменить</button></td>`}</tr>`;
  view().innerHTML = pageHead('Точки', 'Магазины студии: у каждой свои заказы, склад и касса') +
    (multi() ? `<div class="row wrap" style="gap:10px;margin-bottom:14px">${monthNav(mName, mv => { const d = new Date(month + '-15T12:00:00Z'); d.setUTCMonth(d.getUTCMonth() + mv); S.brMonth = d.toISOString().slice(0, 7); route(); })}</div>
    <section class="card"><h2>Сводка по точкам</h2><p class="muted small" style="margin-bottom:10px">Заказы с датой в этом месяце, кроме отменённых. «Получено» — оплаты, внесённые в этом месяце.</p>
      <div class="tbl-wrap"><table class="tbl br-tbl"><thead><tr><th>Точка</th><th>Заказов</th><th>Сумма заказов</th><th>Получено</th><th>Средний чек</th><th>Мало на складе</th><th>Сотрудников</th>${ro ? '' : '<th></th>'}</tr></thead>
      <tbody>${sum.branches.map(row).join('')}</tbody><tfoot><tr><th>Всего</th><th>${sum.total.orders}</th><th>${money(sum.total.amount)}</th><th>${money(sum.total.received)}</th><th>${sum.total.orders ? money(sum.total.avg) : '—'}</th><th></th><th></th>${ro ? '' : '<th></th>'}</tr></tfoot></table></div>
      <p class="muted small" style="margin-top:10px">Привязать сотрудника к точке — на странице <a href="#team">Команда</a>: он будет видеть только заказы и склад своей точки.</p></section>`
    : `<section class="card"><h2>Одна точка</h2><p class="muted">Сейчас у студии один магазин, и программа работает как обычно. Добавьте вторую точку — тогда у каждой будут свои заказы, склад и касса, а здесь появится сводка.</p></section>`) +
    `<section class="card"><h2>${multi() ? 'Добавить точку' : 'Добавить вторую точку'}</h2>${ro ? '<p class="muted small">В общей демо-студии это закрыто: изменения увидели бы все тестировщики. Зарегистрируйте свою студию на странице входа — это бесплатно.</p>' : `<form id="brf" class="grid2" novalidate>
      ${list.length ? '' : '<div class="fld" data-fld="main_name"><label for="br-main">Как назвать нынешний магазин</label><input id="br-main" name="main_name" type="text" maxlength="60" placeholder="Например, «Абая, 10»"><span class="muted small">Все прежние заказы и склад останутся в нём</span></div>'}
      <div class="fld" data-fld="name"><label for="br-name">Название новой точки</label><input id="br-name" name="name" type="text" maxlength="60" placeholder="Например, «ТРЦ Mega»"></div>
      <div class="fld" data-fld="addr"><label for="br-addr">Адрес <span class="muted">(необязательно)</span></label><input id="br-addr" name="addr" type="text" maxlength="200"></div>
      <div><button class="btn pri" type="submit">Добавить точку</button></div></form>`}</section>`;
  $('#brf')?.addEventListener('submit', async e => {
    e.preventDefault(); fieldErrors($('#brf'), {}); const b = $('button', e.target); busy(b, true);
    try { await api('POST', '/branches', Object.fromEntries(new FormData(e.target))); S.branches = null; toast('Точка добавлена', 'good'); route(); }
    catch (x) { busy(b, false); fieldErrors($('#brf'), x.fields); toast(errMsg(x), 'bad'); }
  });
  view().onclick = e => {
    const ed = e.target.closest('[data-edit]'); if (!ed) return;
    const br = list.find(x => x.id === ed.dataset.edit);
    modal({ title: 'Точка', body: `<div class="fld"><label for="eb-n">Название</label><input id="eb-n" type="text" maxlength="60" value="${esc(br.name)}"></div><div class="fld"><label for="eb-a">Адрес</label><input id="eb-a" type="text" maxlength="200" value="${esc(br.addr)}"></div><div class="errtxt" id="merr" role="alert"></div>`,
      actions: [{ label: 'Отмена' }, { label: 'Сохранить', cls: 'pri', stay: true, onClick: async close => { try { await api('PATCH', '/branches/' + br.id, { name: $('#eb-n').value, addr: $('#eb-a').value }); close(); S.branches = null; toast('Сохранено', 'good'); route(); } catch (x) { $('#merr').textContent = errMsg(x); return false; } } }] });
  };
};

/* ---------- касса: поступления за день, отметка о чеке, сверка с отчётом кассы студии ---------- */
const addDay = (iso, n) => { const d = new Date(iso + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
pages.cash = async (_, my) => {
  const day = S.cashDay && S.cashDay <= S.today ? S.cashDay : S.today;
  const r = await api('GET', '/cash?day=' + day + brQ()); if (stale(my)) return;
  const time = at => new Date(at).toLocaleTimeString(I18N.locale, { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
  const methods = [...new Set([...r.methods, ...Object.keys(r.totals)])];
  const cl = r.closing?.sums || {};
  const off = r.closing && Object.values(r.diff).some(Boolean);
  const rcpt = p => p.amount < 0 ? '<span class="muted small">исправление</span>' : p.legacy ? '<span class="muted small">до учёта кассы</span>'
    : p.receipt ? `<button class="chip on" data-rc="${p.id}" data-v="1" title="Снять отметку">✓ ${esc(p.receipt === 'выбит' ? 'Чек выбит' : p.receipt)}</button>`
    : `<button class="btn sm" data-rc="${p.id}" data-v="">Чек выбит</button>`;
  const diffCell = m => { if (!r.closing || !(m in r.diff)) return '<td class="muted">—</td>'; const d = r.diff[m]; return `<td class="${d ? 'neg' : 'pos'}"><b>${d ? signMoney(d) : 'сходится'}</b></td>`; };
  view().innerHTML = pageHead('Касса', 'Деньги по заказам за день. Чек выбивает ваша касса — здесь отмечаете, что он выбит, и сверяете день с отчётом кассы.') +
    `<div class="row wrap" style="gap:10px;margin-bottom:14px">${monthNav(fmtDay(day), mv => { S.cashDay = addDay(day, mv) > S.today ? S.today : addDay(day, mv); route(); })}${day !== S.today ? '<button class="btn ghost sm" id="c-today">Сегодня</button>' : ''}</div>` +
    `<div class="kpis small3">${kpi('Получено за день', money(r.total))}${kpi('Без отметки о чеке', r.no_receipt ? money(r.no_receipt_sum) : 'нет', r.no_receipt ? `${r.no_receipt} опл.` : '', r.no_receipt ? 'is-due' : '')}${kpi('Сверка с кассой', r.closing ? (off ? 'расхождение' : 'сходится') : 'не сделана', '', off ? 'is-due' : '')}</div>` +
    (multi() && !S.branch ? `<section class="card"><h2>Сверка с отчётом кассы</h2><div class="alert warn" style="margin:0"><b>У каждой точки своя касса</b>Выберите точку в меню, чтобы сверить её отчёт. Ниже — поступления всех точек.</div></section>` : `<section class="card"><h2>Сверка с отчётом кассы</h2><p class="muted small" style="margin-bottom:10px">Внесите суммы из Z-отчёта кассы или выписки Kaspi по способам оплаты. Пустое поле не сверяется.</p>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Способ</th><th>По заказам</th><th>В отчёте кассы, ₸</th><th>Разница</th></tr></thead><tbody>
      ${methods.map(m => `<tr><td>${esc(m)}</td><td>${money(r.totals[m] || 0)}</td><td><input class="c-sum" data-m="${esc(m)}" type="number" min="0" step="100" inputmode="numeric" value="${cl[m] ?? ''}" aria-label="${esc(m)}: сумма в отчёте кассы" ${r.methods.includes(m) ? '' : 'disabled'}></td>${diffCell(m)}</tr>`).join('')}
      </tbody></table></div>
      <div class="row wrap" style="gap:10px;margin-top:12px"><input id="c-note" type="text" maxlength="300" placeholder="Комментарий, например «Z-отчёт №12»" aria-label="Комментарий к сверке" value="${esc(r.closing?.note || '')}" style="flex:1;min-width:200px"><button class="btn primary" id="c-save">${r.closing ? 'Обновить сверку' : 'Сохранить сверку'}</button></div>
      ${r.closing ? `<p class="muted small" style="margin-top:8px">Сверку сохранил(а) ${esc(r.closing.actor_name)} · ${fmtWhen(r.closing.at)}</p>` : ''}</section>`) +
    `<section class="card"><h2>Поступления</h2>${r.items.length ? `<div class="tbl-wrap"><table class="tbl c-pays"><thead><tr><th>Время</th><th>Заказ</th><th>Сумма</th><th>Способ</th><th>Принял</th><th>Чек</th></tr></thead><tbody>
      ${r.items.map(p => `<tr><td>${time(p.at)}</td><td><a href="#order/${p.order_id}">№${p.number}</a> <span class="muted small">${esc(p.customer_name)}</span></td><td class="${p.amount < 0 ? 'neg' : ''}"><b>${signMoney(p.amount)}</b></td><td>${esc(p.method || 'не указан')}</td><td class="small">${esc(p.actor_name || (p.legacy ? '—' : 'Kaspi'))}</td><td>${rcpt(p)}</td></tr>`).join('')}
      </tbody></table></div>` : `<div class="empty"><b>За этот день оплат нет</b><p class="muted">Поступление появляется само, когда в заказе меняется «Внесено»: при создании, кнопкой «Принять оплату» или из Kaspi.</p></div>`}</section>`;
  if ($('#c-today')) $('#c-today').onclick = () => { S.cashDay = S.today; route(); };
  $$('[data-rc]').forEach(b => b.onclick = async () => {
    b.disabled = true;
    try { await api('PATCH', '/payments/' + b.dataset.rc, { receipt: b.dataset.v ? '' : 'выбит' }); route(); } catch (e) { b.disabled = false; toast(errMsg(e), 'bad'); }
  });
  if ($('#c-save')) $('#c-save').onclick = async () => {
    const sums = {}; let bad = false;
    $$('.c-sum').forEach(i => { if (i.disabled || i.value === '') return; const v = Number(i.value); if (!Number.isInteger(v) || v < 0) bad = true; else sums[i.dataset.m] = v; });
    if (bad) return toast('Суммы — целые числа в тенге, не меньше нуля', 'bad');
    const b = $('#c-save'); b.disabled = true;
    try { await api('PUT', '/cash/closing', { day, sums, note: $('#c-note').value.trim(), branch_id: S.branch || undefined }); toast('Сверка сохранена'); route(); } catch (e) { b.disabled = false; toast(errMsg(e), 'bad'); }
  };
};

/* ---------- журнал, команда, «ещё» ---------- */
S.logKind = '';
pages.log = async (_, my) => {
  const r = await api('GET', '/events' + (S.logKind ? '?kind=' + S.logKind : '')); if (stale(my)) return;
  view().innerHTML = pageHead('Журнал', 'Вся история заказов, включая ваши действия', '<a class="btn ghost sm" href="#notify">← Уведомления</a>')
    + `<div class="chips" id="logf" style="margin-bottom:12px">${[['', 'Все'], ['reopen', 'Возвраты из «Выполнен»']].map(([k, l]) => `<button class="chip ${S.logKind === k ? 'on' : ''}" data-k="${k}" aria-pressed="${S.logKind === k}">${l}</button>`).join('')}</div>` + (r.events.length ? `<div class="card"><ul class="tl">${r.events.map(e => `<li class="${e.kind}"><div><a href="#order/${e.order_id}"><b>№${e.number}</b></a> · ${esc(e.kind === 'edit' ? 'Изменён' : e.kind === 'question' ? `Вопрос флориста: ${e.text}` : e.kind === 'answer' ? `Ответ менеджера: ${e.text}` : e.text || e.kind)}</div>${['edit', 'payment'].includes(e.kind) ? diffHtml(e.changes) : ''}<div class="when">${esc(e.actor_name)} · ${fmtWhen(e.at)}</div></li>`).join('')}</ul></div>` : `<div class="card empty"><b>${S.logKind ? 'Возвратов не было' : 'Пока пусто'}</b>${S.logKind ? 'Здесь появятся заказы, которые директор вернул из «Выполнен», с причиной.' : ''}</div>`);
  $('#logf').onclick = e => { const b = e.target.closest('[data-k]'); if (!b) return; S.logKind = b.dataset.k; pages.log(_, my); };
};
/* Права ролей фиксированы и проверяются на сервере; здесь — понятная таблица, кто что может */
const RIGHTS = [
  ['Создавать и менять заказы, отправлять флористу', 1, 1, 0],
  ['Видеть телефоны, адреса и суммы заказов', 1, 1, 0],
  ['Собирать букеты: очередь «К сборке», «Букет собран», вопрос менеджеру', 'опция', 'опция', 1],
  ['Склад: смотреть остатки и списывать', 1, 1, 1],
  ['Склад: приход, новые позиции, цены', 1, 1, 0],
  ['Касса: поступления за день, отметка о чеке, сверка с кассой', 1, 1, 0],
  ['Клиенты и журнал заказов', 1, 1, 0],
  ['Команда: добавлять, отключать, менять роли', 1, 1, 0],
  ['Назначать и менять директора', 0, 1, 0],
  ['Финансы, зарплата, налоги, отчёты', 0, 1, 0],
  ['Список каналов заказа', 0, 1, 0],
  ['Точки: добавлять, привязывать сотрудников, сводка по точкам', 0, 1, 0],
];
pages.roles = async () => {
  const cell = v => v === 1 ? '<span class="yes" aria-label="да">✓</span>' : v === 0 ? '<span class="no" aria-label="нет">—</span>' : `<span class="opt">${v}</span>`;
  view().innerHTML = pageHead('Роли и права', 'Что может каждая роль. Права проверяются на сервере — скрыть кнопку недостаточно.', '<a class="btn" href="#team">Команда</a>') + `
    <div class="card"><div class="tbl-wrap"><table class="tbl rights"><thead><tr><th>Действие</th><th>Менеджер</th><th>Директор</th><th>Флорист</th></tr></thead>
      <tbody>${RIGHTS.map(([l, m, d, f]) => `<tr><td>${l}</td><td>${cell(m)}</td><td>${cell(d)}</td><td>${cell(f)}</td></tr>`).join('')}</tbody></table></div>
      <p class="muted small" style="margin-top:12px"><b>Опция «ещё и флорист».</b> В маленькой студии менеджер или владелец часто сам собирает букеты. Отметьте это в «Команде» — у сотрудника появится раздел «К сборке», а всё, что он видел как менеджер, останется. Флорист без роли менеджера телефонов и денег не видит.</p></div>`;
};
pages.team = async (_, my) => {
  const draw = async () => {
    const r = await api('GET', '/team'); if (stale(my)) return;
    const ro = S.tenant.is_demo, iAmDir = S.user.role === 'director';
    const canEdit = u => !ro && (iAmDir || u.role !== 'director');
    const roleCtl = u => !canEdit(u) ? `<span class="badge ${{ manager: 'b-new', florist: 'b-ready', director: 'b-delivery' }[u.role]}">${roleText(u)}</span>`
      : `<div class="row wrap role-ctl">${u.id === S.user.id ? `<span class="badge ${{ manager: 'b-new', director: 'b-delivery', florist: 'b-ready' }[u.role]}">${ROLE_RU[u.role]}</span>`
        : `<select data-setrole="${u.id}" aria-label="Роль: ${esc(u.name)}">${['florist', 'manager', ...(iAmDir ? ['director'] : [])].map(k => `<option value="${k}" ${u.role === k ? 'selected' : ''}>${ROLE_RU[k]}</option>`).join('')}</select>`}
        ${u.role !== 'florist' ? `<label class="chk-inline"><input type="checkbox" data-also="${u.id}" ${u.also_florist ? 'checked' : ''}> ещё и флорист</label>` : ''}</div>`;
    const brCtl = u => !multi() ? '' : u.role === 'director' ? '<span class="muted small">все точки</span>'
      : iAmDir && !ro ? `<select data-setbr="${u.id}" aria-label="Точка: ${esc(u.name)}">${brOptions(u.branch_id || '', true)}</select>` : `<span class="muted small">${u.branch_id ? esc(brName(u.branch_id)) : 'все точки'}</span>`;
    view().innerHTML = pageHead('Команда', 'Сотрудники студии, их роли и доступ', '<a class="btn" href="#roles">Роли и права</a>' + (iAmDir ? '<a class="btn" href="#channels">Каналы и город</a><a class="btn" href="#integrations">Площадки</a>' : '')) + `<div class="two"><div class="card"><h2>Сотрудники</h2>${r.users.map(u => `<div class="list-row"><div class="grow"><b>${esc(u.name)}</b>${u.active ? '' : ' <span class="badge b-cancelled">Отключён</span>'}${u.email ? `<div class="muted small">${esc(u.email)}</div>` : ''}<div style="margin-top:6px">${roleCtl(u)}</div>${multi() ? `<div class="row wrap" style="margin-top:6px;gap:6px;align-items:center">${icon('pin')}${brCtl(u)}</div>` : ''}</div>${u.id === S.user.id ? '<span class="muted small">это вы</span>' : ro ? '' : `<div class="col-btns">${iAmDir && u.active ? `<button class="btn sm" data-reset="${u.id}" data-name="${esc(u.name)}">Сбросить пароль</button>` : ''}<button class="btn sm" data-tog="${u.id}" data-to="${!u.active}">${u.active ? 'Отключить' : 'Включить'}</button></div>`}</div>`).join('')}</div>
      <div class="card"><h2>Пригласить сотрудника</h2>${ro ? '<p class="muted small">В общей демо-студии это закрыто: изменения увидели бы все тестировщики. Зарегистрируйте свою студию на странице входа — это бесплатно.</p>' : `<p class="muted small">Ссылка на 72 часа: сотрудник откроет её, сам укажет имя, почту и пароль и сразу войдёт. Одна ссылка — один сотрудник.</p>
      <div class="row wrap inv-row"><select id="inv-role" aria-label="Роль приглашённого"><option value="florist">Флорист</option><option value="manager">Менеджер</option>${iAmDir ? '<option value="director">Директор (финансы)</option>' : ''}</select><button class="btn pri" id="inv-go" type="button">Создать ссылку</button></div>
      <div id="invs"></div>
      <details class="add-pw"><summary class="muted">Добавить самому, с паролем</summary><form id="tf" novalidate style="margin-top:12px"><div class="fld" data-fld="name"><label for="t-name">Имя</label><input id="t-name" name="name" type="text" maxlength="80" autocomplete="off"></div><div class="fld" data-fld="email"><label for="t-email">Почта (логин)</label><input id="t-email" name="email" type="email"></div>
      <div class="fld" data-fld="password"><label for="t-pw">Пароль (от 8 символов)</label><input id="t-pw" name="password" type="text" autocomplete="off"></div><div class="fld" data-fld="role"><label for="t-role">Роль</label><select id="t-role" name="role"><option value="florist">Флорист</option><option value="manager">Менеджер</option>${iAmDir ? '<option value="director">Директор (финансы)</option>' : ''}</select></div>
      <label class="chk-inline hide" id="t-also-box" style="margin-bottom:12px"><input type="checkbox" name="also_florist" id="t-also"> ещё и собирает букеты (флорист)</label><button class="btn" type="submit">Добавить</button></form></details>`}</div></div>`;
    if (!ro) loadInvites();
    if ($('#tf')) {
      $('#t-role').onchange = () => $('#t-also-box').classList.toggle('hide', $('#t-role').value === 'florist');
      $('#tf').onsubmit = async e => { e.preventDefault(); fieldErrors($('#tf'), {}); const b = $('button', e.target); busy(b, true); const body = Object.fromEntries(new FormData(e.target)); body.also_florist = $('#t-also').checked; try { await api('POST', '/team', body); toast('Сотрудник добавлен', 'good'); await draw(); } catch (x) { busy(b, false); if (x.status === 422 || x.status === 409) fieldErrors($('#tf'), x.fields); else toast(errMsg(x), 'bad'); } };
    }
    const setRoles = async (uid, body) => {
      try {
        await api('POST', `/team/${uid}/roles`, body); toast('Роль сохранена', 'good');
        if (uid === S.user.id) { const me = await api('GET', '/me'); S.user = me.user; renderShell('team'); }
      } catch (x) { toast(errMsg(x), 'bad'); }
      await draw();
    };
    view().onchange = async e => {
      const sb = e.target.closest('select[data-setbr]');
      if (sb) { try { await api('POST', `/team/${sb.dataset.setbr}/branch`, { branch_id: sb.value || null }); toast(sb.value ? `Сотрудник видит только точку «${brName(sb.value)}»` : 'Сотрудник видит все точки', 'good'); } catch (x) { toast(errMsg(x), 'bad'); } await draw(); return; }
      const r1 = e.target.closest('select[data-setrole]'), a = e.target.closest('input[data-also]');
      if (r1) setRoles(r1.dataset.setrole, { role: r1.value });
      if (a) setRoles(a.dataset.also, { also_florist: a.checked });
    };
    view().onclick = async e => {
      const inv = e.target.closest('#inv-go'), rv = e.target.closest('[data-revoke]'), rs = e.target.closest('[data-reset]');
      if (inv) {
        busy(inv, true);
        try {
          const role = $('#inv-role').value, x = await api('POST', '/team/invites', { role }, { retry: false });
          shareLinkModal('Ссылка-приглашение', x.path, `Приглашение в «${S.tenant.name}» (${ROLE_RU[role].toLowerCase()}). Откройте ссылку, укажите имя, почту и пароль:`,
            `Роль — ${ROLE_RU[role].toLowerCase()}. Ссылка действует 72 часа и только для одного человека. Пока её не открыли, её можно отозвать.`);
          loadInvites();
        } catch (x) { toast(errMsg(x), 'bad'); }
        busy(inv, false); return;
      }
      if (rv) { busy(rv, true); try { await api('POST', `/team/invites/${rv.dataset.revoke}/revoke`); toast('Ссылка отозвана', 'good'); } catch (x) { toast(errMsg(x), 'bad'); } loadInvites(); return; }
      if (rs) {
        busy(rs, true);
        try {
          const x = await api('POST', `/team/${rs.dataset.reset}/reset-link`, {}, { retry: false });
          shareLinkModal(`Новый пароль: ${rs.dataset.name}`, x.path, 'Ссылка, чтобы задать новый пароль в Лотос CRM:',
            `Ссылка действует 24 часа и один раз. Когда ${esc(rs.dataset.name)} задаст новый пароль, старый перестанет работать, а вход на других устройствах закончится. Прежние ссылки сброса для этого сотрудника больше не работают.`);
        } catch (x) { toast(errMsg(x), 'bad'); }
        busy(rs, false); return;
      }
      const b = e.target.closest('[data-tog]'); if (!b) return; busy(b, true); try { await api('POST', `/team/${b.dataset.tog}/active`, { active: b.dataset.to === 'true' }); await draw(); } catch (x) { busy(b, false); toast(errMsg(x), 'bad'); }
    };
  };
  const loadInvites = async () => {
    let r; try { r = await api('GET', '/team/invites'); } catch { return; }
    if (stale(my) || !$('#invs')) return;
    $('#invs').innerHTML = r.invites.length ? `<h3 class="inv-h">Ждут ответа</h3>${r.invites.map(i => `<div class="list-row"><div class="grow"><b>${ROLE_RU[i.role]}</b><div class="muted small">до ${fmtWhen(i.expires_at)}${i.created_by ? ' · создал(а) ' + esc(i.created_by) : ''}</div></div><button class="btn sm" data-revoke="${i.id}">Отозвать</button></div>`).join('')}` : '';
  };
  await draw();
};
/* Площадки: Kaspi — по токену магазина; Wolt и Flowwow — после доступа от площадки */
pages.integrations = async (_, my) => {
  const ro = S.tenant.is_demo;
  const when = t => t ? fmtWhen(t) : '—';
  const draw = k => {
    view().innerHTML = pageHead('Площадки', 'Заказы с площадок попадают на доску сами, с пометкой канала и оплатой') + `<div class="two">
      <div class="card" id="kaspi"><div class="row between wrap"><h2 style="margin:0">Kaspi Магазин</h2>${k.connected ? (k.enabled ? '<span class="badge b-ready">Подключён</span>' : '<span class="badge b-cancelled">Выключен</span>') : '<span class="badge b-warn">Не подключён</span>'}</div>
        ${k.connected ? `<dl class="kv" style="margin-top:12px"><dt>Токен</dt><dd>••••${esc(k.token_tail)}</dd><dt>Последняя проверка</dt><dd>${when(k.last_sync)}</dd><dt>Последняя удачная</dt><dd>${when(k.last_ok)}</dd><dt>Загружено заказов</dt><dd>${k.imported}</dd></dl>
          ${k.last_error ? `<div class="alert warn" style="margin-top:10px"><b>Что-то пошло не так</b>${esc(k.last_error)}</div>` : ''}` : '<p class="muted small" style="margin-top:8px">Новые заказы магазина в Kaspi будут появляться на доске сами: имя и телефон покупателя, адрес, дата доставки, сумма (оплачено через Kaspi). Проверка — раз в 2 минуты, пока открыта доска.</p>'}
        ${ro ? '<p class="muted small" style="margin-top:10px">В демо-студии подключение закрыто.</p>' : `<form id="kf" novalidate style="margin-top:12px"><div class="fld" data-fld="token"><label for="k-token">${k.connected ? 'Новый токен' : 'Токен API магазина'}</label><input id="k-token" type="password" autocomplete="off" maxlength="200" placeholder="Кабинет Kaspi → Настройки → Токен API"></div>
          <div class="row wrap"><button class="btn pri" type="submit">${k.connected ? 'Заменить токен' : 'Подключить'}</button>${k.connected ? `<button class="btn" type="button" id="ksync">Проверить сейчас</button><button class="btn" type="button" id="ktog">${k.enabled ? 'Выключить' : 'Включить'}</button><button class="btn danger" type="button" id="kdel">Отключить</button>` : ''}</div></form>`}
        <p class="muted small" style="margin-top:12px">Токен хранится зашифрованным и не показывается после сохранения. Загрузка — бета: первые дни сверяйте заказы с кабинетом Kaspi.</p></div>
      <div class="card"><h2>Wolt и Flowwow</h2><p class="muted small" style="margin-top:8px"><b>Wolt</b> даёт доступ к заказам только партнёрам-интеграторам после проверки. <b>Flowwow</b> держит API продавца в закрытом тестировании. Когда площадка выдаст вам доступ, подключим так же, как Kaspi. Пока вносите такие заказы вручную, канал выбирается в новом заказе.</p></div></div>`;
  };
  const load = async () => { const k = await api('GET', '/integrations/kaspi'); if (stale(my)) return; draw(k); };
  view().onsubmit = async e => {
    if (e.target.id !== 'kf') return; e.preventDefault();
    const b = $('button[type=submit]', e.target); busy(b, true); fieldErrors(e.target, {});
    try { await api('PUT', '/integrations/kaspi', { token: $('#k-token').value.trim() }); S.kaspi = undefined; toast('Kaspi подключён', 'good'); await load(); }
    catch (x) { busy(b, false); if (x.status === 422) fieldErrors(e.target, x.fields); else toast(errMsg(x), 'bad'); }
  };
  view().onclick = async e => {
    const id = e.target.id; if (!['ksync', 'ktog', 'kdel'].includes(id)) return;
    busy(e.target, true, id === 'ksync' ? 'Проверяем…' : undefined);
    try {
      if (id === 'ksync') { S.kaspi = undefined; const r = await kaspiTick(null, true); toast(r?.error ? r.error : r?.recent ? 'Проверяли меньше минуты назад' : r?.created?.length ? `Загружено заказов: ${r.created.length}` : 'Новых заказов нет', r?.error ? 'bad' : 'good'); }
      if (id === 'ktog') { const k = await api('GET', '/integrations/kaspi'); await api('PUT', '/integrations/kaspi', { enabled: !k.enabled }); }
      if (id === 'kdel') { await api('DELETE', '/integrations/kaspi'); S.kaspi = false; toast('Kaspi отключён'); }
    } catch (x) { toast(errMsg(x), 'bad'); }
    await load();
  };
  await load();
};
/* Каналы заказа: свой список студии (директор). Старые заказы сохраняют свой канал, даже если его убрали из списка. */
pages.channels = async (_, my) => {
  const r = await api('GET', '/settings/channels'); if (stale(my)) return;
  let list = [...r.channels];
  const ro = S.tenant.is_demo;
  const draw = () => {
    view().innerHTML = pageHead('Каналы и город', 'Откуда приходят заказы: эти кнопки менеджер видит в новом заказе, по ним же — выручка по каналам') + `
      <div class="two"><div class="card"><h2>Ваш список</h2>${ro ? '<p class="muted small">В демо-студии список не меняется. Зарегистрируйте свою студию, чтобы настроить его.</p>' : ''}
        <ul class="chan-list">${list.map((c, i) => `<li><span class="grow">${esc(c)}</span>${ro ? '' : `<button class="btn sm ghost" data-up="${i}" ${i ? '' : 'disabled'} aria-label="Выше: ${esc(c)}">↑</button><button class="btn sm ghost" data-rm="${i}" ${list.length > 1 ? '' : 'disabled'} aria-label="Убрать: ${esc(c)}">×</button>`}</li>`).join('')}</ul>
        ${ro ? '' : `<form id="chf" class="row" style="margin-top:12px" novalidate><input id="chn" maxlength="30" placeholder="Новый канал, например Wolt" aria-label="Новый канал"><button class="btn" type="submit">Добавить</button></form>
        <div class="form-actions"><button class="btn pri" id="chsave">Сохранить список</button><button class="btn ghost" id="chdef">Как по умолчанию</button></div>`}</div>
        <div class="card"><h2>Быстро добавить</h2><div class="chips">${r.suggest.filter(x => !list.some(c => c.toLowerCase() === x.toLowerCase())).map(x => `<button type="button" class="chip" data-add="${esc(x)}" ${ro ? 'disabled' : ''}>+ ${esc(x)}</button>`).join('') || '<span class="muted small">Всё уже в списке</span>'}</div>
        <p class="muted small" style="margin-top:12px">Заказы из Kaspi могут приходить сами — подключите магазин на странице <a href="#integrations">«Площадки»</a>.</p></div>
        <div class="card"><h2>Город студии</h2><p class="muted small">С него начинается адрес в новом заказе; подсказки улиц и домов 2GIS — по Алматы и Астане.</p>
          <form id="cityf" class="row" style="margin-top:8px" novalidate><select id="city" aria-label="Город студии" ${ro ? 'disabled' : ''}>${[...new Set([S.tenant.city || 'Алматы', ...(S.tenant.cities || [])])].map(c => `<option ${c === S.tenant.city ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>${ro ? '' : '<button class="btn" type="submit">Сохранить</button>'}</form></div>
        <div class="card"><h2>Бонусы постоянным клиентам</h2><p class="muted small">Правила бонусов теперь в <a href="#clients">«Клиентах»</a> → «Бонусы и скидки».</p></div></div>`;
  };
  const add = v => { v = v.trim().replace(/\s+/g, ' '); if (!v) return; if (list.some(c => c.toLowerCase() === v.toLowerCase())) return toast('Такой канал уже есть'); list.push(v.slice(0, 30)); draw(); };
  view().onclick = async e => {
    const up = e.target.closest('[data-up]'), rm = e.target.closest('[data-rm]'), ad = e.target.closest('[data-add]');
    if (up) { const i = +up.dataset.up; [list[i - 1], list[i]] = [list[i], list[i - 1]]; draw(); }
    if (rm) { list.splice(+rm.dataset.rm, 1); draw(); }
    if (ad) add(ad.dataset.add);
    if (e.target.id === 'chdef') { list = [...r.default]; draw(); }
    if (e.target.id === 'chsave') {
      const b = e.target; busy(b, true);
      try { const x = await api('PUT', '/settings/channels', { channels: list }); S.tenant.channels = x.channels; list = [...x.channels]; toast('Список каналов сохранён', 'good'); draw(); }
      catch (x) { busy(b, false); toast(errMsg(x), 'bad'); }
    }
  };
  view().onsubmit = async e => {
    if (e.target.id === 'cityf') {
      e.preventDefault(); const b = $('button', e.target); busy(b, true);
      try { S.tenant.city = (await api('PUT', '/settings/city', { city: $('#city').value })).city; toast('Город студии сохранён', 'good'); } catch (x) { toast(errMsg(x), 'bad'); } finally { busy(b, false); }
      return;
    }
    if (e.target.id !== 'chf') return; e.preventDefault(); add($('#chn').value); $('#chn')?.focus();
  };
  draw();
};
/* Справочник услуг (директор): название и цена. Себестоимость не ведётся (решение владельца 26.12, PRD-3).
   Выключенная услуга пропадает из новых заказов, в старых остаётся с прежней ценой. */
pages.services = async (_, my) => {
  let list = [];
  view().innerHTML = pageHead('Услуги и цены', 'Оформление, коробка, доставка за город — добавляются в заказ кнопкой и входят в цену букета')
    + `<div class="card"><h2>Новая услуга</h2><div class="svc-new"><div class="fld"><label for="sv-n">Название</label><input id="sv-n" type="text" maxlength="60" placeholder="Оформление"></div>
      <div class="fld"><label for="sv-p">Цена, ₸</label><input id="sv-p" type="number" min="0" step="100" inputmode="numeric" placeholder="1500"></div><button class="btn pri" id="sv-add">Добавить</button></div><div class="errtxt" id="sv-err" role="alert"></div>
      <p class="muted small">Цена услуги фиксируется в заказе при сохранении: если позже поменять её здесь, старые заказы не изменятся.</p></div><div id="sv-list">${skeleton(3)}</div>`;
  const draw = () => {
    $('#sv-list').innerHTML = list.length ? `<div class="card" style="padding:4px 18px">${list.map(x => `<div class="list-row svc-row ${x.active ? '' : 'off'}" data-id="${x.id}">
      <input type="text" maxlength="60" data-k="name" value="${esc(x.name)}" aria-label="Название услуги"><input type="number" min="0" step="100" inputmode="numeric" data-k="price" value="${x.price}" aria-label="Цена: ${esc(x.name)}">
      <label class="seg-o"><input type="checkbox" data-k="active" ${x.active ? 'checked' : ''}> в заказах</label></div>`).join('')}</div>`
      : '<div class="card empty"><b>Услуг пока нет</b>Добавьте первую — например, «Оформление» за 1 500 ₸.</div>';
  };
  const load = async () => { const r = await api('GET', '/services'); if (stale(my)) return; list = r.services; draw(); };
  $('#sv-add').onclick = async e => {
    const b = e.currentTarget; $('#sv-err').textContent = ''; busy(b, true);
    try { await api('POST', '/services', { name: $('#sv-n').value.trim(), price: $('#sv-p').value.trim() || 0 }); $('#sv-n').value = ''; $('#sv-p').value = ''; toast('Услуга добавлена', 'good'); await load(); $('#sv-n').focus(); }
    catch (err) { $('#sv-err').textContent = err.fields?.name || err.fields?.price || errMsg(err); } finally { busy(b, false); }
  };
  $('#sv-n').onkeydown = $('#sv-p').onkeydown = e => { if (e.key === 'Enter') $('#sv-add').click(); };
  $('#sv-list').addEventListener('change', async e => {
    const row = e.target.closest('[data-id]'), k = e.target.dataset.k; if (!row || !k) return;
    const x = list.find(i => i.id === row.dataset.id), v = k === 'active' ? e.target.checked : e.target.value.trim();
    try { const r = await api('PATCH', '/services/' + x.id, { [k]: v }); Object.assign(x, r.service); row.classList.toggle('off', !x.active); toast('Сохранено', 'good'); }
    catch (err) { toast(err.fields?.[k] || errMsg(err), 'bad'); draw(); }
  });
  await load(); $('#sv-n').focus();
};

pages.more = async () => {
  const row = (h, l) => `<a class="list-row" href="#${h}" style="color:inherit"><b>${l}</b><span>›</span></a>`, role = S.user.role;
  const inTabs = tabsFor(role).map(x => x[0]);
  const links = [...navFor(role).filter(x => x[0] !== '-' && !inTabs.includes(x[0])).map(x => [x[0], x[1]])];
  const setup = [...(role === 'director' ? [['services', 'Услуги и цены'], ['clients', 'Бонусы и скидки — в «Клиентах»'], ['channels', 'Каналы и город'], ['integrations', 'Площадки: Kaspi']] : []), ...(isMgr() ? [['roles', 'Роли и права']] : [])];
  view().innerHTML = pageHead('Ещё', `${esc(S.user.name)} · ${roleText().toLowerCase()}`) + `<div class="card" style="padding:4px 18px">${links.map(([h, l]) => row(h, l)).join('')}</div>`
    + (setup.length ? `<h2 class="more-h">Настройки студии</h2><div class="card" style="padding:4px 18px">${setup.map(([h, l]) => row(h, l)).join('')}</div>` : '') + `<div class="card" style="padding:4px 18px"><div class="list-row"><b>Студия</b><span class="muted">${esc(S.tenant.name)}</span></div><div class="list-row"><label for="lang2"><b>Язык</b></label>${I18N.picker('lang2')}</div><div class="list-row"><button class="btn" id="pw2">Сменить пароль</button><button class="btn danger" id="lo">Выйти</button></div></div>`;
  $('#lo').onclick = () => logout();
  $('#pw2').onclick = () => pwModal();
  $('#lang2').onchange = e => I18N.set(e.target.value);
};

/* ---------- финансы (директор) ---------- */
S.fin = { month: null, meta: null, taxPeriod: 'half', taxRef: null, year: null, moneyKind: '', moneyCat: '' };
const curMonth = () => S.fin.month || (S.today || '').slice(0, 7);
const addMonth = (ym, n) => { const [y, m] = ym.split('-').map(Number); const d = new Date(Date.UTC(y, m - 1 + n, 1)); return d.toISOString().slice(0, 7); };
const pct = (a, b) => (b ? Math.round((a - b) * 100 / Math.abs(b)) : null);
const signMoney = n => (n < 0 ? '−' : '') + money(Math.abs(n));
async function finMeta() { if (!S.fin.meta) S.fin.meta = await api('GET', '/fin/meta'); return S.fin.meta; }
function monthNav(label, onMove) {
  const id = 'mn' + Math.random().toString(36).slice(2, 7);
  setTimeout(() => { const r = $('#' + id); if (!r) return; r.onclick = e => { const b = e.target.closest('[data-mv]'); if (b) onMove(+b.dataset.mv); }; });
  return `<div class="month-nav" id="${id}"><button class="btn sm" data-mv="-1" aria-label="Предыдущий период">‹</button><b>${esc(label)}</b><button class="btn sm" data-mv="1" aria-label="Следующий период">›</button></div>`;
}
const kpi = (label, value, sub = '', cls = '') => `<div class="kpi ${cls}"><div class="kl">${label}</div><div class="kv2">${value}</div>${sub ? `<div class="ks">${sub}</div>` : ''}</div>`;
const delta = (a, b, goodUp = true) => { const d = pct(a, b); if (d === null || !isFinite(d)) return ''; const good = goodUp ? d >= 0 : d <= 0; return `<span class="${good ? 'pos' : 'neg'}">${d > 0 ? '▲' : d < 0 ? '▼' : '•'} ${Math.abs(d)}%</span> к прошлому месяцу`; };
/* Столбики: одна серия (величина), подпись значения — во всплывающей подсказке. */
function vbars(points, { signed = false } = {}) {
  const max = Math.max(1, ...points.map(p => Math.abs(p.value)));
  const hasNeg = signed && points.some(p => p.value < 0);
  return `<div class="vbars ${hasNeg ? 'signed' : ''}" role="img" aria-label="${esc(points.map(p => `${p.label}: ${signMoney(p.value)}`).join('; '))}">${points.map(p => {
    const h = Math.max(p.value ? 2 : 0, Math.round(Math.abs(p.value) / max * 100));
    return `<div class="vb ${p.value < 0 ? 'neg' : ''} ${p.muted ? 'muted' : ''}" tabindex="0" data-tip="${esc(p.tip || `${p.label}: ${signMoney(p.value)}`)}"><i style="height:${hasNeg ? h / 2 : h}%"></i><span>${esc(p.short ?? p.label)}</span></div>`;
  }).join('')}</div>`;
}
function hbars(rows, total) {
  const max = Math.max(1, ...rows.map(r => r.value));
  return rows.length ? rows.map(r => `<div class="hb" tabindex="0" data-tip="${esc(`${r.label}: ${money(r.value)}${total ? ` (${Math.round(r.value * 100 / total)}%)` : ''}`)}"><div class="row between"><span>${esc(r.label)}</span><b>${money(r.value)}</b></div><div class="bar"><i style="width:${Math.max(1, r.value / max * 100)}%"></i></div></div>`).join('') : '<p class="muted">Нет данных за период</p>';
}
function downloadCsv(name, rows) {
  // Текст, начинающийся с = + - @ (или табуляции), Excel может выполнить как формулу: экранируем апострофом.
  // Числа (суммы, в том числе отрицательные) не трогаем.
  const cell = v => { let t = String(v ?? ''); if (typeof v === 'string' && /^[=+\-@\t\r]/.test(t)) t = "'" + t; return /[;"\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  const blob = new Blob(['﻿' + rows.map(r => r.map(cell).join(';')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const optList = (list, sel) => list.map(x => `<option ${x === sel ? 'selected' : ''}>${esc(x)}</option>`).join('');
const fld = (id, label, input, hint = '') => `<div class="fld" data-fld="${id}"><label for="x-${id}">${label}</label>${input}${hint ? `<div class="hint">${hint}</div>` : ''}</div>`;
function formModal({ title, body, submit, okMsg, onOk }) {
  modal({ title, body: body + '<div class="errtxt" id="merr" role="alert"></div>', actions: [{ label: 'Отмена' }, { label: submit, cls: 'pri', stay: true, onClick: async close => {
    const root = $('#m-body'); fieldErrors(root, {}); $('#merr').textContent = '';
    const vals = Object.fromEntries($$('[data-k]', root).map(e => [e.dataset.k, e.type === 'checkbox' ? e.checked : e.value.trim()]));
    try { await onOk(vals); close(); if (okMsg) toast(okMsg, 'good'); }
    catch (e) { if (e.fields && Object.keys(e.fields).length) { fieldErrors(root, Object.fromEntries(Object.entries(e.fields).map(([k, v]) => [k, typeof v === 'string' ? v : 'Проверьте']))); if (!$$('.fld.err', root).length) $('#merr').textContent = errMsg(e); } else $('#merr').textContent = errMsg(e); return false; }
  } }] });
}

/* обзор */
pages.fin = async (_, my) => {
  const load = async () => {
    const d = await api('GET', '/fin/overview?month=' + curMonth()); if (stale(my)) return;
    S.fin.month = d.month; const p = d.pnl, pv = d.prev;
    const todo = [];
    if (d.recurring.pending) todo.push(`<a class="list-row" href="#fixed" style="color:inherit"><div><b>Постоянные платежи не проведены: ${d.recurring.pending}</b><div class="muted small">Аренда, коммунальные и др. на ${money(d.recurring.pending_sum)}</div></div><span>›</span></a>`);
    if (d.payroll.staff && d.payroll.accrued < d.payroll.staff) todo.push(`<a class="list-row" href="#payroll" style="color:inherit"><div><b>Зарплата не начислена</b><div class="muted small">Начислено ${d.payroll.accrued} из ${d.payroll.staff} сотрудников</div></div><span>›</span></a>`);
    if (d.payroll.to_pay) todo.push(`<a class="list-row" href="#payroll" style="color:inherit"><div><b>Зарплата к выплате: ${money(d.payroll.to_pay)}</b><div class="muted small">Начислена, но ещё не выплачена</div></div><span>›</span></a>`);
    if (d.tax.estimate > d.tax.paid) todo.push(`<a class="list-row" href="#taxes" style="color:inherit"><div><b>Налог за ${esc(d.tax.label.toLowerCase())}: ~${money(d.tax.estimate - d.tax.paid)}</b><div class="muted small">Оценка по текущим данным, начислено ${money(d.tax.estimate)}, уплачено ${money(d.tax.paid)}</div></div><span>›</span></a>`);
    if (d.unpaid.length) todo.push(`<a class="list-row" href="#unpaid" data-jump="unpaid" style="color:inherit"><div><b>Заказчики должны: ${d.unpaid.length} зак.</b><div class="muted small">осталось получить ${money(d.unpaid.reduce((a, o) => a + o.due, 0))}</div></div><span>›</span></a>`);
    const line = (l, v, cls = '', b = false) => `<div class="pl ${cls}"><span>${l}</span>${b ? `<b>${signMoney(v)}</b>` : `<span>${signMoney(v)}</span>`}</div>`;
    view().innerHTML = pageHead('Финансы', 'Выручка считается по выполненным заказам, расходы — по операциям', monthNav(d.label, n => { S.fin.month = addMonth(curMonth(), n); view().innerHTML = skeleton(3); load().catch(e => showError(e, route)); }) + '<a class="btn pri" href="#money">+ Операция</a>') + `
      <div class="kpis">${kpi('Выручка', money(p.revenue), `${p.orders} зак. · ср. чек ${money(p.avg_check)}<br>${delta(p.revenue, pv.revenue)}`)}${kpi('Расходы', money(p.expenses), delta(p.expenses, pv.expenses, false))}
        ${kpi('Чистая прибыль', signMoney(p.profit), `маржа ${p.margin}%<br>${delta(p.profit, pv.profit)}`, p.profit < 0 ? 'bad' : p.profit > 0 ? 'good' : '')}${kpi('Ожидается', money(d.pipeline.amount), `${d.pipeline.orders} зак. ещё в работе в этом месяце`)}</div>
      ${todo.length ? `<div class="card" style="padding:4px 18px;margin-bottom:18px"><h2 style="margin:14px 0 4px">Требует внимания</h2>${todo.join('')}</div>` : ''}
      <div class="card" style="margin-bottom:18px"><div class="row between"><h2>Выручка по дням</h2><span class="muted small">наведите на столбик</span></div>${vbars(d.days.map(x => ({ label: fmtDay(x.day), short: +x.day.slice(8) % 5 === 0 || x.day.slice(8) === '01' ? +x.day.slice(8) : '', value: x.revenue, tip: `${fmtDay(x.day)}: ${money(x.revenue)} · ${x.orders} зак.`, muted: x.day > S.today })))}</div>
      <div class="two"><div class="card"><h2>Отчёт о прибыли</h2>
          ${line('Выручка по заказам', p.revenue)}${line('Прочие доходы', p.other_income)}${line('Закуп цветов и материалов', -p.purchases)}${line('Валовая прибыль', p.gross_profit, 'sum', true)}
          ${line('Зарплата и взносы', -p.payroll)}${line('Налог с дохода', -p.taxes)}${line('Прочие расходы', -p.other_expenses)}${line('Чистая прибыль', p.profit, 'sum total ' + (p.profit < 0 ? 'neg' : 'pos'), true)}
          ${p.owner_in || p.owner_out ? `<p class="muted small" style="margin-top:10px">Не входит в прибыль: вложения владельца ${money(p.owner_in)}, изъятия ${money(p.owner_out)}</p>` : ''}</div>
        <div class="card"><h2>Расходы по статьям</h2>${hbars(p.by_category.map(c => ({ label: c.category, value: c.amount })), p.expenses)}</div></div>
      <div class="two" style="margin-top:18px"><div class="card"><h2>Выручка по каналам</h2>${hbars(d.channels.map(c => ({ label: `${c.channel} · ${c.orders} зак.`, value: c.revenue })), p.revenue)}</div>
        <div class="card" id="unpaid"><h2>Неоплаченные заказы</h2>${d.unpaid.length ? d.unpaid.map(o => `<a class="list-row" href="#order/${o.id}" style="color:inherit"><div class="grow"><b>№${o.number} · ${esc(o.name)}</b><div class="muted small">${fmtDay(o.due_date)} · ${esc(payText(o))} · ${STATUS[o.status]}</div></div><div style="text-align:right"><b>${money(o.due)}</b><div class="muted small">из ${money(o.price)}</div></div></a>`).join('') : '<p class="muted">Все выполненные заказы оплачены</p>'}</div></div>`;
    $('[data-jump]')?.addEventListener('click', e => { e.preventDefault(); $('#unpaid').scrollIntoView({ behavior: 'smooth' }); });
  };
  await load();
};

/* операции */
function entryModal(kind, after) {
  const m = S.fin.meta, cats = kind === 'income' ? m.income_cats : m.expense_cats, idem = newId(); // повтор того же окна не запишет операцию дважды
  formModal({ title: kind === 'income' ? 'Новый доход' : 'Новый расход', submit: 'Сохранить', okMsg: 'Операция добавлена',
    body: `<div class="grid2">${fld('category', 'Статья', `<select id="x-category" data-k="category">${optList(cats)}</select>`)}${fld('amount', 'Сумма, ₸', '<input id="x-amount" data-k="amount" type="number" min="1" inputmode="numeric" placeholder="0">')}
      ${fld('day', 'Дата', `<input id="x-day" data-k="day" type="date" value="${S.today}">`)}${fld('account', 'Счёт', `<select id="x-account" data-k="account">${optList(m.accounts)}</select>`)}</div>
      ${fld('note', 'Комментарий', '<input id="x-note" data-k="note" type="text" maxlength="300" placeholder="Поставщик, № счёта…">')}${kind === 'income' ? '<p class="muted small">Выручку по заказам вносить не нужно — она считается автоматически.</p>' : ''}`,
    onOk: async v => { await api('POST', '/fin/entries', { kind, ...v, idem }); await after(); } });
}
const SRC = { recurring: 'постоянный', payroll: 'зарплата', tax: 'налог', stock: 'склад' };
pages.money = async (_, my) => {
  const m = await finMeta(); if (stale(my)) return;
  const f = S.fin;
  const load = async () => {
    const qs = new URLSearchParams({ month: curMonth() }); if (f.moneyKind) qs.set('kind', f.moneyKind); if (f.moneyCat) qs.set('category', f.moneyCat);
    const d = await api('GET', '/fin/entries?' + qs); if (stale(my)) return; f.month = d.month;
    const cats = f.moneyKind === 'income' ? m.income_cats : f.moneyKind === 'expense' ? m.expense_cats : [...m.expense_cats, ...m.income_cats];
    view().innerHTML = pageHead('Операции', 'Доходы и расходы студии', monthNav(d.label, n => { f.month = addMonth(curMonth(), n); load().catch(e => showError(e, route)); }) + '<button class="btn" data-add="income">+ Доход</button><button class="btn pri" data-add="expense">+ Расход</button>') + `
      <div class="toolbar"><div class="chips" id="kinds">${[['', 'Все'], ['expense', 'Расходы'], ['income', 'Доходы']].map(([k, l]) => `<button class="chip ${f.moneyKind === k ? 'on' : ''}" data-kind="${k}">${l}</button>`).join('')}</div>
        <select id="cat" aria-label="Статья"><option value="">Все статьи</option>${optList(cats, f.moneyCat)}</select><button class="btn sm" id="csv">Скачать CSV</button></div>
      <div class="kpis small3">${kpi('Доходы (без выручки)', money(d.income))}${kpi('Расходы', money(d.expense))}${kpi('Операций', d.entries.length)}</div>
      ${d.entries.length ? `<div class="card" style="padding:4px 18px">${d.entries.map(e => `<div class="list-row"><div class="grow"><b>${esc(e.category)}</b> ${SRC[e.source] ? `<span class="badge b-ch">${SRC[e.source]}</span>` : ''}${m.non_pl.includes(e.category) ? ' <span class="badge b-warn">вне прибыли</span>' : ''}<div class="muted small">${fmtDay(e.day)} · ${esc(e.account)}${e.note ? ' · ' + esc(e.note) : ''}</div></div>
        <b class="${e.kind === 'income' ? 'pos' : ''}" style="white-space:nowrap">${e.kind === 'income' ? '+' : '−'}${money(e.amount)}</b>${e.source === 'payroll' ? '<span style="width:34px"></span>' : `<button class="btn sm ghost" data-del="${e.id}" aria-label="Удалить операцию" title="Удалить">✕</button>`}</div>`).join('')}</div>`
        : `<div class="card empty"><b>Операций нет</b>Добавьте расход или доход за этот месяц.</div>`}`;
    view().onclick = async e => {
      const k = e.target.closest('[data-kind]'), a = e.target.closest('[data-add]'), del = e.target.closest('[data-del]');
      if (k) { f.moneyKind = k.dataset.kind; f.moneyCat = ''; load().catch(x => toast(errMsg(x), 'bad')); }
      if (a) entryModal(a.dataset.add, load);
      if (del) modal({ title: 'Удалить операцию?', body: '<p>Операция исчезнет из отчётов. Это действие нельзя отменить.</p>', actions: [{ label: 'Не удалять' }, { label: 'Удалить', cls: 'coral', onClick: async () => { try { await api('DELETE', '/fin/entries/' + del.dataset.del); toast('Удалено', 'good'); await load(); } catch (x) { toast(errMsg(x), 'bad'); } } }] });
    };
    $('#cat').onchange = e => { f.moneyCat = e.target.value; load().catch(x => toast(errMsg(x), 'bad')); };
    $('#csv').onclick = () => downloadCsv(`operacii-${d.month}.csv`, [['Дата', 'Тип', 'Статья', 'Сумма', 'Счёт', 'Комментарий', 'Источник', 'Кто внёс'], ...d.entries.map(e => [e.day, e.kind === 'income' ? 'Доход' : 'Расход', e.category, e.kind === 'income' ? e.amount : -e.amount, e.account, e.note, SRC[e.source] || 'вручную', e.actor_name])]);
  };
  await load();
};

/* зарплата */
function staffModal(st, users, after) {
  const v = st || { name: '', position: '', salary: '', percent: 0, percent_base: 'all', user_id: null, active: true };
  formModal({ title: st ? 'Сотрудник' : 'Новый сотрудник', submit: 'Сохранить', okMsg: 'Сохранено',
    body: `<div class="grid2">${fld('name', 'Имя', `<input id="x-name" data-k="name" type="text" maxlength="80" value="${esc(v.name)}">`)}${fld('position', 'Должность', `<input id="x-position" data-k="position" type="text" maxlength="60" value="${esc(v.position)}" placeholder="Флорист">`)}
      ${fld('salary', 'Оклад в месяц, ₸', `<input id="x-salary" data-k="salary" type="number" min="0" step="1000" inputmode="numeric" value="${v.salary}">`)}${fld('percent', 'Процент, %', `<input id="x-percent" data-k="percent" type="number" min="0" max="100" step="0.5" value="${v.percent}">`)}</div>
      ${fld('percent_base', 'Процент считается от', `<select id="x-percent_base" data-k="percent_base"><option value="all" ${v.percent_base === 'all' ? 'selected' : ''}>всей выручки студии</option><option value="own" ${v.percent_base === 'own' ? 'selected' : ''}>своих заказов (оформил или собрал)</option></select>`)}
      ${fld('user_id', 'Аккаунт в CRM', `<select id="x-user_id" data-k="user_id"><option value="">— без входа в систему —</option>${users.map(u => `<option value="${u.id}" ${u.id === v.user_id ? 'selected' : ''}>${esc(u.name)} (${ROLE_RU[u.role].toLowerCase()})</option>`).join('')}</select>`, 'Нужен, чтобы считать процент от своих заказов')}
      ${st ? `<label class="chk ${v.active ? 'on' : ''}" style="min-height:0"><input type="checkbox" data-k="active" ${v.active ? 'checked' : ''}><span>Работает (включать в ведомость)</span></label>` : ''}`,
    onOk: async x => { x.user_id = x.user_id || null; await api(st ? 'PATCH' : 'POST', '/fin/staff' + (st ? '/' + st.id : ''), x); await after(); } });
}
pages.payroll = async (_, my) => {
  const m = await finMeta(); if (stale(my)) return;
  const load = async () => {
    const [d, sd] = await Promise.all([api('GET', '/fin/payroll?month=' + curMonth()), api('GET', '/fin/staff')]); if (stale(my)) return;
    S.fin.month = d.month;
    const editable = d.rows.filter(r => r.status !== 'paid');
    const ST = { draft: '<span class="badge b-ch">черновик</span>', accrued: '<span class="badge b-warn">начислено</span>', paid: '<span class="badge b-ready">выплачено</span>' };
    const num = (r, k) => r.status === 'paid' ? money(r[k]) : `<input class="cell" type="number" min="0" step="1000" inputmode="numeric" data-sid="${r.staff_id}" data-c="${k}" value="${r[k] || ''}" placeholder="0" aria-label="${k === 'extra' ? 'Премия' : 'Удержание'}: ${esc(r.name)}">`;
    view().innerHTML = pageHead('Зарплата', `Выручка за месяц: ${money(d.revenue)}. Налоги по ставкам из раздела «Налоги»`, monthNav(d.label, n => { S.fin.month = addMonth(curMonth(), n); load().catch(e => showError(e, route)); })) + `
      <div class="kpis">${kpi('Начислено (gross)', money(d.totals.gross))}${kpi('На руки', money(d.totals.net))}${kpi('Налоги и взносы', money(d.totals.withheld + d.totals.employer), `удержано ${money(d.totals.withheld)} · работодатель ${money(d.totals.employer)}`)}${kpi('Стоимость для студии', money(d.totals.cost))}</div>
      <div class="card" style="margin-bottom:18px"><div class="row between wrap" style="margin-bottom:10px"><h2 style="margin:0">Ведомость</h2>${editable.length ? '<button class="btn pri" id="accrue">Начислить / пересчитать</button>' : ''}</div>
      ${d.rows.length ? `<div class="tbl-wrap"><table class="tbl resp"><thead><tr><th>Сотрудник</th><th>Оклад</th><th>Процент</th><th>Премия</th><th>Удержание</th><th>Начислено</th><th>Налоги</th><th>На руки</th><th>Статус</th><th></th></tr></thead><tbody>
        ${d.rows.map(r => `<tr><td data-label="Сотрудник"><b>${esc(r.name)}</b><div class="muted small">${esc(r.position)}</div></td><td data-label="Оклад">${money(r.base)}</td><td data-label="Процент">${money(r.bonus)}${r.staff?.percent ? `<div class="muted small">${r.staff.percent}% ${r.staff.percent_base === 'own' ? 'своих' : 'всех'}${r.bonus_base != null ? ' от ' + money(r.bonus_base) : ''}</div>` : ''}</td>
          <td data-label="Премия">${num(r, 'extra')}</td><td data-label="Удержание">${num(r, 'penalty')}</td><td data-label="Начислено">${money(r.gross)}</td><td data-label="Налоги"><span class="tipable" tabindex="0" data-tip="ИПН ${money(r.ipn)}, ОПВ ${money(r.opv)}, ВОСМС ${money(r.vosms)}; работодатель: ОПВР ${money(r.opvr)}, СО ${money(r.so)}, ООСМС ${money(r.oosms)}">${money(r.withheld + r.employer)}</span></td><td data-label="На руки"><b>${money(r.net)}</b></td><td data-label="Статус">${ST[r.status]}</td>
          <td class="nowrap" data-label="">${r.status === 'accrued' ? `<button class="btn sm pri" data-pay="${r.id}">Выплатить</button> <button class="btn sm ghost" data-unacc="${r.id}" title="Удалить начисление" aria-label="Удалить начисление">✕</button>` : ''}</td></tr>`).join('')}
        </tbody></table></div><p class="muted small" style="margin-top:8px">Нажмите на сумму налогов, чтобы увидеть ИПН, ОПВ, ВОСМС и взносы работодателя. Выплата создаёт расходы «Зарплата» и «Налоги и взносы с ФОТ».</p>${GLOSSARY}`
        : '<div class="empty"><b>В ведомости никого нет</b>Добавьте сотрудников ниже.</div>'}</div>
      <div class="card"><div class="row between"><h2>Сотрудники</h2><button class="btn sm" id="addStaff">+ Сотрудник</button></div>
        ${sd.staff.map(s => `<div class="list-row"><div class="grow"><b>${esc(s.name)}</b> ${s.active ? '' : '<span class="badge b-cancelled">Не работает</span>'}<div class="muted small">${esc(s.position || '—')} · оклад ${money(s.salary)}${s.percent ? ` + ${s.percent}% ${s.percent_base === 'own' ? 'от своих заказов' : 'от выручки'}` : ''}</div></div><button class="btn sm" data-edit="${s.id}">Изменить</button></div>`).join('') || '<p class="muted">Пока никого</p>'}</div>`;
    view().onclick = async e => {
      const pay = e.target.closest('[data-pay]'), un = e.target.closest('[data-unacc]'), ed = e.target.closest('[data-edit]');
      if (e.target.closest('#addStaff')) staffModal(null, sd.users, load);
      if (ed) staffModal(sd.staff.find(s => s.id === ed.dataset.edit), sd.users, load);
      if (pay) { const r = d.rows.find(x => x.id === pay.dataset.pay); formModal({ title: `Выплата: ${r.name}`, submit: 'Выплатить', okMsg: 'Зарплата выплачена',
        body: `<p style="margin-bottom:12px">На руки <b>${money(r.net)}</b>, налоги и взносы <b>${money(r.withheld + r.employer)}</b>.</p><div class="grid2">${fld('day', 'Дата выплаты', `<input id="x-day" data-k="day" type="date" value="${S.today}">`)}${fld('account', 'Со счёта', `<select id="x-account" data-k="account">${optList(m.accounts, 'Расчётный счёт')}</select>`)}</div>`,
        onOk: async v => { await api('POST', `/fin/payroll/${r.id}/pay`, v); await load(); } }); }
      if (un) { busy(un, true); try { await api('DELETE', '/fin/payroll/' + un.dataset.unacc); toast('Начисление удалено', 'good'); await load(); } catch (x) { busy(un, false); toast(errMsg(x), 'bad'); } }
      if (e.target.closest('#accrue')) {
        const b = $('#accrue'); busy(b, true, 'Считаем…');
        const items = editable.map(r => ({ staff_id: r.staff_id, extra: $(`[data-sid="${r.staff_id}"][data-c="extra"]`)?.value || 0, penalty: $(`[data-sid="${r.staff_id}"][data-c="penalty"]`)?.value || 0, note: r.note || '' }));
        try { const res = await api('POST', '/fin/payroll/accrue', { month: d.month, items }); toast(`Начислено: ${res.accrued}`, 'good'); await load(); } catch (x) { busy(b, false); toast(errMsg(x), 'bad'); }
      }
    };
  };
  await load();
};

/* постоянные расходы */
function recurringModal(it, after) {
  const m = S.fin.meta, v = it || { name: '', category: 'Аренда', amount: '', pay_day: 5, account: 'Расчётный счёт', active: true };
  formModal({ title: it ? 'Постоянный платёж' : 'Новый постоянный платёж', submit: 'Сохранить', okMsg: 'Сохранено',
    body: `${fld('name', 'Название', `<input id="x-name" data-k="name" type="text" maxlength="80" value="${esc(v.name)}" placeholder="Аренда помещения">`)}<div class="grid2">${fld('category', 'Статья', `<select id="x-category" data-k="category">${optList(m.expense_cats, v.category)}</select>`)}
      ${fld('amount', 'Сумма в месяц, ₸', `<input id="x-amount" data-k="amount" type="number" min="1" inputmode="numeric" value="${v.amount}">`)}${fld('pay_day', 'День оплаты', `<input id="x-pay_day" data-k="pay_day" type="number" min="1" max="28" value="${v.pay_day}">`)}${fld('account', 'Счёт', `<select id="x-account" data-k="account">${optList(m.accounts, v.account)}</select>`)}</div>
      ${it ? `<label class="chk ${v.active ? 'on' : ''}" style="min-height:0"><input type="checkbox" data-k="active" ${v.active ? 'checked' : ''}><span>Действует</span></label>` : ''}`,
    onOk: async x => { await api(it ? 'PATCH' : 'POST', '/fin/recurring' + (it ? '/' + it.id : ''), x); await after(); } });
}
pages.fixed = async (_, my) => {
  await finMeta(); if (stale(my)) return;
  const load = async () => {
    const d = await api('GET', '/fin/recurring?month=' + curMonth()); if (stale(my)) return; S.fin.month = d.month;
    const pending = d.items.filter(i => i.active && !i.posted_id);
    view().innerHTML = pageHead('Постоянные расходы', `Аренда, коммунальные, связь — проводятся в расходы раз в месяц. В месяц: ${money(d.total)}`, monthNav(d.label, n => { S.fin.month = addMonth(curMonth(), n); load().catch(e => showError(e, route)); }) + '<button class="btn" id="addRec">+ Платёж</button>' + (pending.length ? `<button class="btn pri" id="postAll">Провести все (${pending.length})</button>` : '')) +
      (d.items.length ? `<div class="card" style="padding:4px 18px">${d.items.map(i => `<div class="list-row"><div class="grow"><b>${esc(i.name)}</b> ${!i.active ? '<span class="badge b-cancelled">Не действует</span>' : i.posted_id ? '<span class="badge b-ready">Проведён</span>' : '<span class="badge b-warn">Не проведён</span>'}<div class="muted small">${esc(i.category)} · ${i.pay_day} числа · ${esc(i.account)}</div></div>
        <b style="white-space:nowrap">${money(i.amount)}</b><div class="row">${i.active && !i.posted_id ? `<button class="btn sm pri" data-post="${i.id}">Провести</button>` : ''}<button class="btn sm" data-edit="${i.id}">Изменить</button></div></div>`).join('')}</div>`
        : '<div class="card empty"><b>Постоянных платежей нет</b>Добавьте аренду, коммунальные услуги, связь.</div>');
    view().onclick = async e => {
      const p = e.target.closest('[data-post]'), ed = e.target.closest('[data-edit]');
      if (e.target.closest('#addRec')) recurringModal(null, load);
      if (ed) recurringModal(d.items.find(i => i.id === ed.dataset.edit), load);
      if (p) { busy(p, true); try { await api('POST', `/fin/recurring/${p.dataset.post}/post`, { month: d.month }); toast('Проведено в расходы', 'good'); await load(); } catch (x) { busy(p, false); toast(errMsg(x), 'bad'); } }
      if (e.target.closest('#postAll')) { const b = $('#postAll'); busy(b, true); try { const r = await api('POST', '/fin/recurring/post-all', { month: d.month }); toast(`Проведено: ${r.posted} на ${money(r.amount)}`, 'good'); await load(); } catch (x) { busy(b, false); toast(errMsg(x), 'bad'); } }
    };
  };
  await load();
};

/* налоги */
/* Сокращения из налогового кодекса РК — владельцу студии без бухгалтера они непонятны */
const GLOSSARY = `<details class="gloss"><summary>Что значат ИПН, ОПВ, ВОСМС и другие сокращения</summary><dl class="kv small">
  <dt>ФОТ</dt><dd>фонд оплаты труда — все начисленные зарплаты</dd><dt>ИПН</dt><dd>индивидуальный подоходный налог, удерживается из зарплаты</dd>
  <dt>ОПВ</dt><dd>обязательные пенсионные взносы сотрудника, удерживаются из зарплаты</dd><dt>ВОСМС</dt><dd>взносы сотрудника на медицинское страхование</dd>
  <dt>ОПВР</dt><dd>пенсионные взносы за счёт работодателя</dd><dt>СО</dt><dd>социальные отчисления работодателя</dd>
  <dt>ООСМС</dt><dd>отчисления работодателя на медицинское страхование</dd><dt>МРП</dt><dd>месячный расчётный показатель — от него считаются вычеты и штрафы</dd>
  <dt>МЗП</dt><dd>минимальная заработная плата</dd></dl></details>`;
const SET_FIELDS = [['income_tax_rate', 'Ставка налога с дохода, %'], ['mrp', 'МРП, ₸'], ['mzp', 'МЗП, ₸'], ['ipn', 'ИПН, %'], ['opv', 'ОПВ, %'], ['vosms', 'ВОСМС, %'], ['deduction_mrp', 'Вычет по ИПН, МРП'], ['opvr', 'ОПВР, %'], ['so', 'СО, %'], ['oosms', 'ООСМС, %']];
pages.taxes = async (_, my) => {
  const m = await finMeta(); if (stale(my)) return;
  const f = S.fin;
  const load = async () => {
    const d = await api('GET', `/fin/taxes?period=${f.taxPeriod}&ref=${f.taxRef || S.today}`); if (stale(my)) return;
    const pt = d.payroll, st = d.settings;
    const kv = (k, v) => `<div class="pl"><span>${k}</span><span>${v}</span></div>`;
    view().innerHTML = pageHead('Налоги', esc(d.regime_ru), monthNav(d.label, n => { f.taxRef = n < 0 ? d.prev_ref : d.next_ref; load().catch(e => showError(e, route)); })) + `
      <div class="toolbar"><div class="chips" id="per">${[['month', 'Месяц'], ['quarter', 'Квартал'], ['half', 'Полугодие'], ['year', 'Год']].map(([k, l]) => `<button class="chip ${f.taxPeriod === k ? 'on' : ''}" data-p="${k}">${l}</button>`).join('')}</div></div>
      <div class="kpis">${kpi(d.regime === 'simplified' ? 'Доход (база)' : 'Прибыль (база)', money(d.base), `выручка ${money(d.revenue)}`)}${kpi(`Налог ${d.rate}%`, money(d.tax))}${kpi('Уплачено', money(d.paid))}${kpi('К уплате', money(d.due), '', d.due ? 'bad' : 'good')}</div>
      <div class="two"><div class="stack"><div class="card"><div class="row between"><h2>Налог с дохода</h2>${d.due ? '<button class="btn sm pri" id="payTax">Отметить уплату</button>' : ''}</div>
          ${kv('Режим', esc(d.regime_ru))}${kv('База за период', money(d.base))}${kv('Ставка', d.rate + '%')}${kv('Начислено', money(d.tax))}${kv('Уплачено', money(d.paid))}<div class="pl sum total"><span>Осталось уплатить</span><b>${money(d.due)}</b></div></div>
        <div class="card"><h2>С зарплаты за период</h2>${kv('Фонд оплаты труда', money(pt.gross))}${kv('ИПН', money(pt.ipn))}${kv('ОПВ', money(pt.opv))}${kv('ВОСМС', money(pt.vosms))}${kv('ОПВР (работодатель)', money(pt.opvr))}${kv('СО (работодатель)', money(pt.so))}${kv('ООСМС (работодатель)', money(pt.oosms))}
          <div class="pl sum total"><span>Всего</span><b>${money(pt.total)}</b></div><p class="muted small" style="margin-top:8px">Уплачено при выплате зарплаты: ${money(pt.paid)}</p></div>
        ${GLOSSARY.replace('class="gloss"', 'class="gloss card"')}<div class="card"><h2>Сроки</h2><ul class="deadl">${d.deadlines.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div></div>
        <div class="card"><h2>Ставки и показатели</h2><p class="muted small" style="margin-bottom:12px">По умолчанию — ориентир на 2026 год. Сверьте с бухгалтером: ставку упрощёнки может менять местный маслихат.</p>
          ${S.tenant.is_demo ? '<p class="muted small" style="margin-bottom:12px">В общей демо-студии это закрыто: изменения увидели бы все тестировщики. Зарегистрируйте свою студию на странице входа — это бесплатно.</p>' : ''}<form id="sf" novalidate><fieldset ${S.tenant.is_demo ? 'disabled' : ''} style="border:0;padding:0;margin:0">${fld('regime', 'Режим налогообложения', `<select id="x-regime" name="regime">${Object.entries(m.regimes).map(([k, l]) => `<option value="${k}" ${st.regime === k ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`)}
          <div class="grid2">${SET_FIELDS.map(([k, l]) => fld(k, l, `<input id="x-${k}" name="${k}" type="number" step="any" min="0" value="${st[k]}">`, `по умолчанию ${m.defaults[k]}`)).join('')}</div>
          <div class="row wrap"><button class="btn pri" type="submit">Сохранить ставки</button><button class="btn ghost" type="button" id="reset">Вернуть по умолчанию</button></div></fieldset></form></div></div>`;
    $('#per').onclick = e => { const b = e.target.closest('[data-p]'); if (b) { f.taxPeriod = b.dataset.p; load().catch(x => toast(errMsg(x), 'bad')); } };
    const save = async body => { const r = await api('PATCH', '/fin/settings', body); S.fin.meta.settings = r.settings; toast('Ставки сохранены', 'good'); await load(); };
    $('#sf').onsubmit = async e => { e.preventDefault(); fieldErrors($('#sf'), {}); const b = $('button[type=submit]', e.target); busy(b, true); try { await save(Object.fromEntries(new FormData(e.target))); } catch (x) { busy(b, false); if (x.fields) fieldErrors($('#sf'), x.fields); toast(errMsg(x), 'bad'); } };
    $('#reset').onclick = () => save(m.defaults).catch(x => toast(errMsg(x), 'bad'));
    $('#payTax')?.addEventListener('click', (_, idem = newId()) => formModal({ // idem — один на окно: повторное нажатие не запишет уплату дважды
      title: `Уплата налога: ${d.label.toLowerCase()}`, submit: 'Сохранить', okMsg: 'Уплата отмечена, расход добавлен',
      body: `<div class="grid2">${fld('amount', 'Сумма, ₸', `<input id="x-amount" data-k="amount" type="number" min="1" value="${d.due}">`)}${fld('day', 'Дата', `<input id="x-day" data-k="day" type="date" value="${S.today}">`)}</div>${fld('account', 'Со счёта', `<select id="x-account" data-k="account">${optList(m.accounts, 'Расчётный счёт')}</select>`)}`,
      onOk: async v => { await api('POST', '/fin/taxes/pay', { period: f.taxPeriod, ref: d.start, ...v, idem }); await load(); } }));
  };
  await load();
};

/* отчёты */
pages.reports = async (_, my) => {
  const load = async () => {
    const year = S.fin.year || +S.today.slice(0, 4);
    const d = await api('GET', '/fin/report?year=' + year); if (stale(my)) return;
    const t = d.total, MS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
    const COLS = [['orders', 'Заказы', false], ['revenue', 'Выручка'], ['other_income', 'Прочие доходы'], ['purchases', 'Закуп'], ['payroll', 'ФОТ'], ['taxes', 'Налоги'], ['other_expenses', 'Прочие'], ['expenses', 'Все расходы'], ['profit', 'Прибыль'], ['margin', 'Маржа']];
    const cell = (r, k, isMoney) => k === 'margin' ? `${r.margin}%` : isMoney === false ? r[k] : k === 'profit' ? `<span class="${r.profit < 0 ? 'neg' : ''}">${signMoney(r.profit)}</span>` : money(r[k]);
    view().innerHTML = pageHead('Отчёты', 'Прибыль и убытки по месяцам', monthNav(`${year} год`, n => { S.fin.year = year + n; load().catch(e => showError(e, route)); }) + '<button class="btn" id="csvPl">P&L в CSV</button><button class="btn" id="csvOps">Операции за год</button>') + `
      <div class="kpis">${kpi('Выручка за год', money(t.revenue), `${t.orders} заказов`)}${kpi('Расходы', money(t.expenses))}${kpi('Чистая прибыль', signMoney(t.profit), `маржа ${t.margin}%`, t.profit < 0 ? 'bad' : t.profit > 0 ? 'good' : '')}${kpi('Изъято владельцем', money(t.owner_out))}</div>
      <div class="card" style="margin-bottom:18px"><div class="row between"><h2>Чистая прибыль по месяцам</h2><span class="muted small">зелёный — прибыль, красный — убыток</span></div>${vbars(d.months.map((r, i) => ({ label: r.label, short: MS[i], value: r.profit, muted: r.future, tip: `${r.label}: прибыль ${signMoney(r.profit)} · выручка ${money(r.revenue)} · расходы ${money(r.expenses)}` })), { signed: true })}</div>
      <div class="card" style="margin-bottom:18px"><h2>Отчёт о прибыли и убытках</h2><div class="tbl-wrap"><table class="tbl num resp"><thead><tr><th>Месяц</th>${COLS.map(c => `<th>${c[1]}</th>`).join('')}</tr></thead>
        <tbody>${d.months.filter(r => r.orders || r.revenue || r.expenses || r.other_income || r.month === S.today.slice(0, 7)).map(r => `<tr><td data-label="Месяц"><b>${esc(r.label)}</b></td>${COLS.map(([k, l, mm]) => `<td data-label="${l}">${cell(r, k, mm)}</td>`).join('')}</tr>`).join('')}</tbody>
        <tfoot><tr><td data-label="Год"><b>Итого</b></td>${COLS.map(([k, l, mm]) => `<td data-label="${l}">${cell(t, k, mm)}</td>`).join('')}</tr></tfoot></table></div></div>
      <div class="two"><div class="card"><h2>Выручка по каналам за год</h2>${hbars(d.channels.map(c => ({ label: `${c.channel} · ${c.orders} зак.`, value: c.revenue })), t.revenue)}</div>
        <div class="card"><h2>Расходы по статьям за год</h2>${hbars(t.by_category.map(c => ({ label: c.category, value: c.amount })), t.expenses)}</div></div>`;
    $('#csvPl').onclick = () => downloadCsv(`pnl-${year}.csv`, [['Месяц', ...COLS.map(c => c[1])], ...[...d.months, { ...t, label: 'Итого' }].map(r => [r.label, ...COLS.map(([k]) => r[k])])]);
    $('#csvOps').onclick = async () => { try { const x = await api('GET', `/fin/export?from=${year}-01-01&to=${year}-12-31`); downloadCsv(`operacii-${year}.csv`, [['Дата', 'Тип', 'Статья', 'Сумма', 'Счёт', 'Комментарий', 'Кто внёс'], ...x.entries.map(e => [e.day, e.kind === 'income' ? 'Доход' : 'Расход', e.category, e.kind === 'income' ? e.amount : -e.amount, e.account, e.note, e.actor_name])]); } catch (e) { toast(errMsg(e), 'bad'); } };
  };
  await load();
};

/* всплывающие подсказки для графиков (мышь и клавиатура) */
(() => {
  let tip;
  const show = el => { if (!tip) { tip = document.createElement('div'); tip.className = 'tip'; tip.setAttribute('role', 'tooltip'); document.body.appendChild(tip); }
    tip.textContent = el.dataset.tip; tip.hidden = false; const r = el.getBoundingClientRect(), w = tip.offsetWidth;
    tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px'; tip.style.top = (r.top + scrollY - tip.offsetHeight - 8) + 'px'; };
  const hide = () => { if (tip) tip.hidden = true; };
  document.addEventListener('mouseover', e => { const el = e.target.closest('[data-tip]'); el ? show(el) : hide(); });
  document.addEventListener('focusin', e => { const el = e.target.closest('[data-tip]'); el ? show(el) : hide(); });
  window.addEventListener('scroll', hide, { passive: true });
  window.addEventListener('hashchange', hide);
})();

/* ---------- запуск ---------- */
(async function boot() {
  await I18N.ready;  // словарь языка — до первого экрана
  const fail = e => { $('#app').innerHTML = `<div class="boot"><div class="errbox"><b>${esc(errMsg(e))}</b><div style="margin-top:12px"><button class="btn pri" id="retry">Повторить</button></div></div></div>`; $('#retry').onclick = () => { $('#app').innerHTML = '<div class="boot"><div class="spinner"></div></div>'; boot(); }; };
  try { S.cfg = await api('GET', '/config'); S.today = S.cfg.today; } catch (e) { return fail(e); }
  const t = store.get('crm_token');
  if (t) {
    S.token = t;
    try { const me = await api('GET', '/me'); S.user = me.user; S.tenant = me.tenant; }
    catch (e) { if (e.status === 0) return fail(e); S.token = null; store.set('crm_token', null); }
  }
  if (!location.hash || location.hash === '#') history.replaceState(null, '', '#' + (S.token ? home() : 'login'));
  route();
})();
