"""UX-аудит Лотос CRM на локальном стенде: скриншоты, замеры, axe-core.
Запуск: python3 audit.py  (стенд на 127.0.0.1:8765)"""
import json, os, time, sys, pathlib
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
SHOTS = pathlib.Path("/home/user/lotos/docs/audit/screenshots")
SHOTS.mkdir(parents=True, exist_ok=True)
AXE = pathlib.Path(os.environ.get("AXE_JS", "axe.min.js")).read_text()  # npm pack axe-core@4
OUT = pathlib.Path("ux_results.json")
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"

MEASURE = r"""() => {
  const vw = innerWidth, r = [];
  const sw = document.documentElement.scrollWidth;
  const vis = el => { const b = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return b.width > 0 && b.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const small = [];
  for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, [role=button], .chip, summary')) {
    if (!vis(el)) continue;
    if (el.closest('.side')) continue;
    const b = el.getBoundingClientRect();
    if (el.matches('input[type=checkbox],input[type=radio]') && el.closest('label')) continue;
    if (b.height < 44 || b.width < 44) small.push({t: (el.innerText || el.getAttribute('aria-label') || el.placeholder || el.tagName).trim().slice(0, 30), w: Math.round(b.width), h: Math.round(b.height)});
  }
  const unlabeled = [];
  for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea')) {
    if (!vis(el)) continue;
    const ok = (el.id && document.querySelector(`label[for="${el.id}"]`)) || el.closest('label') || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby');
    if (!ok) unlabeled.push(el.id || el.name || el.placeholder || el.className);
  }
  const noname = [];
  for (const el of document.querySelectorAll('button, a[href]')) {
    if (!vis(el)) continue;
    if (!(el.innerText.trim() || el.getAttribute('aria-label') || el.title)) noname.push(el.outerHTML.slice(0, 80));
  }
  const heads = [...document.querySelectorAll('h1,h2,h3')].filter(vis).map(h => h.tagName + ':' + h.innerText.trim().slice(0, 30));
  const tables = [...document.querySelectorAll('table')].filter(vis).map(t => ({w: Math.round(t.scrollWidth), box: Math.round(t.parentElement.getBoundingClientRect().width)}));
  // где главная кнопка
  const pri = [...document.querySelectorAll('.btn.pri')].filter(vis).map(b => ({t: b.innerText.trim().slice(0, 30), y: Math.round(b.getBoundingClientRect().top + scrollY), screens: +((b.getBoundingClientRect().top + scrollY) / innerHeight).toFixed(2)}));
  const fonts = {}; for (const el of document.querySelectorAll('#app *')) { if (!vis(el) || !el.childNodes.length || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue; const f = getComputedStyle(el).fontSize; fonts[f] = (fonts[f] || 0) + 1; }
  return {vw, sw, overflow: sw > vw, pageH: document.documentElement.scrollHeight, small, unlabeled, noname, heads, tables, pri, fonts};
}"""


def run_axe(page):
    page.evaluate(AXE)
    res = page.evaluate("""async () => { const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa','wcag22aa']}});
      return r.violations.map(v => ({id: v.id, impact: v.impact, n: v.nodes.length, help: v.help, sample: v.nodes.slice(0, 3).map(n => n.target.join(' ') + ' | ' + (n.any[0]?.message || '').slice(0, 120))})); }""")
    return res


def login(page, role):
    page.evaluate("localStorage.clear()")
    page.goto(BASE + "/?r=" + role + "#login")
    page.wait_for_selector(f"#d-{role}", timeout=20000)
    page.click(f"#d-{role}")
    page.wait_for_function("!!localStorage.getItem('crm_token')", timeout=60000)
    page.wait_for_timeout(1200)


def api(page, path):
    return page.evaluate("""async p => { const r = await fetch('/api' + p, {headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token')}}); return r.json(); }""", path)


def visit(page, route, name, results, vp, axe=False, full=False):
    page.goto(BASE + "/#" + route)
    page.wait_for_timeout(900)
    try:
        page.wait_for_selector(".skel", state="detached", timeout=5000)
    except Exception:
        pass
    m = page.evaluate(MEASURE)
    if axe:
        m["axe"] = run_axe(page)
    fn = f"{name}-{vp}.jpg"
    page.screenshot(path=str(SHOTS / fn), type="jpeg", quality=72, full_page=full)
    m["shot"] = fn
    results[f"{name}@{vp}"] = m
    print(name, vp, "overflow" if m["overflow"] else "", "small", len(m["small"]), "axe", len(m.get("axe", [])), file=sys.stderr)


def main():
    results = {}
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        for vp, ctxargs in [("390", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)),
                            ("1366", dict(viewport={"width": 1366, "height": 860}, device_scale_factor=1))]:
            ctx = b.new_context(**ctxargs)
            page = ctx.new_page()
            page.on("console", lambda msg: msg.type == "error" and errors.append(msg.text))
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(BASE + "/#login"); page.evaluate("localStorage.clear()"); page.goto(BASE + "/#login"); page.wait_for_timeout(800)
            visit(page, "login", "01-login", results, vp, axe=True)
            # директор
            login(page, "director")
            for r, n in [("fin", "10-fin"), ("money", "11-money"), ("payroll", "12-payroll"), ("fixed", "13-fixed"), ("taxes", "14-taxes"), ("reports", "15-reports"), ("more", "16-more-director")]:
                visit(page, r, n, results, vp, axe=(vp == "390" or n in ("10-fin", "12-payroll")), full=(n in ("12-payroll", "10-fin") and vp == "390"))
            # менеджер
            login(page, "manager")
            orders = api(page, "/orders?date=" + time.strftime("%Y-%m-%d"))
            ol = orders.get("orders") or []
            clients = api(page, "/clients").get("clients") or []
            visit(page, "board", "02-board", results, vp, axe=True)
            visit(page, "new", "03-new", results, vp, axe=True, full=(vp == "390"))
            if ol:
                visit(page, "order/" + ol[0]["id"], "04-order", results, vp, axe=True, full=(vp == "390"))
            visit(page, "clients", "05-clients", results, vp, axe=(vp == "390"))
            if clients:
                visit(page, "client/" + clients[0]["id"], "06-client", results, vp, axe=(vp == "390"))
            visit(page, "stock", "07-stock", results, vp, axe=True)
            visit(page, "log", "08-log", results, vp)
            visit(page, "team", "09-team", results, vp, axe=(vp == "390"))
            # флорист
            login(page, "florist")
            visit(page, "assembly", "20-assembly", results, vp, axe=True)
            fo = api(page, "/orders?date=" + time.strftime("%Y-%m-%d")).get("orders") or []
            fo = [o for o in fo if o.get("status") == "assembling"]
            if fo:
                visit(page, "work/" + fo[0]["id"], "21-work", results, vp, axe=True, full=(vp == "390"))
            ctx.close()
        b.close()
    results["_console_errors"] = errors
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1))


main()
