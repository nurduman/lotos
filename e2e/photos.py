"""Фото букета: флорист снимает на телефоне на экране сборки, менеджер видит фото в заказе, открывает, удаляет;
снимок уменьшается в браузере; флорист не удаляет чужое. Запуск: bash scripts/devserver.sh && python3 e2e/photos.py"""
import base64
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/photos")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


def api(pg, method, path, body=None):
    return pg.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def wait_count(pg, sel, n, ms=20000):
    for _ in range(ms // 200):
        if pg.locator(sel).count() == n:
            return
        pg.wait_for_timeout(200)
    raise AssertionError(f"{sel}: ждали {n}, есть {pg.locator(sel).count()}")


def big_jpeg(pg):
    """«Снимок с телефона»: 4000×3000 с шумом, чтобы файл был тяжёлым (несколько МБ до уменьшения)."""
    b64 = pg.evaluate("""() => { const c = document.createElement('canvas'); c.width = 4000; c.height = 3000; const x = c.getContext('2d');
      const g = x.createLinearGradient(0, 0, 4000, 3000); g.addColorStop(0, '#c2185b'); g.addColorStop(1, '#2e7d32'); x.fillStyle = g; x.fillRect(0, 0, 4000, 3000);
      const d = x.getImageData(0, 0, 4000, 3000); for (let i = 0; i < d.data.length; i += 4) { const n = Math.random() * 60; d.data[i] += n; d.data[i + 1] += n; } x.putImageData(d, 0, 0);
      return c.toDataURL('image/jpeg', 0.95).split(',')[1]; }""")
    return base64.b64decode(b64)


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900}); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")
    orders = api(mg, "GET", "/orders?date=all")["json"]["orders"]
    o = next(x for x in orders if x["status"] == "new" and x["delivery"] == "delivery")
    r = api(mg, "POST", f"/orders/{o['id']}/send", {})
    check("заказ отправлен флористу", r["status"] == 200, r)

    fl = b.new_page(**p.devices["iPhone 13"]); fl.on("pageerror", lambda e: errs.append(str(e)))
    demo(fl, "florist"); fl.goto(BASE + f"/#work/{o['id']}"); fl.wait_for_selector(".ph-card")
    check("флорист: блок «Фото букета» на экране сборки", "Сфотографируйте готовый букет" in fl.locator(".ph-card").inner_text())
    inp = fl.locator(".ph-add input")
    check("флорист: камера телефона (capture)", inp.get_attribute("capture") == "environment" and "image/" in inp.get_attribute("accept"))
    bb = fl.locator(".ph-add").bounding_box()
    check("флорист: кнопка не меньше 44 px", bb["width"] >= 44 and bb["height"] >= 44, bb)
    raw = big_jpeg(fl)
    inp.set_input_files(files=[{"name": "IMG_0001.jpg", "mimeType": "image/jpeg", "buffer": raw}])
    fl.wait_for_selector(".ph-th img[src^='blob:']", timeout=20000)
    ph = api(fl, "GET", f"/orders/{o['id']}/photos")["json"]["photos"]
    check("фото сохранено", len(ph) == 1, ph)
    check(f"снимок уменьшен в браузере ({len(raw) // 1024} КБ → {ph[0]['size'] // 1024 if ph else 0} КБ)", ph and ph[0]["size"] < 600_000 and ph[0]["size"] < len(raw) / 2)
    w = fl.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("флорист: без горизонтальной прокрутки", w[0] <= w[1], w)
    fl.screenshot(path=f"{OUT}/florist.png", full_page=True)

    # менеджер: фото в карточке заказа
    mg.goto(BASE + f"/#order/{o['id']}"); mg.wait_for_selector(".ph-th img[src^='blob:']", timeout=15000)
    check("менеджер: фото видно в заказе", mg.locator(".ph-th").count() == 1)
    nat = mg.eval_on_selector(".ph-th img", "i => [i.naturalWidth, i.naturalHeight]")
    check("менеджер: размер 1600×1200", nat == [1600, 1200], nat)
    mg.click(".ph-th"); mg.wait_for_selector("#ph-big[src^='blob:']")
    btns = mg.locator("#m-actions button").all_inner_texts()
    check("менеджер: можно отправить или скачать и удалить", any(t in btns for t in ("Отправить клиенту", "Скачать")) and "Удалить" in btns, btns)
    mg.screenshot(path=f"{OUT}/manager-modal.png")
    mg.keyboard.press("Escape")

    # менеджер добавляет своё фото; флорист его удалить не может
    mg.locator(".ph-add input").set_input_files(files=[{"name": "m.jpg", "mimeType": "image/jpeg", "buffer": raw}])
    wait_count(mg, ".ph-th img[src^='blob:']", 2)
    mine = [x for x in api(mg, "GET", f"/orders/{o['id']}/photos")["json"]["photos"] if x["author_name"] != ph[0]["author_name"]][0]
    check("флорист не удаляет чужое фото", api(fl, "DELETE", f"/photos/{mine['id']}")["status"] == 403)
    fl.reload(); fl.wait_for_selector(".ph-th img[src^='blob:']")
    fl.locator(f'.ph-th[data-ph="{mine["id"]}"]').click(); fl.wait_for_selector("#m-actions")
    check("флорист: у чужого фото нет «Удалить»", "Удалить" not in fl.locator("#m-actions").inner_text())
    fl.keyboard.press("Escape")

    # удаление менеджером
    mg.locator(f'.ph-th[data-ph="{mine["id"]}"]').click(); mg.wait_for_selector("#m-actions")
    mg.locator("#m-actions button", has_text="Удалить").click()
    wait_count(mg, ".ph-th", 1)
    check("менеджер удалил фото", len(api(mg, "GET", f"/orders/{o['id']}/photos")["json"]["photos"]) == 1)
    mg.screenshot(path=f"{OUT}/manager.png", full_page=True)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
