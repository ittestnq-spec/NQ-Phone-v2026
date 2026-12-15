"""4.63 — المندوب يسمع تسجيلات مكالماته هو بس من التطبيق"""
import sys, tempfile, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import rep_portal as P  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))
d = Path(tempfile.mkdtemp()); f = d / "a.mp3"; f.write_bytes(b"ID3fake-audio")
now = dt.datetime.now(P.CTX["tz"]).isoformat()
calls = [{"id": "111.1", "ext": 201, "time": now}, {"id": "222.2", "ext": 202, "time": now}]
P.CTX.update(check_ext=lambda e, p: p == "pw" + e, calls=lambda a, b: calls, rec_file=lambda cid: f)
app = FastAPI(); app.include_router(P.router); c = TestClient(app)
r = c.post("/app/recording", json={"ext": "201", "password": "pw201", "id": "111.1"})
ok(r.status_code == 200 and r.content == b"ID3fake-audio" and r.headers["content-type"] == "audio/mpeg", "rep hears own call")
ok(c.post("/app/recording", json={"ext": "201", "password": "pw201", "id": "222.2"}).status_code == 404, "another rep's call refused")
ok(c.post("/app/recording", json={"ext": "201", "password": "bad", "id": "111.1"}).status_code == 401, "wrong password refused")
ok(c.post("/app/recording", json={"ext": "201", "password": "pw201", "id": "999"}).status_code == 404, "unknown call refused")
print("ALL OK")
