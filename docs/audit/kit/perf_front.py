"""Фронтенд на ЛОКАЛЬНОМ стенде: телефон, «быстрый 4G» + замедление CPU ×4; время до данных, запросы, байты, DOM, длинные задачи."""
import json, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
LONGTASKS = "window.__lt=[];new PerformanceObserver(l=>{for(const e of l.getEntries())window.__lt.push(Math.round(e.duration))}).observe({type:'longtask',buffered:true});"
out = {}


def measure(page, name, nav, ready_sel):
    reqs = []
    page.on("requestfinished", lambda r: reqs.append(r))
    t0 = time.perf_counter()
    nav()
    page.wait_for_selector(ready_sel, timeout=60000)
    t_ready = (time.perf_counter() - t0) * 1000
    page.wait_for_timeout(500)
    sizes = 0
    for r in reqs:
        try:
            s = r.sizes(); sizes += s["responseBodySize"] + s["responseHeadersSize"]
        except Exception:
            pass
    nt = page.evaluate("(()=>{const n=performance.getEntriesByType('navigation')[0];return n?{dcl:Math.round(n.domContentLoadedEventEnd),load:Math.round(n.loadEventEnd)}:null})()")
    out[name] = {"ready_ms": round(t_ready), "requests": len(reqs), "api_requests": sum(1 for r in reqs if "/api/" in r.url),
                 "transfer_kb": round(sizes / 1024, 1), "dom_nodes": page.evaluate("document.getElementsByTagName('*').length"),
                 "longtasks_ms": page.evaluate("window.__lt||[]"), "nav": nt}
    page.remove_listener("requestfinished", lambda r: None)
    print(name, out[name], flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    for label, email, role in (("demo", None, "manager"), ("100k", "t100k@example.test", "director")):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        ctx.add_init_script(LONGTASKS)
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 1.6 * 1024 * 1024 / 8, "uploadThroughput": 750 * 1024 / 8})
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
        # 1. холодная загрузка страницы входа
        measure(page, f"{label}: вход (холодно)", lambda: page.goto(BASE + "/#login"), "#l-email")
        # 2. вход и первый экран
        if email:
            page.fill("#l-email", email); page.fill("#l-pw", "Passw0rd!x")
            measure(page, f"{label}: вход → первый экран", lambda: page.click("button[type=submit]"), "#view .kpi, #view .col")
        else:
            measure(page, f"{label}: демо-вход → доска", lambda: page.click("#d-manager"), "#view .col")
        # 3. повторная загрузка (кэш)
        measure(page, f"{label}: перезагрузка доски (кэш)", lambda: page.goto(BASE + "/?r=1#board"), "#view .col")
        # 4. доска «Все даты» — самый тяжёлый список
        def all_dates():
            page.click("button.chip[data-d='all'], .chips button:has-text('Все даты')")
        measure(page, f"{label}: доска «Все даты»", all_dates, "#view .col")
        out[f"{label}: доска «Все даты»"]["cards"] = page.evaluate("document.querySelectorAll('#view .card-o, #view .ocard, #view a.o').length")
        # 5. стоимость перерисовки при опросе: вызываем текущую функцию опроса и меряем
        t = page.evaluate("""async () => { if (!window.S || !S.pollFn) return null; const t0 = performance.now(); await S.pollFn(); return Math.round(performance.now() - t0); }""")
        out[f"{label}: один цикл опроса, мс"] = t
        if label == "100k":
            measure(page, f"{label}: финансы → отчёты", lambda: page.goto(BASE + "/#reports"), "#view table")
            measure(page, f"{label}: клиенты", lambda: page.goto(BASE + "/#clients"), "#view .list-row, #view .card")
        ctx.close()
    b.close()
json.dump(out, open("perf_front.json", "w"), ensure_ascii=False, indent=1)
