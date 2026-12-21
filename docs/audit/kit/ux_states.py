"""Состояния: пустая студия, ошибка сети, медленная сеть, клавиатура и модальные окна."""
import json, time, pathlib, random
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
SHOTS = pathlib.Path("/home/user/lotos/docs/audit/screenshots")
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
out = {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    # 1. Новая пустая студия (только локальная база стенда)
    page.goto(BASE + "/#login"); page.wait_for_selector("#to-reg"); page.click("#to-reg")
    page.fill("#r-studio", "Пустая студия"); page.fill("#r-name", "Владелец")
    page.fill("#r-email", f"empty{random.randint(1000,99999)}@example.test"); page.fill("#r-pw", "password123")
    t0 = time.time(); page.click("button[type=submit]")
    page.wait_for_function("!!localStorage.getItem('crm_token')"); page.wait_for_timeout(1200)
    out["register_ms"] = round((time.time() - t0) * 1000)
    out["first_route"] = page.evaluate("location.hash")
    page.screenshot(path=str(SHOTS / "30-empty-first-screen-390.jpg"), type="jpeg", quality=72)
    for r, n in [("board", "31-empty-board"), ("stock", "32-empty-stock"), ("clients", "33-empty-clients")]:
        page.goto(BASE + "/#" + r); page.wait_for_timeout(900)
        out[n] = page.inner_text("#view")[:300]
        page.screenshot(path=str(SHOTS / f"{n}-390.jpg"), type="jpeg", quality=72)
    page.goto(BASE + "/#fin"); page.wait_for_timeout(1200)
    out["empty_fin"] = page.inner_text("#view")[:500]
    out["empty_fin_profit_color"] = page.evaluate("""() => { const k=[...document.querySelectorAll('.kpi')].map(k=>({t:k.innerText.replace(/\\n/g,' | ').slice(0,60), cls:k.className, color:getComputedStyle(k.querySelector('.kv2')||k).color})); return k; }""")
    page.screenshot(path=str(SHOTS / "34-empty-fin-390.jpg"), type="jpeg", quality=72)
    # 2. Ошибка сети: сервер недоступен
    page.goto(BASE + "/#board"); page.wait_for_timeout(800)
    page.route("**/api/**", lambda r: r.abort())
    page.goto(BASE + "/#stock"); page.wait_for_timeout(13500)
    out["offline_banner_visible"] = page.evaluate("!document.getElementById('offline').hidden")
    out["offline_view"] = page.inner_text("#view")[:200]
    page.screenshot(path=str(SHOTS / "35-offline-390.jpg"), type="jpeg", quality=72)
    page.unroute("**/api/**")
    # 3. Медленная сеть (Slow 3G): время до появления данных
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 400, "downloadThroughput": 50000, "uploadThroughput": 50000})
    t0 = time.time(); page.goto(BASE + "/#board", wait_until="commit")
    page.wait_for_timeout(1500)
    out["slow_skeleton_seen"] = page.evaluate("!!document.querySelector('.skel, .spinner, .boot')")
    page.screenshot(path=str(SHOTS / "36-slow-network-loading-390.jpg"), type="jpeg", quality=72)
    page.wait_for_function("!document.querySelector('.skel, .boot')", timeout=60000)
    out["slow_board_ready_ms"] = round((time.time() - t0) * 1000)
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    ctx.close()

    # 4. Клавиатура на компьютере: демо-менеджер
    ctx = b.new_context(viewport={"width": 1366, "height": 860})
    page = ctx.new_page()
    page.goto(BASE + "/#login"); page.wait_for_selector("#d-manager"); page.click("#d-manager")
    page.wait_for_function("!!localStorage.getItem('crm_token')"); page.wait_for_timeout(1200)
    page.goto(BASE + "/#stock"); page.wait_for_timeout(1000)
    # первая кнопка «Списать» → модальное окно
    btn = page.locator("button:has-text('Списать')").first
    btn.focus(); page.keyboard.press("Enter"); page.wait_for_timeout(400)
    out["modal_open"] = page.evaluate("!!document.querySelector('.modal')")
    out["modal_focus"] = page.evaluate("document.activeElement.outerHTML.slice(0,80)")
    # Tab 15 раз: остаётся ли фокус в окне
    escaped = 0
    for _ in range(15):
        page.keyboard.press("Tab")
        if not page.evaluate("!!document.activeElement.closest('.modal')"):
            escaped += 1
    out["modal_tab_escapes_of_15"] = escaped
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    out["modal_closed_by_esc"] = page.evaluate("!document.querySelector('.modal')")
    out["focus_after_close"] = page.evaluate("document.activeElement.tagName + ' ' + (document.activeElement.innerText||'').slice(0,20)")
    # видимость фокуса
    page.goto(BASE + "/#board"); page.wait_for_timeout(900)
    page.keyboard.press("Tab"); page.keyboard.press("Tab")
    out["focus_outline"] = page.evaluate("getComputedStyle(document.activeElement).outlineStyle + ' ' + getComputedStyle(document.activeElement).outlineColor + ' on ' + document.activeElement.tagName + ' ' + (document.activeElement.innerText||'').slice(0,20)")
    out["skip_link"] = page.evaluate("!!document.querySelector('a[href=\"#main\"], .skip')")
    # подсказка «наведите» в финансах
    ctx.close()
    ctx = b.new_context(viewport={"width": 1366, "height": 860})
    page = ctx.new_page()
    page.goto(BASE + "/#login"); page.wait_for_selector("#d-director"); page.click("#d-director")
    page.wait_for_function("!!localStorage.getItem('crm_token')"); page.wait_for_timeout(1500)
    page.goto(BASE + "/#fin"); page.wait_for_timeout(1200)
    out["hover_hint"] = page.evaluate("document.body.innerText.includes('наведите')")
    out["bars_have_title_only"] = page.evaluate("[...document.querySelectorAll('.vbars [title], .vbars *')].slice(0,3).map(e=>e.outerHTML.slice(0,120))")
    page.goto(BASE + "/#payroll"); page.wait_for_timeout(1200)
    page.screenshot(path=str(SHOTS / "12-payroll-1366.jpg"), type="jpeg", quality=72)
    out["jargon_payroll"] = [w for w in ["ОПВ", "ВОСМС", "ОПВР", "ООСМС", "ИПН", "СО", "ФОТ", "gross", "Gross"] if w in page.inner_text("#view")]
    page.goto(BASE + "/#fin"); page.wait_for_timeout(1000)
    out["jargon_fin"] = [w for w in ["P&L", "Валовая", "ФОТ", "МРП", "МЗП", "маржа", "EBITDA"] if w in page.inner_text("#view")]
    page.goto(BASE + "/#taxes"); page.wait_for_timeout(1000)
    out["jargon_taxes"] = [w for w in ["ОПВ", "ВОСМС", "ОПВР", "ООСМС", "МРП", "МЗП", "910", "ИПН", "СО"] if w in page.inner_text("#view")]
    b.close()

print(json.dumps(out, ensure_ascii=False, indent=1))
