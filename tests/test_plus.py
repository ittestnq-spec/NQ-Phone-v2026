"""4.52 — NQ Plus: TURN، دمج «رجّع المكالمة»، Power Dialer، ملف العميل، المكالمة المتوترة، الطابور،
التقرير الأسبوعي، جودة الشبكة، المهام من التحليل، المدرّب، الاعتراضات، أنسب وقت."""
import os, sys, tempfile, json, time, base64, hmac, hashlib, datetime as dt
os.environ["NQ_DATA"] = tempfile.mkdtemp(); os.environ["NQ_CONF"] = tempfile.mkdtemp()
os.environ["NQ_NO_MONITOR"] = "1"
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "server"))
import app as A
from fastapi.testclient import TestClient

P = A.PLUS
P.CTX["check_ext"] = lambda e, p: p == "good"
c = TestClient(A.app)


def ok(c_, m):
    print(("PASS " if c_ else "FAIL ") + m); assert c_


U = dt.timezone.utc
def iso(t): return t.astimezone(U).isoformat()


# ---------- TURN
os.environ.pop("NQ_TURN_SECRET", None)
r = c.post("/app/turn", json={"ext": "101", "password": "good"})
ok(r.status_code == 200 and r.json()["turn"] is False and r.json()["iceServers"], "TURN مش متظبط → STUN بس")
ok(c.post("/app/turn", json={"ext": "101", "password": "bad"}).status_code == 401, "TURN محتاج باسورد التحويلة")
os.environ["NQ_TURN_SECRET"] = "s3cret"; os.environ["NQ_HOST"] = "pbx.example.com"
j = c.post("/app/turn", json={"ext": "101", "password": "good"}).json()
t = [x for x in j["iceServers"] if "username" in x][0]
exp = base64.b64encode(hmac.new(b"s3cret", t["username"].encode(), hashlib.sha1).digest()).decode()
ok(j["turn"] and t["credential"] == exp and t["username"].endswith(":101"), "بيانات TURN بصيغة coturn (HMAC)")
ok(any("pbx.example.com:3478?transport=udp" in u for u in t["urls"]) and any(u.startswith("turns:") for u in t["urls"]), "TURN udp/tcp/tls")
ok(c.get("/app/ping").json()["t"] > 0, "ping")

# ---------- رجّع المكالمة = مكالمة واحدة
base = dt.datetime.now(U).replace(microsecond=0) - dt.timedelta(hours=1)
calls = [
    {"id": "a", "time": iso(base), "ext": 101, "dir": "out", "status": "تم الرد", "talkSec": 120, "ringSec": 10, "number": "0501112222", "rec": "r1", "hasRecording": True},
    {"id": "b", "time": iso(base + dt.timedelta(seconds=150)), "ext": 101, "dir": "out", "status": "تم الرد", "talkSec": 200, "ringSec": 5, "number": "0501112222", "rec": "r2", "hasRecording": True},
    {"id": "x", "time": iso(base + dt.timedelta(seconds=160)), "ext": 102, "dir": "out", "status": "تم الرد", "talkSec": 50, "ringSec": 5, "number": "0501112222"},
]
ok(P.merge([dict(x) for x in calls]) == [dict(x) for x in calls], "من غير ضغطة «رجّع» مفيش دمج")
P._jsave("links.json", [{"ext": "101", "num": "501112222", "ts": (base + dt.timedelta(seconds=145)).timestamp(), "at": ""}])
m = P.merge([dict(x) for x in calls])
ok(len(m) == 2 and m[0]["id"] == "a" and m[0]["talkSec"] == 320 and m[0]["reconnected"] == 1, "المكالمتين بقوا مكالمة واحدة (320 ث)")
ok([p["rec"] for p in m[0]["parts"]] == ["r1", "r2"], "التسجيلين موجودين")
ok(any(x["id"] == "x" for x in m), "مكالمة تحويلة تانية لنفس الرقم مااتلمستش")
far = [dict(x) for x in calls]; far[1]["time"] = iso(base + dt.timedelta(minutes=30))
P._jsave("links.json", [{"ext": "101", "num": "501112222", "ts": (base + dt.timedelta(minutes=30)).timestamp() - 5, "at": ""}])
ok(len(P.merge(far)) == 3, "لو بعد القطع بأكتر من 5 دقايق مابتتدمجش")
r = c.post("/app/link", json={"ext": "101", "password": "good", "number": "0501112222"})
ok(r.status_code == 200 and len(P._links()) == 2, "التليفون بيسجّل «رجّع المكالمة»")

