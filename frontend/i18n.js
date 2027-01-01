/* Языки интерфейса: русский (исходный), казахский, английский.
   Код приложения пишет текст по-русски; этот слой переводит готовую страницу по словарю frontend/i18n/<язык>.js:
   текстовые узлы и атрибуты placeholder/title/aria-label/alt/data-label/data-tip, в том числе всё, что появилось позже (MutationObserver).
   Данные (статусы оплаты, каналы, категории в базе) остаются русскими — переводится только то, что видно на экране,
   поэтому проверки в коде не зависят от языка. Не переводятся textarea, поля ввода и всё внутри [translate="no"].
   Ключ словаря — русский текст; {} — вставка (число, имя, дата), её значение подставляется как есть или со своим переводом;
   {1}, {2} — вставки по номеру, если в переводе другой порядок слов. Словари собирает scripts/i18n_extract.py. */
const I18N = (() => {
  const LANGS = { ru: 'Русский', kk: 'Қазақша', en: 'English' };
  // не во всех браузерах есть казахские названия месяцев (вместо них «M01»): тогда даты — по-русски, их переводит словарь
  const kkOk = (() => { try { return /[а-яәғқңөұүһі]/i.test(new Date(Date.UTC(2026, 0, 5)).toLocaleDateString('kk-KZ', { month: 'long', timeZone: 'UTC' })); } catch { return false; } })();
  const LOCALES = { ru: 'ru-RU', kk: kkOk ? 'kk-KZ' : 'ru-RU', en: 'en-GB' };
  const CYR = /[А-Яа-яЁё]/;
  const get = k => { try { return localStorage.getItem(k); } catch { return null; } };
  const put = (k, v) => { try { localStorage.setItem(k, v); } catch { /* приватный режим */ } };
  // по умолчанию — русский; казахский, если он выбран языком браузера; английский — только по выбору
  const saved = get('lang');
  const lang = LANGS[saved] ? saved : (navigator.language || '').toLowerCase().startsWith('kk') ? 'kk' : 'ru';
  const debug = get('i18n_debug') === '1';
  const exact = new Map(), byHead = new Map(), cache = new Map(), missing = new Set(), outs = new Set();
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt', 'data-label', 'data-tip'];  // data-label — подписи ячеек таблиц на телефоне, data-tip — подсказки графиков
  const EDGE = /^([\s«"(·—–:;,.!?…-]*)([\s\S]*?)([\s»")·—–:;,.!?…-]*)$/;
  const SEP = /( · | — |: |; )/;
  const NUM = '[−+-]?\\d[\\d\\u00a0\\u202f ]*(?:[.,]\\d+)?';
  const NUMWORD = new RegExp(`^(${NUM})\\s+([\\s\\S]+)$`), WORDNUM = new RegExp(`^([\\s\\S]+?)\\s+(${NUM}\\s*[₸%]?)$`);

  function compile(dict) {
    for (const [k, v] of Object.entries(dict)) {
      if (!v) continue;
      if (!k.includes('{}')) { exact.set(k, v); continue; }
      const src = '^' + k.split('{}').map(p => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('([\\s\\S]*?)') + (k.endsWith('{}') ? '$' : /[\p{L}\d]$/u.test(k) ? '(?:(\\s+)([\\s\\S]+))?$' : '(?:(\\s*)([\\s\\S]+))?$');
      const head = k.startsWith('{}') ? '*' : k.slice(0, 2).toLowerCase();  // «*» — шаблоны, которые начинаются со вставки
      if (!byHead.has(head)) byHead.set(head, []);
      byHead.get(head).push({ re: new RegExp(src), v, len: k.length, tail: !k.endsWith('{}') });
    }
    for (const list of byHead.values()) list.sort((a, b) => b.len - a.len);  // сначала длинные (точные) шаблоны
  }
  function fill(v, caps, d) {
    let i = 0;
    return v.replace(/\{(\d?)\}/g, (_, n) => { const c = caps[n ? +n - 1 : i++]; return c == null ? '' : tr(c, d + 1); });
  }
  function core(body, d) {
    const x = exact.get(body); if (x !== undefined) return x;
    for (const p of [...(byHead.get(body.slice(0, 2).toLowerCase()) || []), ...(byHead.get('*') || [])]) {
      const m = body.match(p.re); if (!m) continue;
      const tail = p.tail ? m.pop() : null, sep = p.tail ? m.pop() : '', out = fill(p.v, m.slice(1), d);
      return tail == null ? out : out + (sep || '') + tr(tail, d + 1);
    }
    const lead = body.match(/^([\s·—–:;,.-]+)([\s\S]+)$/);
    if (lead) { const t = tr(lead[2], d + 1); if (t !== lead[2]) return lead[1] + t; }
    const e = body.match(EDGE);
    if (e && (e[1] || e[3]) && e[2]) { const t = tr(e[2], d + 1); if (t !== e[2]) return e[1] + t + e[3]; }
    if (SEP.test(body)) { const parts = body.split(SEP); const t = parts.map((p, i) => i % 2 ? p : tr(p, d + 1)); if (t.some((p, i) => p !== parts[i])) return t.join(''); }
    // начало строки — ключ словаря (от двух слов или с «№»/«:» на конце), дальше — имя, число или другой ключ
    const ws = body.split(' ');
    for (let i = Math.min(ws.length - 1, 8); i >= 1; i--) {
      const head = ws.slice(0, i).join(' '), v = exact.get(head);
      if (v && (i >= 2 || /[№:]$/.test(head))) return v + ' ' + tr(ws.slice(i).join(' '), d + 1);
    }
    const nm = body.match(/^([\s\S]*?№)(\d[\s\S]*)$/);
    if (nm && exact.get(nm[1])) return exact.get(nm[1]) + tr(nm[2], d + 1);
    const n = body.match(NUMWORD);
    if (n) { const t = tr(n[2], d + 1); if (t !== n[2]) return n[1] + ' ' + t; }
    const w = body.match(WORDNUM);
    if (w) { const t = tr(w[1], d + 1); if (t !== w[1]) return t + ' ' + w[2]; }
    // короткие связки из чисел и словарных слов: «1 ч 4 мин», «3 зак.»
    const toks = body.split(' ');
    if (toks.length > 1 && toks.length <= 6) {
      const t = toks.map(x => /^[\d.,:−+-]+$/.test(x) || !CYR.test(x) ? x : exact.get(x));
      if (t.every(x => x !== undefined)) return t.join(' ');
    }
    return body;
  }
  function tr(s, d = 0) {
    if (lang === 'ru' || !s || d > 5 || !CYR.test(s)) return s;
    let c = cache.get(s); if (c !== undefined) return c;
    const m = s.match(/^(\s*)([\s\S]*?)(\s*)$/), body = m[2].replace(/\s+/g, ' ');
    const out = core(body, d);
    c = out === body ? s : m[1] + out + m[3];
    if (cache.size > 30000) cache.clear();
    cache.set(s, c);
    if (debug && c !== s) { outs.add(c.trim()); if (lang === 'en' && CYR.test(c)) missing.add('≈ ' + c.trim()); }  // частичный перевод
    return c;
  }
  const skip = el => !el || !!el.closest('script,style,noscript,textarea,[translate="no"]');
  function text(n) {
    if (skip(n.parentElement)) return;
    const v = n.nodeValue, t = tr(v);
    if (t !== v) {
      // пункт списка без value отправляет свой текст: сохраняем русское значение, чтобы в базу не ушёл перевод
      const o = n.parentElement; if (o.tagName === 'OPTION' && !o.hasAttribute('value')) o.setAttribute('value', o.textContent);
      n.nodeValue = t;
    } else if (debug && CYR.test(v) && !outs.has(v.trim())) missing.add(v.trim());
  }
  function attr(el, a) {
    const v = el.getAttribute(a); if (!v || !el.isConnected || el.closest('[translate="no"]')) return;
    const t = tr(v); if (t !== v) el.setAttribute(a, t); else if (debug && CYR.test(v) && !outs.has(v.trim())) missing.add(v.trim());
  }
  function walk(root) {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1) return;
    const els = [root, ...root.querySelectorAll(ATTRS.map(a => `[${a}]`).join(','))];
    for (const el of els) for (const a of ATTRS) if (el.hasAttribute?.(a)) attr(el, a);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) text(n);
  }
  function start() {
    document.documentElement.lang = lang;
    if (lang === 'ru') return;
    walk(document.documentElement);
    new MutationObserver(ms => {
      for (const m of ms) {
        if (m.type === 'childList') m.addedNodes.forEach(walk);
        else if (m.type === 'characterData') text(m.target);
        else attr(m.target, m.attributeName);
      }
    }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  // словарь грузится до запуска приложения; без словаря (ошибка сети) остаётся русский
  const ready = lang === 'ru' ? Promise.resolve() : new Promise(res => {
    const s = document.createElement('script');
    s.src = `/i18n/${lang}.js?v=1`;
    s.onload = () => { try { compile(window.I18N_DICT || {}); } catch { /* битый словарь — русский */ } start(); res(); };
    s.onerror = () => { start(); res(); };
    document.head.appendChild(s);
  });
  function set(l) { if (!LANGS[l] || l === lang) return; put('lang', l); location.reload(); }
  // выпадающий список языков: названия на своём языке, не переводятся
  const picker = (id, cls = '') => `<select id="${id}" class="lang-pick ${cls}" translate="no" aria-label="Язык · Тіл · Language">${Object.entries(LANGS).map(([k, v]) => `<option value="${k}" ${k === lang ? 'selected' : ''}>${v}</option>`).join('')}</select>`;
  return { lang, locale: LOCALES[lang], ready, tr, set, picker, missing: () => [...missing].sort() };
})();
