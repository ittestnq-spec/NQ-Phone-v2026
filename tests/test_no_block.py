"""السيرفر مايعلّقش: التحقق من التحويلة (قاعدة بيانات السنترال) بيحصل بره الـ event loop،
وتاريخ الملكية (استعلام 6 شهور) بيتحدّث مرة واحدة بس مهما كان عدد الطلبات"""
import sys, time, asyncio, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402
import remotedial as RD  # noqa: E402
import ownership as OWN  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or sys.exit(1))

def slow_check(e, p):
    time.sleep(1.0)   # قاعدة البيانات بطيئة
    return True
RD.CTX["check_ext"] = slow_check
app = FastAPI(); app.include_router(RD.router)

async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        t = time.time()
        rs = await asyncio.gather(*[c.post("/app/rdial/status", json={"ext": "201", "password": "x"}) for _ in range(6)])
        return time.time() - t, [r.status_code for r in rs]
dt_, codes = asyncio.run(main())
ok(codes == [200] * 6, "all answered")
ok(dt_ < 3.0, f"6 slow auths in parallel took {dt_:.1f}s (event loop not blocked)")

n = {"v": 0}
def heavy(a, b):
    n["v"] += 1; time.sleep(0.5); return [{"number": "0551234567", "ext": 201, "time": "2026-12-16T08:00:00+00:00", "dir": "out", "status": "تم الرد"}]
OWN.CTX["calls"] = heavy
OWN._history()   # أول تحميل
OWN._CACHE["at"] = 0.001   # قديم
ths = [threading.Thread(target=OWN._history) for _ in range(10)]
[t.start() for t in ths]; [t.join() for t in ths]
ok(n["v"] == 2, f"history refreshed once for 10 parallel requests (queries={n['v']})")
print("ALL OK")

# 4.67: حساب المكالمات (calls_c) مرة واحدة بس مهما كان عدد المناديب اللي بيسألوا مع بعض
import datetime as dt  # noqa: E402
import ops as O  # noqa: E402
m = {"v": 0}
def heavy_calls(a, b):
    m["v"] += 1; time.sleep(0.6); return [{"id": m["v"]}]
O.CTX["calls"] = heavy_calls
d2 = dt.date(2026, 12, 16); d1 = d2 - dt.timedelta(days=45)
res = []
ths = [threading.Thread(target=lambda: res.append(O.calls_c(d1, d2))) for _ in range(20)]
t0 = time.time(); [t.start() for t in ths]; [t.join() for t in ths]
ok(m["v"] == 1 and len(res) == 20, f"20 parallel first loads → 1 heavy query (got {m['v']})")
O._CC[(d1, d2)] = (time.time() - 999, [{"id": "old"}])   # قديم
res.clear()
ths = [threading.Thread(target=lambda: res.append(O.calls_c(d1, d2))) for _ in range(20)]
[t.start() for t in ths]; [t.join() for t in ths]
ok(m["v"] == 2, f"stale cache: 1 refresh for 20 requests (total {m['v']})")
ok(sum(1 for r in res if r == [{"id": "old"}]) >= 15, "others served the old copy instantly")
print("ALL OK (4.67)")
