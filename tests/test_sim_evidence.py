"""4.55 — حالة الشريحة من المكالمات نفسها لما جهاز الشرايح ما يبلّغش (بياناتي: «مش معروفة» كتير)."""
import os, sys, tempfile, datetime as dt, re, subprocess
from pathlib import Path
os.environ["NQ_DATA"] = tempfile.mkdtemp(); os.environ["NQ_CONF"] = tempfile.mkdtemp()
os.environ["NQ_NO_MONITOR"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app as A
import ops as O


def ok(c_, m):
    print(("PASS " if c_ else "FAIL ") + m); assert c_


U = dt.timezone.utc
base = dt.datetime.now(U).replace(microsecond=0)
def row(mins, ext, status, disp, d="out", src=None):
    r = {"time": (base - dt.timedelta(minutes=mins)).isoformat(), "ext": ext, "dir": d, "status": status, "disp": disp}
    if src:
        r["source"] = src
    return r

FAKE = []
O.CTX["calls"] = lambda a, b: FAKE
def ev(ext, rows):
    FAKE[:] = rows; O._CC.clear()
    return O.sim_evidence(ext)

e = ev("202", [row(5, 202, "لم يرد", "NO ANSWER"), row(30, 202, "تم الرد", "ANSWERED"), row(60, 202, "لم يرد", "FAILED")])
ok(e["simOkAt"] == FAKE[1]["time"] and e["simFails"] == 0, "آخر مكالمة طالعة اتردت = الشريحة شغالة (اللي مارديش مش فشل)")
e = ev("202", [row(1, 202, "لم يرد", "FAILED"), row(2, 202, "لم يرد", "FAILED"), row(3, 202, "لم يرد", "FAILED"), row(90, 202, "تم الرد", "ANSWERED")])
ok(e["simFails"] == 3 and e["simOkAt"], "3 مكالمات فشلت بعد آخر رد → بتتعد")
e = ev("202", [row(1, 202, "تم الرد", "ANSWERED", d="in"), row(2, 203, "تم الرد", "ANSWERED"), row(3, 202, "تم الرد", "ANSWERED", src="sim")])
ok(e["simOkAt"] is None and e["simFails"] == 0, "المكالمات الجاية ومكالمات زميل ومكالمات شريحة الموبايل مش بتتحسب")
e = ev("202", [row(10, 202, "تم الرد", "ANSWERED"), row(1, 202, "لم يرد", "FAILED")])
ok(e["simFails"] == 1 and e["simOkAt"] == FAKE[0]["time"], "الترتيب بالوقت مش بترتيب الصفوف")
def boom(a, b): raise RuntimeError("db down")
O.CTX["calls"] = boom; O._CC.clear()
ok(O.sim_evidence("202") == {}, "السنترال مش بيرد → من غير دليل (مش خطأ)")
O.CTX["calls"] = lambda a, b: FAKE

# ---------- السيرفر: الـ CDR بيرجّع disposition
src = (ROOT / "server" / "app.py").read_text(encoding="utf-8")
ok('disp=main["disposition"]' in src, "calls() بترجع disp (FAILED غير NO ANSWER)")
ops_src = (ROOT / "server" / "ops.py").read_text(encoding="utf-8")
ok("sim_evidence(ext) if CTX[\"lines\"]().get(ext)" in ops_src, "بياناتي (app/inbox) فيها الدليل للي ليه شريحة بس")

# ---------- الواجهة: «بياناتي» بتستخدم الدليل لما الحالة مش معروفة
html = (ROOT / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
ok(html == (ROOT / "desktop/web/phone/phone.html").read_text(encoding="utf-8"), "نسختين phone.html متطابقتين")
i = html.index("const NQMe = {"); seg = html[i:html.index("/* ---------- دليل التحويلات", i)]
ok("m.simOkAt" in seg and "m.simFails" in seg and "evFails >= 3" in seg, "الحالة من المكالمات: رد = شغالة، 3 فشل = غالباً واقفة")
ok("مكالماتك الطالعة ماشية" in seg and "غالباً واقفة" in seg and "okAfterDown" in seg, "رسايل الحالة الجديدة + تنبيه لو فيه رد بعد الوقفة")

# تشغيل منطق الحالة في node على حالات
js = r'''
const fmtDT = s => s;
function state(m){ const evFails = +m.simFails || 0;
  const evState = m.sim && !m.simState ? (evFails >= 3 ? "off" : m.simOkAt ? "on" : "") : "";
  return m.simState || evState || (m.sim ? "unknown" : ""); }
const cases = [
  [{sim:"05", simOkAt:"t"}, "on"], [{sim:"05", simFails:3, simOkAt:"t"}, "off"], [{sim:"05"}, "unknown"],
  [{sim:"05", simState:"off", simOkAt:"t"}, "off"], [{sim:"05", simState:"on", simFails:5}, "on"], [{}, ""]];
let bad = cases.filter(([m, w]) => state(m) !== w);
console.log(bad.length ? "BAD " + JSON.stringify(bad) : "OK");
'''
m = re.search(r"const evState = (.+);", seg)
ok(m and m.group(1) in js, "منطق الحالة في الاختبار هو نفسه اللي في الصفحة")
try:
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20).stdout.strip()
    ok(out == "OK", "حالات الشارة: رد/فشل/مفيش/الجهاز بلّغ — " + out)
except FileNotFoundError:
    print("SKIP node مش موجود")
print("ALL OK")

# ---------- من أول لآخر: /app/inbox بيرجّع الدليل في me
from fastapi.testclient import TestClient
O.CTX["check_ext"] = lambda e, p: p == "good"
_lines = O.CTX["lines"]; O.CTX["lines"] = lambda: {"202": "0540204267"}
FAKE[:] = [row(20, 202, "تم الرد", "ANSWERED")]; O._CC.clear()
me = TestClient(A.app).post("/app/inbox", json={"ext": "202", "password": "good"}).json()["me"]
ok(me.get("simOkAt") == FAKE[0]["time"] and me.get("simFails") == 0 and me.get("simState") is None, "/app/inbox: الحالة مش معروفة من الجهاز بس فيه دليل من المكالمات")
O.CTX["lines"] = _lines
print("ALL OK (e2e)")
