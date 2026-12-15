"""4.65 — إجبار التحديث: آخر نسخة + مهلة البناء + إعدادات الآيفون والمدير بس"""
import sys, tempfile, json, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import clientver as C  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))
d, a = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
(a / "client_versions.json").write_text(json.dumps({"android": "7.0.29", "windows": "2.8.5"}))
scope = {"v": None}
C.CTX.update(dir=d, app=a, scope=lambda: scope["v"])
app = FastAPI(); app.include_router(C.router); c = TestClient(app)

j = c.get("/app/client-version").json()
ok(j["android"]["latest"] == "7.0.29" and not j["android"]["active"], "new version waits for the build grace period")
ok(j["android"]["url"].endswith("/NQPhone.apk") and j["windows"]["url"].endswith("/NQ-Phone-Setup.exe"), "download links")
seen = json.loads((d / "client_seen.json").read_text())
for k in seen: seen[k]["since"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=30)).isoformat()
(d / "client_seen.json").write_text(json.dumps(seen))
j = c.get("/app/client-version").json()
ok(j["android"]["active"] and j["windows"]["active"] and not j["ios"]["active"], "after grace: android+windows enforced, iOS not until set")
(a / "client_versions.json").write_text(json.dumps({"android": "7.0.30", "windows": "2.8.5"}))
ok(not c.get("/app/client-version").json()["android"]["active"], "newer version restarts the grace period")
ok(c.put("/api/client-update", json={"iosMin": "abc"}).status_code == 400, "bad iOS version rejected")
ok(c.put("/api/client-update", json={"iosMin": "1.1.0", "iosUrl": "https://testflight.apple.com/join/x"}).json()["info"]["ios"]["active"], "iOS enforced after admin sets it")
ok(not c.put("/api/client-update", json={"enforce": False}).json()["info"]["windows"]["active"], "admin can switch it all off")
scope["v"] = {"exts": {"201"}}
ok(c.put("/api/client-update", json={"enforce": True}).status_code == 403, "non-admin cannot change it")
ok(C.vkey("Win 2.8.5 · 4.63") == (2, 8, 5) and C.vkey("v7.0.28") == (7, 0, 28), "version parsing")
print("ALL OK")
