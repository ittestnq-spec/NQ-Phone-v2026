"""2.8.0 — التاسك بار الجديد في Chrome حقيقي (بنفس ملفات الشيل اللي في البرنامج):
4 حاجات بس في الوضع العادي، قايمة «عرض» شغالة، شريط المكالمة بيظهر وقت الرنة/المكالمة برد ورفض وكتم وإنهاء،
وزرار التحديث مابيظهرش غير لما يكون فيه تحديث، والشريط مابيتقطعش في أصغر شباك."""
import shutil, sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
bad = []


def need(c, m):
    if not c:
        bad.append(m)


html = (R / "desktop/shell/index.html").read_text(encoding="utf-8")
for gone in ('id="sizeBtn"', 'id="zoomBtn"', 'id="densityBtn"', 'class="chip ver"'):
    need(gone not in html, f"{gone} لسه في الشريط — المفروض اتنقل لقايمة «عرض»")
need('id="viewMenu"' in html and 'id="callBar"' in html, "قايمة «عرض» وشريط المكالمة لازم يبقوا موجودين")
need((R / "desktop/assets/fonts/readex-pro-arabic-400-normal.woff2").exists(), "خط Readex Pro مش متضاف")
pv = (R / "desktop/preload-view.js").read_text(encoding="utf-8")
need("var(--nq-font)" in pv and "nq-plex" in pv, "الخط الجديد لازم يتطبق على التليفون واللوحة مع إمكانية الرجوع للقديم")

