"""الأرقام المحفوظة: نسخة على السيرفر لكل تحويلة + استرجاع من ملخصات المكالمات لو مفيش نسخة"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import book as B  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))
notes = [{"ext": "110", "number": "0551234567", "customer": "شركة النهل", "started": "2026-12-10T08:00:00Z"},
         {"ext": "110", "number": "0551234567", "customer": "النهل للتجارة", "started": "2026-12-12T08:00:00Z"},
         {"ext": "111", "number": "0559999999", "customer": "عميل زميل", "started": "2026-12-12T08:00:00Z"},
         {"ext": "110", "number": "0500000000", "customer": "", "started": "2026-12-12T08:00:00Z"}]
B.CTX.update(dir=Path(tempfile.mkdtemp()), check_ext=lambda e, p: p == "pw" + e, notes=lambda a, b: notes)
app = FastAPI(); app.include_router(B.router); c = TestClient(app)
ok(c.post("/app/book", json={"ext": "110", "password": "bad"}).status_code == 401, "wrong password")
j = c.post("/app/book", json={"ext": "110", "password": "pw110"}).json()
ok(j["book"] is None and list(j["fromNotes"]) == ["551234567"] and j["fromNotes"]["551234567"]["name"] == "النهل للتجارة",
   "no backup yet → latest customer names from OWN summaries only")
c.post("/app/book", json={"ext": "110", "password": "pw110", "action": "put",
                          "book": {"551234567": {"number": "0551234567", "name": "النهل", "at": 5}, "x": {"number": "12", "name": "short"}}})
j = c.post("/app/book", json={"ext": "110", "password": "pw110"}).json()
ok(list(j["book"]) == ["551234567"] and j["book"]["551234567"]["name"] == "النهل", "backup saved and cleaned")
ok(c.post("/app/book", json={"ext": "111", "password": "pw111"}).json()["book"] is None, "each extension has its own book")
print("ALL OK")
