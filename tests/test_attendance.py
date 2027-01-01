"""تقرير الحضور الشهري: أول مكالمة كل يوم شغل، الغياب (الأحد → الخميس من غير الأجازات)، فلتر أونلاين/أوفيس، وخصم الغياب من الراتب (للمدير بس)"""
import sys, datetime as dt, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import mgr as M, hr as HR  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))

# ديسمبر 2026: الأحد 6/13/20/27 · الجمعة/السبت أجازة · 1 ديسمبر تلات
calls = [
    {"ext": 201, "dir": "out", "status": "لم يرد", "time": "2026-12-01T09:12:00"},
    {"ext": 201, "dir": "out", "status": "تم الرد", "time": "2026-12-01T08:55:00"},
    {"ext": 201, "dir": "in", "status": "تم الرد", "time": "2026-12-02T10:30:00"},
    {"ext": 201, "dir": "in", "status": "لم يرد", "time": "2026-12-03T08:00:00"},   # فايتة مش حضور
    {"ext": 201, "dir": "out", "status": "تم الرد", "time": "2026-12-05T12:00:00"},  # سبت = يوم إضافي
    {"ext": 202, "dir": "out", "status": "تم الرد", "time": "2026-12-01T11:00:00"},
]
hol = {dt.date(2026, 12, 2): ""}
M.CTX.update(calls=lambda a, b: calls, reps=lambda: [{"id": 201, "name": "Ali"}, {"id": 202, "name": "Dina"}, {"id": 203, "name": "Off", "suspended": "x"}],
             teams=lambda: {}, scope=lambda: None, today=lambda: dt.date(2026, 12, 4),
             is_workday=lambda d: d.weekday() in {6, 0, 1, 2, 3} and d != dt.date(2026, 12, 3), holiday=lambda d: "اليوم الوطني" if d == dt.date(2026, 12, 3) else "",
             hr=lambda: {"201": {"mode": "online", "salary": 4400}, "202": {"mode": "office", "salary": 0}})
app = FastAPI(); app.include_router(M.router); c = TestClient(app)
j = c.get("/api/mgr/attendance", params={"month": "2026-12"}).json()
r = {x["ext"]: x for x in j["rows"]}
ok(set(r) == {"201", "202"}, "الموقوف مش ظاهر")
ok(j["workdays"] == 22 and j["counted"] == 2, "22 يوم شغل في ديسمبر (من غير 3 ديسمبر الأجازة) · عدّى منهم 1 و2 ديسمبر")
ok(r["201"]["days"]["2026-12-01"]["first"] == "08:55" and r["201"]["days"]["2026-12-01"]["n"] == 2, "أول مكالمة = الأبدر في اليوم")
ok("2026-12-03" not in r["201"]["days"], "مكالمة جاية فايتة مش بتتحسب حضور")
ok(r["201"]["present"] == 2 and r["201"]["absent"] == 0, "علي حضر 1 و2 ومفيش غياب")
ok(r["202"]["absent"] == 1 and r["202"]["absentDays"] == ["2026-12-02"], "دينا غابت 2 ديسمبر")
ok(r["201"]["extraDays"] == ["2026-12-05"], "السبت اللي اشتغل فيه = يوم إضافي")
ok(r["201"]["avgStart"] == "09:42", "متوسط أول مكالمة (08:55 و10:30)")
ok(r["201"]["mode"] == "online" and r["201"]["dayRate"] == 200.0 and r["201"]["deduction"] == 0 and r["201"]["net"] == 4400, "قيمة اليوم = 4400 ÷ 22")
ok(j["days"][2]["holiday"] == "اليوم الوطني" and not j["days"][2]["work"], "الأجازة الرسمية مش يوم شغل")
j2 = c.get("/api/mgr/attendance", params={"month": "2026-12", "mode": "online"}).json()
ok([x["ext"] for x in j2["rows"]] == ["201"], "فلتر الأونلاين")
M.CTX["scope"] = lambda: {"exts": {202}}
j3 = c.get("/api/mgr/attendance", params={"month": "2026-12"}).json()
ok([x["ext"] for x in j3["rows"]] == ["202"] and j3["rows"][0]["salary"] is None and not j3["admin"], "قائد الفريق: فريقه بس ومن غير رواتب")
ok(c.get("/api/mgr/attendance", params={"month": "2026-13"}).status_code == 400 and c.get("/api/mgr/attendance", params={"month": "xx"}).status_code == 422, "شهر غلط مرفوض")

HR.CTX["dir"] = Path(tempfile.mkdtemp())
a2 = FastAPI(); a2.include_router(HR.router); h = TestClient(a2)
ok(h.put("/api/hr", json={"reps": {"201": {"mode": "online", "salary": "5000"}, "x": {}}}).json()["reps"] == {"201": {"mode": "online", "salary": 5000.0}}, "حفظ نوع الشغل والراتب")
ok(h.put("/api/hr", json={"reps": {"201": {"mode": "online", "salary": -1}}}).status_code == 400, "راتب سالب مرفوض")
ok(oct((HR.CTX["dir"] / "hr.json").stat().st_mode)[-3:] == "600", "ملف الرواتب 600")
app_src = (Path(__file__).resolve().parents[1] / "server/app.py").read_text(encoding="utf-8")
ok('path.startswith("/api/hr") or (LEADER_DENY' in app_src and '"/api/netq", "/api/hr"' in app_src, "قادة الفرق والمناديب ممنوعين من /api/hr")
print("ALL OK")