# ---------- أنسب وقت
tz = A.TZ
hist = []
d0 = dt.datetime.now(tz).replace(hour=19, minute=0, second=0, microsecond=0) - dt.timedelta(days=3)
for i in range(3):
    hist.append({"time": iso(d0 - dt.timedelta(days=i)), "ext": 101, "dir": "out", "status": "تم الرد", "talkSec": 60, "number": "0559998888"})
    hist.append({"time": iso(d0.replace(hour=11) - dt.timedelta(days=i)), "ext": 101, "dir": "out", "status": "لم يرد", "talkSec": 0, "number": "0559998888"})
for i in range(8):
    hist.append({"time": iso(d0.replace(hour=9) - dt.timedelta(days=i)), "ext": 102, "dir": "out", "status": "تم الرد", "talkSec": 40, "number": f"05000000{i:02d}"})
P.CTX["calls"] = lambda a, b: hist
P.STATE["best"] = (0, None)
P.best_index(wait=True)
b = P.best_for("0559998888")
ok(b and b["basis"] == "own" and "6" in b["slot"] and b["rate"] == 100, "أنسب وقت للعميل من تاريخه: %s" % b)
g = P.best_for("0511111111")
ok(g and g["basis"] == "all" and "8" in g["slot"], "عميل جديد → أنسب وقت عام: %s" % g)
ok(len(P.api_besttime()["slots"]) == 7, "خريطة أوقات الرد")

# ---------- الاعتراضات + المدرّب + المهام من التحليل
ad = A.ANALYSIS_DIR; ad.mkdir(parents=True, exist_ok=True)
today = dt.datetime.now(tz).strftime("%Y-%m-%d")
def an(name, ext, objs, tasks=None, crit=None):
    (ad / (name + ".json")).write_text(json.dumps({"meta": {"extension": ext, "number": "0501234567", "time": today + " 10:00"},
        "analysis": {"objections": objs, "follow_up_tasks": tasks or [], "summary": "اتفقنا على عرض سعر", "outcome": "متابعة",
                     "criteria": crit or [{"name": "الرد على الاعتراضات", "score": 3, "improvement": "اسأل عن السبب قبل ما ترد"}],
                     "coaching_tip": "اسأل أسئلة مفتوحة"}}, ensure_ascii=False), encoding="utf-8")
an("c1", "101", [{"objection": "السعر غالي عليا", "resolved": True, "how": "قسّطنا المبلغ على 3 شهور"}, {"objection": "عندي برنامج تاني", "resolved": False}],
   [{"task": "ابعت عرض السعر", "due": "بكرة"}])
an("c2", "101", [{"objection": "الأسعار عالية", "resolved": False}])
an("c3", "102", [{"objection": "هفكر وأرد عليك", "resolved": False}, {"objection": "غالي", "resolved": True, "how": "قارنّا بتكلفة الموظف"}])
o = P.objections(30)
ok(o["total"] == 5 and o["rows"][0]["cat"] == "💰 السعر غالي" and o["rows"][0]["count"] == 3, "الاعتراض الأكتر تكرار: السعر (3)")
ok(o["rows"][0]["resolvedPct"] == 67 and o["rows"][0]["answers"], "نسبة اللي اتحل + أحسن ردود")
ok(P.obj_cat("مش محتاج حاجة دلوقتي") in ("🙅 مش محتاج", "🤔 هفكر / مش دلوقتي") and P.obj_cat("كلام غريب") == "💬 أخرى", "التصنيف")
tip = P.coach_tip("101")
ok(tip["focus"] == "الرد على الاعتراضات" and "السبب" in tip["text"], "نصيحة اليوم من أضعف بند: %s" % tip)
r = c.post("/app/coach", json={"ext": "101", "password": "good", "action": "drill", "messages": []})
ok(r.status_code == 200 and r.json()["ok"] is False and "nq-setkey" in r.json()["msg"], "التمرين من غير مفتاح Claude بيقول السبب")
base_d = dt.date(2026, 12, 13)
ok(P.due_date("بكرة", base_d) == "2026-12-14" and P.due_date("2026-12-20", base_d) == "2026-12-20"
   and P.due_date("الأسبوع الجاي", base_d) == "2026-12-20" and P.due_date(None, base_d) == "2026-12-15", "تاريخ المهمة")
