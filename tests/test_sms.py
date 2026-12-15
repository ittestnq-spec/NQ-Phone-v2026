"""📩 رسايل الشرايح: الاستقبال من Dinstar، البورت → التحويلة، منع التكرار، الموظف يشوف شريحته بس، والقائد فريقه بس"""
import base64, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import sms as S  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

scope = {"v": None}
devs = [{"no": 1, "name": "جهاز 1", "exts": ["100", "101", "102", "103"]},
        {"no": 5, "name": "جهاز 5", "exts": [str(201 + i) for i in range(16)]}]
S.CTX.update(dir=Path(tempfile.mkdtemp()), devices=lambda: devs, names=lambda: {"201": "Ali", "101": "Omar"},
             scope=lambda: scope["v"], check_ext=lambda e, p: p == "pw" + e)
app = FastAPI(); app.include_router(S.router); c = TestClient(app)
ok = lambda cond, m: print(("PASS " if cond else "FAIL ") + m) or (cond or sys.exit(1))

push = {"sn": "a-b", "sms_num": 2, "sms": [
    {"incoming_sms_id": 7, "port": 0, "number": "AlRajhi", "timestamp": "2026-12-15 08:00:00", "text": "كود التفعيل 1234"},
    {"incoming_sms_id": 8, "port": 3, "number": "+966500000000", "timestamp": "2026-12-15 08:01:00", "text": "Hello"}]}
ok(S.ingest(2, push) == 2, "two messages stored")
ok(S.ingest(2, push) == 0, "re-sent push not duplicated")
ok(S.ingest(1, {"register": [{"port": 1, "status": "up"}]}) == 0, "SIM status event is not an SMS")
ok(S.ingest(1, {"sms": [{"port": 1, "number": "x", "encoding": "base64",
                          "text": base64.b64encode("مرحبا".encode()).decode()}]}) == 1, "base64 text decoded")
items = S._load()
ok(items[-1]["ext"] == "201" and items[-2]["ext"] == "204", "port 0 → 201, port 3 → 204 on device 5")
ok(items[0]["ext"] == "101" and items[0]["text"] == "مرحبا", "device 1 port 1 → 101")

red = S.redact(push)
ok("كود" not in str(red) and red["sms"][0]["number"] == "AlRajhi", "event log hides the text")

# الموظف: شريحته بس + مقروء
ok(c.post("/app/sms", json={"ext": "201", "password": "bad"}).status_code == 401, "wrong password rejected")
r = c.post("/app/sms", json={"ext": "201", "password": "pw201"}).json()
ok(len(r["items"]) == 1 and r["items"][0]["from"] == "AlRajhi" and r["unread"] == 1, "employee sees only own SIM")
ok(c.post("/app/sms", json={"ext": "201", "password": "pw201", "action": "read"}).json()["unread"] == 0, "mark read")
ok(c.post("/app/sms", json={"ext": "204", "password": "pw204"}).json()["unread"] == 1, "others still unread")

# المدير كله، والقائد فريقه بس
ok(len(c.get("/api/sms").json()["items"]) == 3, "admin sees all")
ok(len(c.get("/api/sms", params={"q": "hello"}).json()["items"]) == 1, "search works")
scope["v"] = {"exts": {"101"}}
j = c.get("/api/sms").json()
ok(len(j["items"]) == 1 and j["items"][0]["ext"] == "101" and j["items"][0]["name"] == "Omar", "leader sees own team only")
print("ALL OK")

# من أول الرابط: الحدث بيعدّي على gw-event في app.py → الرسالة تتحفظ ونصها مايبانش في سجل الأحداث
import os  # noqa: E402
os.environ["NQ_DATA"] = tempfile.mkdtemp(); os.environ["NQ_CONF"] = tempfile.mkdtemp(); os.environ["NQ_NO_MONITOR"] = "1"
import importlib  # noqa: E402
import app as A  # noqa: E402
import ops as O  # noqa: E402
importlib.reload(S)
O.CTX["on_sms"], O.CTX["redact_sms"] = S.ingest, S.redact
S.CTX.update(dir=Path(tempfile.mkdtemp()), devices=lambda: devs, names=lambda: {}, scope=lambda: None)
ac = TestClient(A.app)
r = ac.post("/app/gw-event", params={"d": "2", "k": O.gw_key()}, json=push)
ok(r.status_code == 200 and r.json().get("error_code") == 200 and r.json().get("sms") == 2, "gw-event stores SMS and answers error_code 200")
ok("كود" not in str(O._jload("gw_events.json", [])), "event log has no SMS text")
ok(len(S._load()) == 2, "messages saved through the real endpoint")
print("ALL OK (endpoint)")

# 4.60: الجهاز بيبعت صندوقه القديم كله مرة واحدة (أكبر من 20KB) + سطر جديد جوه النص
big = {"sn": "x", "sms": [{"incoming_sms_id": i, "port": 1, "number": "Bank", "timestamp": f"2026-11-{i % 28 + 1:02d}",
                           "text": ("رسالة طويلة " * 40) + str(i)} for i in range(120)]}
raw = __import__("json").dumps(big, ensure_ascii=False).replace("\\n", "\n")
ok(len(raw.encode()) > 20000, "backlog push is bigger than the old 20KB cut")
r = ac.post("/app/gw-event", params={"d": "2", "k": O.gw_key()}, content=raw.encode(), headers={"Content-Type": "application/json"})
ok(r.json().get("sms") == 120, "big backlog fully stored")
r = ac.post("/app/gw-event", params={"d": "2", "k": O.gw_key()},
            content='{"sms":[{"port":2,"number":"STC","text":"سطر\nتاني"}]}'.encode(), headers={"Content-Type": "application/json"})
ok(r.json().get("sms") == 1, "raw newline inside text accepted")
ok("رسالة طويلة" not in str(O._jload("gw_events.json", [])), "big push text not in event log")
print("ALL OK (4.60)")

# 4.61: رقم الخط جنب كل رسالة — من حالة الشرايح أو من بيانات الموظف
S.CTX.update(lines=lambda: {})
S.ingest(2, {"sn": "x", "register": [{"port": 1, "number": "966566152702", "status": "up"}]})
app2 = FastAPI(); app2.include_router(S.router); c2 = TestClient(app2)
S.ingest(2, {"sms": [{"port": 1, "number": "STC", "text": "line test"}]})
j = c2.get("/api/sms", params={"q": "line test"}).json()
ok(j["items"][0]["line"] == "0566152702" and j["items"][0]["ext"] == "202", "SIM number from register event shown as 05…")
S.CTX.update(lines=lambda: {"202": "+966500000001"}, check_ext=lambda e, p: p == "pw" + e)
ok(c2.get("/api/sms", params={"q": "0500000001"}).json()["items"][0]["line"] == "0500000001", "employee line wins + searchable")
ok(c2.post("/app/sms", json={"ext": "202", "password": "pw202"}).json()["line"] == "0500000001", "app gets own line number")
print("ALL OK (4.61)")
