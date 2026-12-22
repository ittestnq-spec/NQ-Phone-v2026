"""السماعة فصلت/رجعت: البرنامج بيكمّل المكالمة ويرجع للسماعة لوحده، والحدث بيتسجل ويظهر في «صحة الأجهزة»"""
import datetime as dt, json, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "server"))
import diag  # noqa: E402

ph = (R / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
assert ph == (R / "desktop/web/phone/phone.html").read_text(encoding="utf-8"), "نسختين phone.html لازم يبقوا زي بعض"
for x in ["const NQHeadset", 'addEventListener("devicechange"', 'NQDiag.add("hs_off"', 'NQDiag.add("hs_on"', "headset back", "headset off", "NQHeadset.init()"]:
    assert x in ph, x
assert "hs_off" in diag.KINDS and "hs_on" in diag.KINDS and "hs_off" in diag.PROBLEM

tmp = tempfile.mkdtemp()
diag.CTX.update(dir=tmp, tz=None, scope=None, names=lambda: {"109": "Ali"})
d = Path(tmp) / "diag"; d.mkdir()
t = dt.date.today().isoformat()
ev = [{"t": t + "T10:00:00Z", "ext": "109", "dev": "a", "app": "Win 2.8.7", "k": "hs_off", "m": "Shokz Loop120", "d": {"call": 1, "num": "0500"}},
      {"t": t + "T10:00:05Z", "ext": "109", "dev": "a", "app": "Win 2.8.7", "k": "hs_on", "m": "Shokz Loop120", "d": {"call": 1}},
      {"t": t + "T11:00:00Z", "ext": "109", "dev": "a", "app": "Win 2.8.7", "k": "hs_off", "m": "Shokz Loop120", "d": {"call": 0}}]
(d / f"{t}.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n", encoding="utf-8")
r = diag.diag_summary(1)["rows"][0]
assert r["headset"]["off"] == 2 and r["headset"]["inCall"] == 1 and r["headset"]["names"] == ["Shokz Loop120"], r["headset"]
assert r["score"] < 100
ix = (R / "server/static/index.html").read_text(encoding="utf-8")
assert "🎧 فصل السماعة" in ix and "hs_off:'🎧 السماعة فصلت'" in ix
print("PASS headset")