ok(P.due_date("يوم الخميس", base_d) == "2026-12-17", "يوم الخميس الجاي")
added = []
P.CTX["todo_add"] = lambda e, d, t: added.append((e, d, t))
n = P.ai_followup_pass()
ok(n == 3 and added and added[0][0] == "101" and "عرض السعر" in added[0][2], "مهمة التحليل راحت «مهامي» عند الموظف: %s" % added)
ok(P.ai_followup_pass() == 0, "مابتتكررش")
A._todo_add("101", today, "🤖 تجربة"); A._todo_add("101", today, "🤖 تجربة")
ok(len([x for x in A.TODO._load("101")[today] if x["text"] == "🤖 تجربة"]) == 1, "_todo_add بيكتب في مهام التطبيق ومن غير تكرار")

# ---------- المكالمة المتوترة
alerts = []
P.CTX["raise_alert"] = lambda k, t, l="bad": alerts.append((k, t))
r = c.post("/app/tense", json={"ext": "101", "password": "good", "number": "0501234567", "score": 80, "why": "صوت العميل عالي ومقاطعات"})
ok(r.status_code == 200 and alerts and alerts[0][0] == "tense:101", "تنبيه للمدير")
c.post("/app/tense", json={"ext": "101", "password": "good", "number": "0501234567", "score": 90})
ok(len(alerts) == 1, "مفيش تكرار للتنبيه خلال 10 دقايق")
ok(P.tense_of("101")["score"] == 90 and P.api_tense()[0]["ext"] == "101", "علامة في «المكالمات دلوقتي»")
c.post("/app/tense/clear", json={"ext": "101", "password": "good"})
ok(P.tense_of("101") is None, "بتتشال لما المكالمة تخلص")

# ---------- الطابور: طلبات «كلّمني تاني»
db = {"NQCB": {str(int(time.time())): "+966501112233"}}
def ast(cmd):
    if cmd == "database show NQCB":
        return "\n".join(f"/NQCB/{k}  : {v}" for k, v in db["NQCB"].items()) + "\n1 results found."
    if cmd.startswith("database del NQCB "):
        db["NQCB"].pop(cmd.split()[-1], None)
    return ""
P.CTX["asterisk"] = ast
ok(P.pull_queue_callbacks() == 1 and not db["NQCB"] and P.cb_requested("0501112233"), "طلب «كلّمني تاني» اتسحب من السنترال")

# ---------- Power Dialer
P.CTX["callbacks"] = lambda: [{"number": "0501112233", "ext": "101", "missed": 2, "waitMin": 30, "customer": "شركة أ"},
                              {"number": "0507776666", "ext": "101", "missed": 1, "waitMin": 5},
                              {"number": "0500000000", "ext": "105", "missed": 1, "waitMin": 5}]
P.CTX["followups"] = lambda e: [{"number": "0503334444", "customer": "ب", "late": 2, "summary": "ابعت العقد"}]
j = c.post("/app/dialer", json={"ext": "101", "password": "good", "extra": ["0509990000", "0507776666"]}).json()
nums = [x["number"] for x in j["items"]]
ok(nums == ["0501112233", "0507776666", "0503334444", "0509990000"], "ترتيب القايمة: طلب اتصال ← فائتة ← متابعة ← قايمتي (من غير تكرار): %s" % nums)
ok(j["items"][0]["why"].startswith("📞") and j["wrap"] == 10, "سبب كل رقم + وقت بين المكالمات")

