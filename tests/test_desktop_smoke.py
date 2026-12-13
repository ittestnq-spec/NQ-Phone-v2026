"""اختبار حقيقي في متصفح لشاشة تليفون برنامج الويندوز (EXE)

بيحمّل phone.html زي ما البرنامج بيحمّلها بالظبط: NQDesk + ثيم الديسكتوب (tokens + phone.css + phone-desktop.css)
+ phone-extra.js، في Chrome حقيقي، وبيتأكد من:
1. مفيش أخطاء JavaScript وقت التحميل
2. شاشة واحدة بس ظاهرة في أي وقت (اللي حصل في 2.6.2–2.6.5: شاشة المكالمة كانت ظاهرة دايمًا فوق الكل)
3. الرجوع من شاشة المكالمة بيخفيها فعلًا (مش بس بيشيل .on)
4. مكالمة صادرة لسه بترن من غير إشارة رنين (Dinstar) مابتتقفلش لوحدها بعد 45 ثانية
5. بنفس الاختبار على مقاس شاشة صغير (زوم 110% / لابتوب) وكبير
محتاج: pip install playwright + Chrome. من غيرهم بيعدّي (SKIP).
"""
import re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "desktop"


def theme_css():
    tokens = (D / "theme/tokens.css").read_text(encoding="utf-8")
    own = re.sub(r"@import[^;]+;", "", (D / "theme/phone.css").read_text(encoding="utf-8"))
    return tokens + "\n" + own + "\n" + (D / "theme/phone-desktop.css").read_text(encoding="utf-8")


INIT = r"""
window.NQDesk = { ring(){}, callState(){}, version(){ return "test"; }, clip(){ return ""; }, diag(e){ (window.__diag = window.__diag || []).push(e); }, sideMini(){}, focusExit(){} };
"""

VISIBLE = r"""() => [...document.querySelectorAll('.screen')].filter(e => { const s = getComputedStyle(e); const r = e.getBoundingClientRect();
  return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 50 && r.height > 50; }).map(e => e.id)"""


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP (no playwright)"); return
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    css, extra = theme_css(), (D / "phone-extra.js").read_text(encoding="utf-8")
    page_url = (D / "web/phone/phone.html").as_uri()
    bad = []
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            print("SKIP (no browser)", str(e)[:80]); return
        for vw, vh in ((1280, 800), (1000, 640)):
            pg = br.new_page(viewport={"width": vw, "height": vh})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
            pg.add_init_script(INIT)
            pg.goto(page_url, wait_until="load")
            pg.evaluate("""css => { document.documentElement.setAttribute('data-nq','1'); document.body.classList.add('nq-embed');
                const st = document.createElement('style'); st.id = 'nq-theme'; st.textContent = css; document.body.appendChild(st); }""", css)
            pg.evaluate(extra)
            pg.wait_for_timeout(1500)
            tag = f"[{vw}x{vh}]"
            if errs:
                bad.append(f"{tag} أخطاء JavaScript وقت التحميل: {errs[:3]}")
            v = pg.evaluate(VISIBLE)
            if len(v) != 1:
                bad.append(f"{tag} عند الفتح لازم شاشة واحدة ظاهرة — الظاهر: {v}")
            if "scrCall" in v:
                bad.append(f"{tag} شاشة المكالمة ظاهرة عند الفتح من غير مكالمة")
            pg.evaluate("show('scrDial')"); pg.wait_for_timeout(200)
            if pg.evaluate(VISIBLE) != ["scrDial"]:
                bad.append(f"{tag} show('scrDial') — الظاهر: {pg.evaluate(VISIBLE)}")
            # مكالمة صادرة بترن من غير إشارة رنين — مابتتقفلش لوحدها (قاعدة 45 ثانية القديمة)
            pg.evaluate("""() => { const s = { isEnded: () => false, terminate(){ window.__killed = 1; }, on(){}, connection: null, _nqSig: { p: 0 } };
                NQPhone.session = s; NQPhone.direction = 'out'; NQPhone.callStart = null; NQPhone.started = new Date(Date.now() - 50000);
                document.getElementById('cState').textContent = 'بيتصل… 50ث'; show('scrCall'); }""")
            pg.wait_for_timeout(2600)
            if pg.evaluate("!!window.__killed || !NQPhone.session"):
                bad.append(f"{tag} مكالمة صادرة لسه بترن (50 ثانية من غير رنين من الشبكة) اتقفلت لوحدها")
            if pg.evaluate(VISIBLE) != ["scrCall"]:
                bad.append(f"{tag} أثناء المكالمة لازم شاشة المكالمة بس — الظاهر: {pg.evaluate(VISIBLE)}")
            # المكالمة خلصت → الرجوع بيخفي شاشة المكالمة فعلًا
            pg.evaluate("NQPhone.session = null; NQPhone.started = null; show('scrDial')"); pg.wait_for_timeout(300)
            v = pg.evaluate(VISIBLE)
            if "scrCall" in v or v != ["scrDial"]:
                bad.append(f"{tag} بعد الرجوع شاشة المكالمة لسه ظاهرة — الظاهر: {v}")
            pg.close()
        br.close()
    for b in bad:
        print("✖", b)
    print("desktop smoke:", "OK" if not bad else f"{len(bad)} مشكلة")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
