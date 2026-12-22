import os
import sys, time
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/smoke1") + "/"
os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1366, "height": 850})
    pg = ctx.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(("console", m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("requestfailed", lambda r: errs.append(("reqfail", r.url, r.failure)))
    pg.on("response", lambda r: errs.append(("http", r.status, r.url)) if r.status >= 400 and "/api/auth" not in r.url else None)
    t = time.time(); pg.goto(BASE); pg.wait_for_selector("#d-manager"); print("login ready", round(time.time() - t, 2), "s")
    pg.screenshot(path=OUT + "01_login.png")
    pg.click("#d-manager"); pg.wait_for_selector(".oc"); print("board ready")
    pg.screenshot(path=OUT + "02_board.png")
    print("ERRS", errs)
    b.close()