# ---------- ملف العميل من NQ ERP
P.CTX["crm_on"] = lambda: False
ok(c.post("/app/erp-file", json={"ext": "101", "password": "good", "number": "0501234567"}).json()["ok"] is False, "من غير ربط ERP بيقول السبب")
P._ERP_CACHE.clear()
P.CTX["crm_on"] = lambda: True
P.CTX["crm_full"] = lambda n: {"id": 77, "name": "مؤسسة النور", "potential": False}
def crm_get(path, params):
    if "invoices" in path:
        return {"data": {"items": [{"invoiceNumber": "INV-9", "invoiceDate": "2026-12-01T00:00", "netAmount": 1500.5, "status": "مدفوعة"}]}}
    if "complaints" in path:
        raise A.HTTPException(404, "مش موجود")
    return []
P.CTX["crm_get"] = crm_get
j = c.post("/app/erp-file", json={"ext": "101", "password": "good", "number": "0509876543"}).json()
ok(j["found"] and j["sections"]["invoices"][0] == {"no": "INV-9", "date": "2026-12-01", "amount": "1500.5", "status": "مدفوعة"}, "الفواتير من NQ ERP")
ok("complaints" in j["errors"] and j["sections"]["contracts"] == [], "مسار مش موجود مابيوقعش الباقي")

# ---------- جودة الشبكة
now = dt.datetime.now(U).isoformat()
P.CTX["diag_read"] = lambda d: [
    {"t": now, "ext": "101", "k": "call", "d": {"ans": 1, "q": {"mos": 4.3, "rtt": 90, "loss": 0.2, "jit": 8}}},
    {"t": now, "ext": "102", "k": "call_bad", "d": {"ans": 1, "q": {"mos": 2.4, "rtt": 420, "loss": 6, "jit": 60}}},
    {"t": now, "ext": "102", "k": "ws_down"}, {"t": now, "ext": "102", "k": "ice_drop"},
    {"t": now, "ext": "102", "k": "netcheck", "d": {"grade": "ضعيف", "rtt": 380}}]
q = P.netq(7)
ok(q["rows"][0]["ext"] == "102" and q["rows"][0]["grade"] in ("ضعيف", "وحش") and "فقد" in q["rows"][0]["advice"], "الأضعف فوق ومعاه النصيحة")
ok(q["rows"][1]["grade"] == "ممتاز" and q["kpi"]["calls"] == 2 and q["kpi"]["bad"] == 1, "المؤشرات")
ok(q["rows"][0]["net"]["grade"] == "ضعيف", "آخر فحص نت")

# ---------- التقرير الأسبوعي
sent = {}
P.CTX.update(tg_send=lambda t: sent.setdefault("tg", t) or True, mail_ready=lambda: False,
             wa_send=lambda ph, e, b: sent.setdefault("wa", (ph, b)))
P.CTX["calls"] = lambda a, b: calls
txt = P.weekly_text()
ok("التقرير الأسبوعي" in txt and "صادرة 3" in txt and "السعر" in txt, "نص التقرير")
P._jsave("plus.json", {"weeklyWa": ["+966 50 000 1111"], "weeklyTpl": "weekly_report"})
res = P.send_weekly()
ok(res["telegram"] and res["wa"] == ["966500001111"] and sent["wa"][1]["template"]["name"] == "weekly_report", "تليجرام + واتساب بالقالب")
thu = dt.datetime(2026, 12, 17, 18, 0, tzinfo=tz)
ok(P.weekly_due(thu) and not P.weekly_due(thu.replace(hour=9)) and not P.weekly_due(thu - dt.timedelta(days=1)), "ميعاده الخميس بعد 5")

# ---------- الإعدادات
ok(c.get("/api/plus/settings").status_code == 401, "إعدادات اللوحة محتاجة دخول")
r = c.put("/app/../api/plus/settings", json={})
s = P.settings(); ok(s["linkMin"] == 5 and s["erp"]["invoices"].startswith("/api/"), "الافتراضي")

# ---------- ops: علامة المتوترة + طلب الاتصال
src = (A.Path(A.__file__).parent / "ops.py").read_text(encoding="utf-8")
ok('"tense":' in src and '"requested":' in src, "ops.live/callbacks فيها العلامات الجديدة")
print("ALL OK")
