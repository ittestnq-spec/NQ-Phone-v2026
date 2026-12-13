"""2.6.8: المكالمة الواردة لازم تبان حتى لو الشباك ورا برامج تانية أو في الـ tray.

اللي حصل (2026-12-13): الرنة شغالة في السماعة، وشاشة الرد/الرفض ماظهرتش قدام الموظفة، وبعدين «مكالمة فائتة».
الحل: نافذة صغيرة مستقلة فوق كل حاجة (showInactive — مابتسرقش الـ focus فويندوز مابيمنعهاش) فيها «رد» و«رفض».
"""
import re, subprocess, sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
main = (R / "desktop/main.js").read_text(encoding="utf-8")
pre = (R / "desktop/preload-view.js").read_text(encoding="utf-8")
ph = (R / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
web = (R / "desktop/web/phone/phone.html").read_text(encoding="utf-8")
diag = (R / "server/diag.py").read_text(encoding="utf-8")
bad = []


def need(c, m):
    if not c:
        bad.append(m)


need("function ringPopShow" in main and "showInactive()" in main, "النافذة الصغيرة لازم تظهر بـ showInactive (من غير سرقة focus)")
need('setAlwaysOnTop(true, "screen-saver")' in main, "النافذة الصغيرة لازم تبقى فوق كل حاجة (screen-saver)")
need("skipTaskbar: true" in main and "frame: false" in main, "النافذة الصغيرة من غير إطار وبرّه شريط المهام")
need("NQPhone.answer()" in main and "NQPhone.hangup()" in main, "زرار رد ورفض لازم يكلّموا التليفون نفسه")
need(re.search(r'ipcMain\.on\("nq:ring",[\s\S]{0,400}ringPopShow\(', main) is not None, "nq:ring لازم يظهر النافذة الصغيرة")
need(re.search(r'ipcMain\.on\("nq:call",\s*\(e, on\) => \{ if \(on\) ringPopHide\(\);', main) is not None, "الرد لازم يخفي النافذة الصغيرة")
need("st.ringing" in main and "ringPopHide()" in main, "لما الرنة تخلص (من حالة الصفحة) النافذة تختفي")
need("setTimeout(() => win && win.setAlwaysOnTop(false), 3000)" not in main, "الشباك مايرجعش عادي بعد 3 ثواني وهو لسه بيرن")
need('diag("ring_ui"' in main and '"ring_ui"' in diag, "حدث التشخيص ring_ui لازم يتسجّل ويوصل السيرفر")
need("ringName:" in pre and "NQDesk.ringName" in ph, "اسم العميل لازم يوصل للنافذة الصغيرة")
need(ph == web, "desktop/web/phone/phone.html لازم تبقى نسخة من phone.html (node desktop/scripts/sync-web.js)")
try:
    subprocess.run(["node", "-e", "new (require('vm').Script)(require('fs').readFileSync(process.argv[1],'utf8'))", str(R / "desktop/main.js")],
                   check=True, capture_output=True, timeout=30)
except FileNotFoundError:
    pass
except subprocess.CalledProcessError as e:
    bad.append("main.js فيه خطأ: " + e.stderr.decode()[:200])

for b in bad:
    print("✖", b)
print("incoming popup:", "OK" if not bad else f"{len(bad)} مشكلة")
sys.exit(1 if bad else 0)