INIT = r"""
window.__calls = []; const cbs = {};
const reg = k => cb => { (cbs[k] = cbs[k] || []).push(cb); };
window.__fire = (k, v) => (cbs[k] || []).forEach(f => f(v));
window.nqShell = new Proxy({}, { get: (t, k) => {
  if (String(k).startsWith('on')) return reg(k);
  return (...a) => { window.__calls.push([k, ...a]); };
}});
"""
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
if sync_playwright:
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        except Exception:  # noqa: BLE001
            br = None
        if br:
            for vw, vh in ((1180, 720), (1024, 640)):
                pg = br.new_page(viewport={"width": vw, "height": vh}); errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
                pg.add_init_script(INIT)
                pg.goto((R / "desktop/shell/index.html").as_uri(), wait_until="load"); pg.wait_for_timeout(300)
                st = {"kind": "phone", "screen": "scrLog", "reg": True, "ext": "تحويلة 105", "badges": {}, "waHidden": False}
                pg.evaluate("s => __fire('onState', s)", st)
                pg.evaluate("() => __fire('onCfg', {version:'2.8.0'})")
                vis = pg.evaluate("""() => [...document.querySelectorAll('#top > *')].filter(e => e.offsetParent && getComputedStyle(e).display !== 'none' && !e.classList.contains('sp')).map(e => e.id || e.className)""")
                need(len(vis) == 4, f"[{vw}] الشريط العادي لازم 4 حاجات بس: {vis}")
                need("متصل · 105" in pg.inner_text("#regChip"), f"[{vw}] حالة الاتصال: " + pg.inner_text("#regChip"))
                need(pg.evaluate("document.getElementById('updChip').hidden"), f"[{vw}] زرار التحديث ظاهر من غير تحديث")
                over = pg.evaluate("() => { const t = document.getElementById('top'); return t.scrollWidth - t.clientWidth; }")
                need(over <= 1, f"[{vw}] الشريط متقطع ({over}px زيادة)")
                # قايمة «عرض»
                pg.click("#viewBtn"); pg.wait_for_timeout(100)
                need(pg.is_visible("#viewMenu"), f"[{vw}] قايمة «عرض» ماتفتحتش")
                need(["overlay", True] in pg.evaluate("__calls"), f"[{vw}] القايمة لازم تطلع فوق التليفون واللوحة (overlay) — من غيره بتتفتح وراهم ومش باينة (2.8.0)")
                need("NQ Phone 2.8.0" in pg.inner_text("#viewMenu"), f"[{vw}] رقم النسخة لازم يبان في قايمة «عرض»")
                pg.click("#segSize button[data-v=large]"); pg.click("#zIn"); pg.click("#segDen button[data-v=compact]"); pg.click("#segFont button[data-v=plex]")
                calls = pg.evaluate("__calls")
                for c in (["size", "large"], ["zoom", "in"], ["density", "compact"], ["font", "plex"]):
                    need(c in calls, f"[{vw}] {c} ماوصلش للبرنامج: {calls}")
                pg.mouse.click(5, vh - 5); pg.wait_for_timeout(100)
                need(not pg.is_visible("#viewMenu"), f"[{vw}] القايمة لازم تتقفل لما تدوس برّه")
                need(pg.evaluate("__calls")[-1] == ["overlay", False], f"[{vw}] بعد قفل القايمة التليفون لازم يرجع يظهر (overlay false)")
                # رنة وانت في شاشة السجل
                pg.evaluate("s => __fire('onState', s)", {**st, "inCall": True, "ringing": True, "callNum": "0501234567", "callName": "مؤسسة النور"})
                need(pg.is_visible("#callBar") and not pg.is_visible("#palBtn"), f"[{vw}] شريط المكالمة لازم يظهر مكان البحث وقت الرنة")
                need(pg.is_visible("#cbAnswer") and pg.is_visible("#cbDecline") and not pg.is_visible("#cbHang"), f"[{vw}] وقت الرنة: رد ورفض بس")
                need("مؤسسة النور" in pg.inner_text("#callBar"), f"[{vw}] اسم العميل في الشريط")
                pg.click("#cbAnswer")
                need(["callAct", "answer"] in pg.evaluate("__calls"), f"[{vw}] زرار رد ماوصلش")
                over = pg.evaluate("() => { const t = document.getElementById('top'); return t.scrollWidth - t.clientWidth; }")
                need(over <= 1, f"[{vw}] الشريط متقطع وقت الرنة ({over}px)")
                pg.evaluate("s => __fire('onState', s)", {**st, "inCall": True, "ringing": False, "callNum": "0501234567", "callState": "02:15", "muted": True})
                need(pg.is_visible("#cbHang") and pg.is_visible("#cbMute") and not pg.is_visible("#cbAnswer"), f"[{vw}] في المكالمة: كتم وإنهاء")
                need("02:15" in pg.inner_text("#cbTime") and "مقفول" in pg.inner_text("#cbMute"), f"[{vw}] العداد وحالة الكتم")
                pg.click("#cbHang"); need(["callAct", "hangup"] in pg.evaluate("__calls"), f"[{vw}] إنهاء ماوصلش")
                # وانت على شاشة المكالمة نفسها: الشريط مايتكررش
                pg.evaluate("s => __fire('onState', s)", {**st, "screen": "scrCall", "inCall": True, "callState": "02:20"})
                need(not pg.is_visible("#callBar") and pg.is_visible("#palBtn"), f"[{vw}] على شاشة المكالمة نفسها الشريط مايظهرش")
                # تحديث جاهز
                pg.evaluate("() => __fire('onUpdate', {version:'2.8.1', notes:''})")
                need(pg.is_visible("#updChip") and "2.8.1" in pg.inner_text("#updChip"), f"[{vw}] التحديث الجاهز لازم يظهر")
                over = pg.evaluate("() => { const t = document.getElementById('top'); return t.scrollWidth - t.clientWidth; }")
                need(over <= 1, f"[{vw}] الشريط متقطع ومعاه زرار التحديث ({over}px)")
                need(not errs, f"[{vw}] أخطاء JS: {errs[:3]}")
                if vw == 1180:
                    pg.screenshot(path="/tmp/shell_top.png", clip={"x": 0, "y": 0, "width": vw, "height": 70})
                pg.close()
            br.close()
for b in bad:
    print("✖", b)
print("shell toolbar:", "OK" if not bad else f"{len(bad)} مشكلة")
sys.exit(1 if bad else 0)
