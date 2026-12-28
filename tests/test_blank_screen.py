"""2.8.4 — الشاشة البيضا: صفحة التليفون بتفضى فجأة والقايمة الجانبية شغالة.
الأسباب المحتملة التلاتة ولكل واحد علاج:
1) القوايم بتخبّي صفحة التليفون (overlay) وحاجة فوّتت الرجوع → الشيل بيرجّعها لوحده.
2) الصفحة ماتترسمش بعد الرجوع من الأيقونة/التصغير/السكون/وقوع كارت الشاشة → repaint.
3) الصفحة نفسها فاضية (مفيش شاشة ظاهرة) → فحص كل 20 ثانية: reload، ووقت المكالمة شاشة المكالمة بس."""
import re, shutil, subprocess, sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
bad = []


def need(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


main = (R / "desktop/main.js").read_text(encoding="utf-8")
shell = (R / "desktop/shell/shell.js").read_text(encoding="utf-8")

# ---------- 1) overlay بيتصلّح لوحده
need("nqShell.overlay(" in shell and shell.count("nqShell.overlay(") == 1, "الشيل بيبعت overlay من مكان واحد بس (ov) عشان الحالة تتسجّل")
need(re.search(r"setInterval\(\(\) => \{ if \(ovl && \['pal', 'helpModal', 'viewMenu', 'usrMenu'\]", shell), "الشيل بيرجّع الصفحة لو كل القوايم مقفولة والـ overlay لسه شغال")
need("let ovlOn = false;" in main and "ovlOn = !!on;" in main, "main عارف إن الصفحة مستخبية عشان قايمة")

# ---------- 2) repaint
m = re.search(r"function repaint\(\) \{(.+?)\n\}", main, re.S)
need(m and "invalidate()" in m.group(1) and "layout()" in m.group(1) and "setVisible(section === \"phone\")" in m.group(1), "repaint: مقاس + ظهور + رسم كامل")
need(m and "reload" not in m.group(1), "repaint مابيعملش reload (مابيقطعش مكالمة)")
need('["show", "restore", "focus"].forEach(ev => win.on(ev, () => setTimeout(repaint, 150)))' in main, "رسم من جديد بعد الرجوع من الأيقونة / التصغير")
need(re.search(r'powerMonitor\.on\("resume".+repaint', main) and re.search(r'powerMonitor\.on\("unlock-screen".+repaint', main), "رسم من جديد بعد السكون وفتح القفل")
need('if (d.type === "GPU") { setTimeout(repaint, 1500)' in main, "رسم من جديد بعد ما كارت الشاشة يقع")

# ---------- 3) فحص الصفحة الفاضية
b = re.search(r"function blankCheck\(\) \{(.+?)\n\}", main, re.S)
need(b is not None and "setInterval(blankCheck, 20000)" in main, "فحص الصفحة الفاضية كل 20 ثانية")
body = b.group(1) if b else ""
need("callActive || ringNum" in body and body.index("callActive || ringNum") < body.index("wc.reload()"), "وقت مكالمة أو رنة: مفيش reload — شاشة المكالمة بس")
need("++blankN < 2" in body, "لازم مرتين ورا بعض (مش أول مرة)")
need("ovlOn" in body and 'section !== "phone"' in body and "isMinimized()" in body, "مابيفحصش والصفحة مستخبية عن قصد (قايمة / لوحة التحكم / متصغّر)")
need("^https:" in body, "صفحة «مش قادر يوصل» مابتتعدّش فاضية")
need('diag("blank"' in body, "كل تصليح بيتسجّل (blank) عشان يبان في صحة الأجهزة")

# الفحص نفسه في المتصفح على صفحة التليفون الحقيقية: شاشة ظاهرة = تمام، ولا شاشة = فاضية
probe = re.search(r'executeJavaScript\(`(\(function\(\)\{try\{var s=document\.querySelector\("\.screen\.on"\).+?\)\(\))`\)', body)
need(probe is not None, "كود الفحص موجود")

# ---------- السيرفر واللوحة بيعرفوا الحدث
diag = (R / "server/diag.py").read_text(encoding="utf-8")
need('"tense", "blank",' in diag and '"mem_high", "blank"' in diag, "السيرفر بيقبل blank ويعدّه مشكلة")
idx = (R / "server/static/index.html").read_text(encoding="utf-8")
need("blank:'شاشة التليفون فضيت" in idx, "اسم الحدث بالعربي في صحة الأجهزة")

# ---------- «إعادة تحميل» من الأيقونة
t = re.search(r'label: "إعادة تحميل", click: \(\) => \{(.+?)\} \},\n', main, re.S)
need(t and "overlay(false)" in t.group(1) and t.group(1).index("callActive") < t.group(1).index("reload()"), "إعادة تحميل من الأيقونة: بترجّع الصفحة، ووقت المكالمة مابتعملش reload")

# ---------- 2.8.5: فشل التحميل بيبطّأ بدل كل 5 ثواني للأبد + التهنيج والشباك مستخبي مش بيتعد
need("[5, 10, 20, 40, 60][Math.min(failN, 5) - 1] * 1000" in main and "failN === 1 || failN % 20 === 0" in main, "إعادة المحاولة بتبطّأ لحد دقيقة، والتسجيل أول مرة وكل 20")
need('wc.on("did-finish-load", () => { if (/^https:/.test(wc.getURL())) failN = 0; });' in main, "العداد بيرجع صفر لما صفحة السيرفر تفتح بجد (مش صفحة الخطأ)")
ph = (R / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
need("if (gap > 4000 && (!document.hidden || NQPhone.session)) this.add(\"freeze\"" in ph, "التهنيج بيتسجّل بس والشباك ظاهر أو في مكالمة")

# ---------- في Chrome: الشيل بيصلّح الـ overlay لوحده + كود الفحص على صفحة التليفون
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
INIT = r"""
window.__calls = []; const cbs = {};
const reg = k => cb => { (cbs[k] = cbs[k] || []).push(cb); };
window.__fire = (k, v) => (cbs[k] || []).forEach(f => f(v));
window.nqShell = new Proxy({}, { get: (t, k) => {
  if (String(k).startsWith('on')) return reg(k);
  return (...a) => { window.__calls.push([k, ...a]); };
}});
"""
if sync_playwright:
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        except Exception:  # noqa: BLE001
            br = None
        if br:
            pg = br.new_page(viewport={"width": 1180, "height": 720}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
            pg.add_init_script(INIT)
            pg.goto((R / "desktop/shell/index.html").as_uri(), wait_until="load"); pg.wait_for_timeout(300)
            pg.click("#viewBtn"); pg.wait_for_timeout(100)
            need(pg.evaluate("__calls").count(["overlay", True]) >= 1, "فتح «عرض» → overlay")
            pg.wait_for_timeout(1700)
            need(pg.evaluate("__calls")[-1] == ["overlay", True], "القايمة مفتوحة → الإصلاح مابيقفلش الـ overlay")
            # حاجة قفلت القايمة من غير ما ترجّع الصفحة (الحالة اللي كانت بتسيب الشاشة فاضية)
            pg.evaluate("document.getElementById('viewMenu').hidden = true")
            pg.wait_for_timeout(1800)
            need(pg.evaluate("__calls")[-1] == ["overlay", False], "القايمة اتقفلت بطريقة فوّتت الرجوع → الصفحة رجعت لوحدها خلال ثانيتين")
            n = len(pg.evaluate("__calls")); pg.wait_for_timeout(1700)
            need(len(pg.evaluate("__calls")) == n, "بعد ما رجعت مابيفضلش يبعت كل شوية")
            need(not errs, "مفيش أخطاء في الشيل: " + "; ".join(errs))
            # كود الفحص على صفحة التليفون الحقيقية
            if probe:
                ph = br.new_page(viewport={"width": 924, "height": 656})
                ph.goto((R / "app/src/main/assets/phone.html").as_uri(), wait_until="load"); ph.wait_for_timeout(800)
                need(ph.evaluate(probe.group(1)) is True, "صفحة التليفون عادية → الفحص بيقول تمام")
                ph.evaluate("document.querySelectorAll('.screen').forEach(s => s.classList.remove('on'))")
                need(ph.evaluate(probe.group(1)) is False, "مفيش ولا شاشة ظاهرة → الفحص بيقول فاضية")
            br.close()
        else:
            print("SKIP مفيش Chrome")
else:
    print("SKIP مفيش playwright")

if bad:
    print("\n".join("✖ " + x for x in bad)); sys.exit(1)
print("ALL OK")

# ---------- 2.8.6: «خروج» و«إعادة تحميل» مابيتمنعوش من beforeunload + الخروج بالقوة لو علّق + الصفحة المعلقة بتتقفل بالقوة
_m = (R / "desktop/main.js").read_text(encoding="utf-8") if "R" in globals() else open(__import__("pathlib").Path(__file__).resolve().parents[1] / "desktop/main.js", encoding="utf-8").read()
assert 'wc.on("will-prevent-unload", (e) => { if (quitting || !callActive) e.preventDefault(); });' in _m, "will-prevent-unload"
assert "app.exit(0); }, 4000)" in _m, "force exit after 4s"
assert "wc.forcefullyCrashRenderer()" in _m, "hung page crash+reload"
print("PASS 2.8.6 quit/hang guards")

# ---------- 2.8.7: وضع التركيز — التليفون واخد الشباك كله، ورسايل القايمة مابتغيرش المقاس
_m = (R / "desktop/main.js").read_text(encoding="utf-8") if "R" in dir() else open("desktop/main.js", encoding="utf-8").read()
assert 'if (focusMode) { sideW = 0; topH = 44; layout(); return; }' in _m, "وضع التركيز لازم يتجاهل مقاس القايمة"
print("PASS 2.8.7 focus layout")

# ---------- 2.8.8: وضع التركيز بشكل موبايل — الشباك بيتسحب من فوق، ومقاسه 360
_css = open("desktop/shell/shell.css", encoding="utf-8").read()
assert "body.focus::before" in _css and "-webkit-app-region:drag" in _css.split("body.focus::before", 1)[1][:400], "وضع التركيز لازم يبقى فيه شريط يتسحب منه الشباك"
_m2 = open("desktop/main.js", encoding="utf-8").read()
assert "win.setMinimumSize(260, 440)" in _m2 and "focusSize" in _m2
print("PASS 2.8.8 focus phone")
_px = open("desktop/phone-extra.js", encoding="utf-8").read()
assert 'row.id = "nqFocusTabs"' in _px and "#nqFocusTabs" in open("desktop/theme/phone-desktop.css", encoding="utf-8").read()
print("PASS 2.8.8 compact focus")
_pd = open("desktop/theme/phone-desktop.css", encoding="utf-8").read()
assert "--fk:clamp(" in _pd and "var(--fk)" in _pd, "أزرار الوضع المصغّر لازم تكبر وتصغر مع الشباك"
print("PASS 2.8.9 focus resize")
