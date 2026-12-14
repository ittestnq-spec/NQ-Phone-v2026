"""4.58 — حالة السيستم: صفحة كاملة بتتفتح من الإعدادات بس (مش زرار فوق ولا نافذة صغيرة)."""
import json, os, re, sys, tempfile, threading, http.server, functools, datetime as dt, shutil
from pathlib import Path

R = Path(__file__).resolve().parent.parent
bad = []


def need(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


html = (R / "server/static/index.html").read_text(encoding="utf-8")
need('id="hlModal"' not in html, "النافذة الصغيرة القديمة اتشالت")
need('<button class="hl-pill" id="hlPill" hidden></button>' in html, "الزرار اللي فوق مخفي وفاضي (والشريط في برنامج الويندوز بيخفي «فيه مشكلة» لوحده)")
need('id="p-health"' in html and 'data-p="health"' not in html, "صفحة كاملة ومش في شريط التبويبات")
i = html.index('<div class="page" id="p-set">')
need("openHealth()" in html[i:i + 900], "الكارت أول حاجة في الإعدادات")
need(html.count('onclick="openHealth()"') == 1, "مفيش مكان تاني بيفتحها غير الإعدادات")

# ---------- السيرفر: دليل المكالمات لكل الشرايح في /api/health
os.environ["NQ_DATA"] = tempfile.mkdtemp(); os.environ["NQ_CONF"] = tempfile.mkdtemp(); os.environ["NQ_NO_MONITOR"] = "1"
sys.path.insert(0, str(R / "server"))
import ops as O  # noqa: E402
import app as A  # noqa: E402,F401
U = dt.timezone.utc
t0 = dt.datetime.now(U).isoformat()
O.CTX["calls"] = lambda a, b: [{"time": t0, "ext": 202, "dir": "out", "status": "تم الرد", "disp": "ANSWERED"}]
O._CC.clear()
ev = O._sim_ev_all()
need(ev.get("202", {}).get("simOkAt") == t0 and "201" not in ev, "simEv: بس التحويلات اللي ليها دليل")
src = (R / "server/ops.py").read_text(encoding="utf-8")
need('"simEv": _sim_ev_all()' in src and '"log": a["log"][:60]' in src, "/api/health فيه simEv وآخر 60 مشكلة اتحلّت")

# ---------- في Chrome
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
if sync_playwright:
    now = dt.datetime.now(U)
    iso = lambda **k: (now - dt.timedelta(**k)).isoformat()
    devs = [{"trunk": f"dinastar{i}", "name": f"جهاز {i}", "no": i, "exts": [str(b + k) for k in range(n)], "status": "up"}
            for i, (b, n) in enumerate([(100, 4), (201, 4)], 1)]
    H = {"gateway": "up", "checked": iso(seconds=10), "devices": devs,
         "alerts": [{"key": "sim:102", "level": "bad", "text": "📵 شريحة تحويلة 102 وقفت", "since": iso(days=2)}],
         "log": [{"text": "رمشة", "since": iso(minutes=5, seconds=1), "until": iso(minutes=5)},
                 {"text": "جهاز 2 فاصل", "since": iso(hours=3), "until": iso(hours=2)}],
         "backup": {"at": iso(hours=3), "ok": True, "size": "17M", "s3": "Google Drive"},
         "sims": {"100": {"state": "on"}, "101": {"state": "on"}, "102": {"state": "off", "since": iso(days=2), "lastDown": iso(days=2), "reason": "not_seen"}, "103": {"state": "on"}},
         "simEv": {"201": {"simOkAt": iso(minutes=9), "simFails": 0}, "202": {"simOkAt": None, "simFails": 3}},
         "telegram": False, "disk": {"freeGb": 5.9, "pct": 20},
         "lines": [{"ext": e, "name": n, "line": "05" + e * 2, "used": 3, "cap": 0} for e, n in
                   [("100", "a"), ("101", "b"), ("102", "c"), ("103", "d"), ("201", "Dina"), ("202", "yara"), ("203", "x"), ("901", "Magda")]]}
    cfg = {"teams": [], "reps": [{"id": e, "name": n} for e, n in [("201", "Dina"), ("202", "yara"), ("203", "x")]], "categories": []}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(R)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        except Exception:  # noqa: BLE001
            br = None
        if br:
            pg = br.new_page(viewport={"width": 1280, "height": 860}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            def route(r):
                u = r.request.url
                body = H if u.endswith("/health") else cfg if "/config" in u else {"role": "admin", "user": "admin"} if "whoami" in u else \
                    {"urls": [{"device": "جهاز 2", "url": "https://x/calls-app/gw-event?d=2&k=K"}]} if "gw-events" in u else {}
                r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            pg.route("**/api/**", route)
            pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/server/static/index.html"); pg.wait_for_timeout(1200)
            need(not pg.is_visible("#hlPill") and pg.inner_text("#hlPill") == "", "مفيش زرار حالة فوق")
            pg.click('.tab[data-p="set"]'); pg.wait_for_timeout(300)
            need("1 مشكلة محتاجة تدخّل" in pg.inner_text("#setHlSt"), "كارت الإعدادات بيلخّص الحالة: " + pg.inner_text("#setHlSt"))
            pg.click(".hp-card .btn"); pg.wait_for_timeout(400)
            need(pg.is_visible("#p-health") and not pg.is_visible("#p-set"), "الزرار بيفتح الصفحة الكاملة")
            need(pg.evaluate("document.querySelector('.tab.active').dataset.p") == "set", "التبويب النشط فاضل «الإعدادات»")
            body = pg.inner_text("#hpBody")
            need("4 شغالة" in body and "2 واقفة" in body and "1 مش معروفة" in body, "ملخص الشرايح: 3 من الجهاز + Dina من المكالمات · 102 + yara (3 فشل) واقفة · 203 مش معروفة")
            need("جهاز 2 (201–204) مش بيبلّغ" in body, "تنبيه إن جهاز 2 مش بيبلّغ عن شرايحه")
            need("(من المكالمات)" in body and "بورت فاضي" not in body, "الحالة من المكالمات ظاهرة، والبورت الفاضي مستخبي في «الكل»")
            need("رمشة" not in body and "جهاز 2 فاصل" in body, "اللي اتحلّ في ثواني مستخبي افتراضيًا")
            pg.click("#hpSeg button[data-f=off]"); pg.wait_for_timeout(200)
            rows = pg.eval_on_selector_all("#hpBody .hp-tools + .tw table tr", "t => t.length")
            need(rows == 3, f"فلتر «واقفة» = صفين ({rows - 1})")
            pg.click("#hpSeg button[data-f=all]"); pg.fill("#hpQ", "Magda"); pg.wait_for_timeout(600)
            need(pg.eval_on_selector_all("#hpBody table tr", "t => t.length") >= 2 and "Magda" in pg.inner_text("#hpBody"), "البحث بالاسم")
            pg.click("#gwu-2 button"); pg.wait_for_timeout(300)
            need("gw-event?d=2&k=K" in pg.inner_text("#gwu-2"), "«اعرض الرابط» بيجيب رابط الأحداث للجهاز")
            pg.check("#hpBrief") if not pg.is_checked("#hpBrief") else pg.uncheck("#hpBrief"); pg.wait_for_timeout(200)
            need("رمشة" in pg.inner_text("#hpBody"), "إظهار اللي اتحلّ في ثواني")
            pg.click("#p-health .hp-head .btn"); pg.wait_for_timeout(300)
            need(pg.is_visible("#p-set") and not pg.is_visible("#p-health"), "«→ الإعدادات» بيرجع")
            mine = [e for e in errs if re.search(r"hp|Health|health", e)]
            need(not mine, "مفيش أخطاء من الصفحة الجديدة: " + "; ".join(mine))
            br.close()
        else:
            print("SKIP مفيش Chrome")
    srv.shutdown()
else:
    print("SKIP مفيش playwright")

if bad:
    print("\n".join("✖ " + x for x in bad)); sys.exit(1)
print("ALL OK")
