"""NQ Admin — ملخص المناديب: الصادرة / أكتر من دقيقتين / اترد عليها / نسبة التارجت + الصلاحيات"""
import sys, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import mgr as M  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))
calls = ([{"ext": 201, "dir": "out", "status": "تم الرد", "talkSec": 150}] * 30 +
         [{"ext": 201, "dir": "out", "status": "تم الرد", "talkSec": 40}] * 20 +
         [{"ext": 201, "dir": "out", "status": "لم يرد", "talkSec": 0}] * 10 +
         [{"ext": 201, "dir": "in", "status": "تم الرد", "talkSec": 300}] * 5 +
         [{"ext": 202, "dir": "out", "status": "تم الرد", "talkSec": 200}] * 120)
scope = {"v": None}
M.CTX.update(calls=lambda a, b: calls, reps=lambda: [{"id": 201, "name": "Ali"}, {"id": 202, "name": "Dina"}, {"id": 203, "name": "Off", "suspended": "x"}],
             teams=lambda: {"teams": [{"id": "t1", "name": "الفريق 1"}], "assign": {"201": "t1"}},
             scope=lambda: scope["v"], workdays=lambda a, b: 1)
app = FastAPI(); app.include_router(M.router); c = TestClient(app)
j = c.get("/api/mgr/summary", params={"from": "2026-12-16", "to": "2026-12-16"}).json()
r = {x["ext"]: x for x in j["rows"]}
ok(set(r) == {"201", "202"}, "suspended rep hidden")
ok(r["201"]["out"] == 60 and r["201"]["answered"] == 50 and r["201"]["long"] == 30, "outgoing / answered / >2min (incoming not counted)")
ok(r["201"]["pct"] == 50.0 and r["202"]["pct"] == 120.0 and j["rows"][0]["ext"] == "202", "target % of 100 answered/day, sorted")
ok(r["201"]["team"] == "الفريق 1", "team name")
ok(j["total"]["pct"] == 85.0 and j["total"]["target"] == 200, "totals")
M.CTX["workdays"] = lambda a, b: 22
ok(c.get("/api/mgr/summary", params={"from": "2026-12-01", "to": "2026-12-31", "perDay": 50}).json()["rows"][0]["target"] == 1100, "monthly target = per day × workdays")
scope["v"] = {"exts": {201}}
ok([x["ext"] for x in c.get("/api/mgr/summary", params={"from": "2026-12-16", "to": "2026-12-16"}).json()["rows"]] == ["201"], "leader/rep sees own scope only")
ok(c.get("/api/mgr/summary", params={"from": "2026-12-16", "to": "2025-01-01"}).status_code == 400, "bad range rejected")
print("ALL OK")
