"""NQ Plus (4.52) — مميزات جودة المكالمات والإنتاجية والإدارة والذكاء الاصطناعي.

كل حاجة هنا «آمنة افتراضيًا»: لو حاجة مش متظبطة (TURN، مسارات NQ ERP، قالب واتساب، مفتاح Claude)
الميزة بتقف لوحدها وبتقول السبب بالعربي — مفيش حاجة بتكسر شغل المكالمات.

1) TURN       : /app/turn   — بيانات دخول مؤقتة (HMAC، صلاحية ساعات) لسيرفر coturn على نفس السيرفر.
2) رجّع المكالمة: /app/link   — التليفون بيبلّغ إن المكالمة دي تكملة لمكالمة اتقطعت → merge() بيدمجهم مكالمة واحدة.
3) Power Dialer: /app/dialer — قايمة اتصال اليوم (فائتة + متابعات متأخرة + طلبات اتصال من الطابور).
4) ملف العميل  : /app/erp-file — من NQ ERP: البيانات + الفواتير + العقود + الشكاوى + آخر زيارة (المسارات من الإعدادات).
5) مكالمة متوترة: /app/tense — التليفون بيبلّغ → تنبيه للمدير + علامة في «المكالمات دلوقتي» عشان يسمع/يهمس.
6) الطابور     : طلبات «كلّمني تاني» من السنترال (AstDB NQCB) → أولوية في الفائتة.
7) تقرير أسبوعي: تليجرام + إيميل + واتساب (قالب Meta معتمد).
8) جودة الشبكة : /api/netq — من أحداث صحة الأجهزة.
9) الذكاء      : ملخص المكالمة + المهمة الجاية → مهام الموظف (+ الـ CRM لو المسار متظبط)،
                 المدرّب (/app/coach)، الاعتراضات المتكررة (/api/objections)، أنسب وقت (/app/besttime).
"""
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

router = APIRouter()
CTX: dict = {
    "dir": None, "tz": None, "check_ext": None, "names": None, "scope": None,
    "calls": None,          # (d1, d2) -> مكالمات من غير فلترة النطاق
    "analysis_dir": None,
    "asterisk": None, "raise_alert": None, "clear_alert": None, "tg_send": None,
    "mail_send": None, "mail_ready": None, "emails": None,
    "crm_get": None, "crm_request": None, "crm_on": None, "crm_full": None,
    "followups": None, "callbacks": None, "todo_add": None, "wa_send": None, "diag_read": None,
}
HDR = {"Access-Control-Allow-Origin": "*"}
LOCK = threading.Lock()
STATE: dict = {"tense": {}, "best": (0, None), "weeklyKey": "", "aiSeen": None, "coach": {}}

DEFAULTS = {
    "turnHost": "",                 # فاضي = نفس عنوان السيرفر
    "turnPort": 3478, "turnTls": 5349, "turnTtlH": 12,
    "linkMin": 5,                   # «رجّع المكالمة» خلال كام دقيقة من القطع تتحسب نفس المكالمة
    "tense": True, "tenseCoolMin": 10,
    "weekly": True, "weeklyDay": 3, "weeklyHour": 17,   # الخميس 5 العصر (weekday: الاتنين=0)
    "weeklyWa": [], "weeklyTpl": "", "weeklyLang": "ar",
    "erp": {"invoices": "/api/v1/sales-invoices", "contracts": "/api/v1/contracts",
            "complaints": "/api/v1/complaints", "visits": "/api/v1/crm-appointments", "param": "customerId"},
    "aiTodo": True, "aiCrmPath": "",  # مسار ملاحظات العميل في NQ ERP (POST) — فاضي = المهام عندنا بس
    "coach": True, "dialerWrap": 10,
}


# ------------------------------------------------------------------ أدوات
def _p(name) -> Path:
    d = Path(CTX["dir"])
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def _jload(name, default):
    try:
        return json.loads(_p(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _jsave(name, data):
    f = _p(name)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def settings() -> dict:
    s = {**DEFAULTS, **_jload("plus.json", {})}
    s["erp"] = {**DEFAULTS["erp"], **(s.get("erp") or {})}
    return s


def digits(n) -> str:
    return re.sub(r"\D", "", str(n or ""))[-9:]


def now() -> dt.datetime:
    return dt.datetime.now(CTX["tz"]) if CTX.get("tz") else dt.datetime.now()


def _ts(s) -> dt.datetime:
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _auth(b: dict) -> str:
    ext, pw = str(b.get("ext") or ""), str(b.get("password") or "")
    if not ext.isdigit() or not CTX["check_ext"] or not CTX["check_ext"](ext, pw):
        raise HTTPException(401, "unauthorized")
    return ext


def _names() -> dict:
    try:
        return CTX["names"]() if CTX.get("names") else {}
    except Exception:  # noqa: BLE001
        return {}


def _in_scope(ext) -> bool:
    sc = CTX["scope"]() if CTX.get("scope") else None
    return sc is None or str(ext) in sc["exts"]


async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        raise HTTPException(400, "bad json")
    if not isinstance(b, dict):
        raise HTTPException(400, "bad json")
    return b


# ------------------------------------------------------------------ 1) TURN
def turn_secret() -> str:
    return os.environ.get("NQ_TURN_SECRET", "").strip()


def turn_creds(ext: str, host: str = "") -> dict:
    """REST API بتاع coturn (use-auth-secret): اليوزر = وقت الانتهاء:التحويلة، والباسورد = HMAC-SHA1 بالسر"""
    s = settings()
    ice = [{"urls": "stun:stun.l.google.com:19302"}]
    sec = turn_secret()
    if host in ("127.0.0.1", "localhost", "::1"):     # ورا Apache: العنوان الداخلي مش ينفع للموبايل
        host = ""
    h = (s["turnHost"] or os.environ.get("NQ_HOST", "") or host).strip()
    if not sec or not h:
        return {"iceServers": ice, "turn": False}
    exp = int(time.time()) + int(s["turnTtlH"]) * 3600
    user = f"{exp}:{ext}"
    pw = base64.b64encode(hmac.new(sec.encode(), user.encode(), hashlib.sha1).digest()).decode()
    urls = [f"turn:{h}:{int(s['turnPort'])}?transport=udp", f"turn:{h}:{int(s['turnPort'])}?transport=tcp"]
    if int(s["turnTls"] or 0):
        urls.append(f"turns:{h}:{int(s['turnTls'])}?transport=tcp")
    ice = [{"urls": f"stun:{h}:{int(s['turnPort'])}"}] + ice + [{"urls": urls, "username": user, "credential": pw}]
    return {"iceServers": ice, "turn": True, "exp": exp}


@router.post("/app/turn")
async def app_turn(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].split(":")[0].strip()
    return JSONResponse(turn_creds(ext, host), headers=HDR)


@router.get("/app/ping")
def app_ping():
    """فحص النت من التليفون: بيقيس زمن الرحلة للسيرفر"""
    return JSONResponse({"t": time.time()}, headers={**HDR, "Cache-Control": "no-store"})


# ------------------------------------------------------------------ 2) رجّع المكالمة → مكالمة واحدة
def _links() -> list:
    return _jload("links.json", [])


@router.post("/app/link")
async def app_link(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)
    num = digits(b.get("number"))
    if len(num) < 7:
        raise HTTPException(400, "رقم غلط")
    with LOCK:
        items = [x for x in _links() if time.time() - x.get("ts", 0) < 40 * 86400]
        items.append({"ext": ext, "num": num, "ts": time.time(), "at": dt.datetime.now(dt.timezone.utc).isoformat(),
                      "why": str(b.get("why") or "")[:40]})
        _jsave("links.json", items[-5000:])
    return JSONResponse({"ok": True}, headers=HDR)


def merge(calls: list) -> list:
    """كل «رجّع المكالمة» بتتدمج في المكالمة اللي اتقطعت: مكالمة واحدة في السجل والتقارير والتارجت،
    ومدة الكلام بتتجمع، والتسجيلين بيفضلوا موجودين في parts"""
    links = _links()
    if not links or not calls:
        return calls
    win = int(settings()["linkMin"]) * 60
    by: dict = {}
    for c in calls:
        by.setdefault((str(c.get("ext")), digits(c.get("number"))), []).append(c)
    drop = set()
    for ln in links:
        cs = by.get((str(ln["ext"]), ln["num"]))
        if not cs or len(cs) < 2:
            continue
        cs.sort(key=lambda c: c["time"])
        lt = ln["ts"]
        # المكالمة الجديدة: أول مكالمة صادرة بدأت بعد الضغطة بـ 90 ثانية على الأكتر
        new = next((c for c in cs if c.get("dir") == "out" and -15 <= _ts(c["time"]).timestamp() - lt <= 90
                    and id(c) not in drop), None)
        if not new:
            continue
        i = cs.index(new)
        prev = next((c for c in reversed(cs[:i]) if id(c) not in drop and c.get("status") == "تم الرد"), None)
        if not prev:
            continue
        end_prev = _ts(prev["time"]).timestamp() + int(prev.get("ringSec") or 0) + int(prev.get("talkSec") or 0)
        if lt - end_prev > win:
            continue
        root = prev
        root.setdefault("parts", [{"id": prev.get("id"), "rec": prev.get("rec", ""), "talkSec": prev.get("talkSec", 0),
                                   "time": prev["time"]}])
        root["parts"].append({"id": new.get("id"), "rec": new.get("rec", ""), "talkSec": new.get("talkSec", 0),
                              "time": new["time"], "status": new.get("status")})
        root["talkSec"] = int(root.get("talkSec") or 0) + int(new.get("talkSec") or 0)
        root["reconnected"] = len(root["parts"]) - 1
        if not root.get("hasRecording") and new.get("hasRecording"):
            root.update(hasRecording=True, rec=new.get("rec", ""), analyzed=new.get("analyzed"))
        drop.add(id(new))
    return [c for c in calls if id(c) not in drop] if drop else calls


# ------------------------------------------------------------------ 3) Power Dialer
@router.post("/app/dialer")
async def app_dialer(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)

    def work():
        items, seen = [], set()

        def add(num, name, why, prio, extra=""):
            d = digits(num)
            if len(d) < 7 or d in seen:
                return
            seen.add(d)
            items.append({"number": str(num), "name": name or "", "why": why, "prio": prio, "note": extra[:160]})
        req = _cb_requests()
        try:
            for c in (CTX["callbacks"]() if CTX.get("callbacks") else []):
                if str(c.get("ext")) != ext:
                    continue
                r = digits(c.get("number")) in req
                add(c["number"], c.get("customer"), "📞 طلب يتكلّم تاني" if r else f"📵 فائتة ({c.get('missed', 1)})",
                    0 if r else 1, f"مستني من {c.get('waitMin', 0)} دقيقة")
        except Exception as e:  # noqa: BLE001
            print("dialer callbacks:", e, flush=True)
        try:
            for f in (CTX["followups"](ext) if CTX.get("followups") else []):
                add(f["number"], f.get("customer"), "🔁 متابعة" + (f" متأخرة {f['late']} يوم" if f.get("late") else " النهارده"),
                    2, f.get("summary", ""))
        except Exception as e:  # noqa: BLE001
            print("dialer followups:", e, flush=True)
        for x in b.get("extra") or []:     # أرقام لزقها الموظف بنفسه
            if isinstance(x, dict):
                add(x.get("number"), x.get("name"), "📋 من قايمتك", 3)
            else:
                add(x, "", "📋 من قايمتك", 3)
        items.sort(key=lambda x: x["prio"])
        for it in items:
            it["best"] = best_for(it["number"])
        return {"items": items[:200], "wrap": int(settings()["dialerWrap"])}
    return JSONResponse(await run_in_threadpool(work), headers=HDR)


# ------------------------------------------------------------------ 4) ملف العميل من NQ ERP
def _erp_list(path: str, params: dict) -> list:
    if not path or not CTX.get("crm_get"):
        return []
    j = CTX["crm_get"](path, params)
    if isinstance(j, dict):
        for k in ("data", "items", "result", "value"):
            v = j.get(k)
            if isinstance(v, dict):
                v = v.get("items") or v.get("data")
            if isinstance(v, list):
                return v
        return []
    return j if isinstance(j, list) else []


def _pick(r: dict, keys) -> str:
    for k in keys:
        v = r.get(k)
        if isinstance(v, dict):
            v = v.get("name") or v.get("arName")
        if v not in (None, ""):
            return str(v)
    return ""


_ROW = {
    "invoices": (("invoiceNumber", "number", "code", "serial", "id"), ("invoiceDate", "date", "createdAt"),
                 ("netAmount", "totalAmount", "total", "amount", "net"), ("status", "paymentStatus", "state")),
    "contracts": (("contractNumber", "number", "code", "id"), ("startDate", "contractDate", "date", "createdAt"),
                  ("totalAmount", "amount", "value", "total"), ("status", "state", "endDate")),
    "complaints": (("title", "subject", "complaintNumber", "number", "id"), ("date", "createdAt", "complaintDate"),
                   ("priority", "type", "category"), ("status", "state")),
    "visits": (("title", "subject", "appointmentType", "type", "id"), ("date", "appointmentDate", "startDate", "createdAt"),
               ("employeeName", "salesPersonName", "userName"), ("status", "state", "result")),
}


def erp_file(number: str) -> dict:
    if not (CTX.get("crm_on") and CTX["crm_on"]()):
        return {"ok": False, "msg": "الربط مع NQ ERP لسه متظبطش (⚙️ الإعدادات ← الربط مع الـ CRM)"}
    c = CTX["crm_full"](number) if CTX.get("crm_full") else None
    if not c:
        return {"ok": True, "found": False}
    s = settings()["erp"]
    out = {"ok": True, "found": True, "customer": c, "sections": {}, "errors": {}}
    for key, (idk, dk, ak, sk) in _ROW.items():
        try:
            rows = _erp_list(s.get(key, ""), {s.get("param") or "customerId": c["id"], "PageNumber": 1, "PageSize": 5})
        except Exception as e:  # noqa: BLE001  — مسار غلط أو مش موجود في نسخة العميل
            out["errors"][key] = str(getattr(e, "detail", e))[:120]
            continue
        out["sections"][key] = [{"no": _pick(r, idk), "date": _pick(r, dk)[:10], "amount": _pick(r, ak), "status": _pick(r, sk)}
                                for r in rows[:5] if isinstance(r, dict)]
    return out


_ERP_CACHE: dict = {}


@router.post("/app/erp-file")
async def app_erp_file(request: Request):
    b = await _body(request)
    _auth(b)
    d = digits(b.get("number"))
    if len(d) < 7:
        raise HTTPException(400, "رقم غلط")
    hit = _ERP_CACHE.get(d)
    if hit and time.time() - hit[0] < 120:
        return JSONResponse(hit[1], headers=HDR)
    v = await run_in_threadpool(erp_file, d)
    if len(_ERP_CACHE) > 300:
        _ERP_CACHE.clear()
    _ERP_CACHE[d] = (time.time(), v)
    return JSONResponse(v, headers=HDR)


# ------------------------------------------------------------------ 5) مكالمة متوترة
@router.post("/app/tense")
async def app_tense(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)
    s = settings()
    if not s["tense"]:
        return JSONResponse({"ok": False, "off": True}, headers=HDR)
    num = str(b.get("number") or "")[:20]
    why = str(b.get("why") or "")[:120]
    try:
        score = max(0, min(100, int(b.get("score") or 0)))
    except (TypeError, ValueError):
        score = 0
    prev = STATE["tense"].get(ext)
    STATE["tense"][ext] = {"at": time.time(), "number": num, "score": score, "why": why}
    if prev and time.time() - prev["at"] < int(s["tenseCoolMin"]) * 60:
        return JSONResponse({"ok": True, "again": True}, headers=HDR)
    name = _names().get(ext, ext)
    txt = f"⚠️ مكالمة بتتوتر — {name} ({ext}) مع {num}. {why} — افتح «المكالمات دلوقتي» واسمع أو وشوش"
    try:
        if CTX.get("raise_alert"):
            CTX["raise_alert"](f"tense:{ext}", txt, "warn")
        elif CTX.get("tg_send"):
            CTX["tg_send"](txt)
    except Exception as e:  # noqa: BLE001
        print("tense alert:", e, flush=True)
    return JSONResponse({"ok": True}, headers=HDR)


@router.post("/app/tense/clear")
async def app_tense_clear(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)
    if STATE["tense"].pop(ext, None) and CTX.get("clear_alert"):
        try:
            CTX["clear_alert"](f"tense:{ext}", f"المكالمة المتوترة عند {_names().get(ext, ext)} خلصت")
        except Exception:  # noqa: BLE001
            pass
    return JSONResponse({"ok": True}, headers=HDR)


def tense_of(ext) -> dict | None:
    t = STATE["tense"].get(str(ext))
    if t and time.time() - t["at"] < 15 * 60:
        return t
    return None


@router.get("/api/tense")
def api_tense():
    out = []
    for e, t in list(STATE["tense"].items()):
        if time.time() - t["at"] < 15 * 60 and _in_scope(e):
            out.append({"ext": e, "name": _names().get(e, e), **t, "ago": int(time.time() - t["at"])})
    return out


# ------------------------------------------------------------------ 6) طلبات «كلّمني تاني» من طابور السنترال
def _cb_requests() -> dict:
    return _jload("qcb.json", {})


def pull_queue_callbacks():
    """السنترال بيحط الرقم في AstDB (NQCB/<وقت>) لما العميل يضغط 1 وهو مستني — بنسحبها هنا ونمسحها من هناك"""
    a = CTX.get("asterisk")
    if not a:
        return 0
    out = a("database show NQCB") or ""
    got = re.findall(r"^/NQCB/(\d+)\s*:\s*(\+?\d{6,})", out, re.M)
    if not got:
        return 0
    with LOCK:
        cur = _cb_requests()
        for k, num in got:
            cur[digits(num)] = {"number": num, "at": dt.datetime.fromtimestamp(int(k), dt.timezone.utc).isoformat()}
            a(f"database del NQCB {k}")
        cutoff = time.time() - 3 * 86400
        cur = {k: v for k, v in cur.items() if _ts(v["at"]).timestamp() > cutoff}
        _jsave("qcb.json", cur)
    return len(got)


def cb_requested(d: str) -> bool:
    return digits(d) in _cb_requests()


# ------------------------------------------------------------------ 8) جودة الشبكة
def _avg(a):
    a = [x for x in a if isinstance(x, (int, float))]
    return round(sum(a) / len(a), 1) if a else None


def netq(days: int = 7) -> dict:
    evs = CTX["diag_read"](days) if CTX.get("diag_read") else []
    names = _names()
    per: dict = {}
    hours = {h: {"calls": 0, "bad": 0} for h in range(24)}
    for e in evs:
        ext = str(e.get("ext") or "")
        if not ext:
            continue
        p = per.setdefault(ext, {"ext": ext, "name": names.get(ext, ext), "calls": 0, "bad": 0, "mos": [], "rtt": [], "jit": [],
                                 "loss": [], "relay": 0, "ws_down": 0, "ice_drop": 0, "ice_fail": 0, "reg_fail": 0,
                                 "reconnect": 0, "net": None, "app": e.get("app", "")})
        k = e.get("k")
        d = e.get("d") or {}
        if k in ("call", "call_bad") and d.get("ans"):
            p["calls"] += 1
            q = d.get("q") or {}
            bad = k == "call_bad" or (q.get("mos") is not None and q["mos"] < 3.5)
            p["bad"] += 1 if bad else 0
            for f in ("mos", "rtt", "jit", "loss"):
                if q.get(f) is not None:
                    p[f].append(q[f])
            p["relay"] += 1 if q.get("relay") else 0
            try:
                h = _ts(e["t"]).astimezone(CTX["tz"]).hour if CTX.get("tz") else _ts(e["t"]).hour
                hours[h]["calls"] += 1
                hours[h]["bad"] += 1 if bad else 0
            except (KeyError, ValueError):
                pass
        elif k in ("ws_down", "ice_drop", "ice_fail", "reg_fail"):
            p[k] += 1
        elif k == "reconnect":
            p["reconnect"] += 1
        elif k == "netcheck":
            p["net"] = {"t": e.get("t"), "grade": d.get("grade"), "rtt": d.get("rtt"), "relay": d.get("relay"), "down": d.get("down")}
    rows = []
    for p in per.values():
        r = {**p, "mos": _avg(p["mos"]), "rtt": _avg(p["rtt"]), "jit": _avg(p["jit"]), "loss": _avg(p["loss"])}
        r["badPct"] = round(r["bad"] * 100 / r["calls"]) if r["calls"] else 0
        # التقدير: ممتاز / كويس / ضعيف / وحش
        score = 100
        if r["mos"] is not None:
            score = min(score, int((r["mos"] - 1) / 3.5 * 100))
        score -= min(40, r["ws_down"] * 3 + r["ice_drop"] * 4 + r["ice_fail"] * 6)
        score -= min(30, r["badPct"] // 2)
        r["score"] = max(0, score)
        r["grade"] = "ممتاز" if r["score"] >= 80 else "كويس" if r["score"] >= 60 else "ضعيف" if r["score"] >= 40 else "وحش"
        r["advice"] = _net_advice(r)
        rows.append(r)
    rows.sort(key=lambda r: r["score"])
    tot = sum(r["calls"] for r in rows)
    return {"days": days, "rows": rows, "hours": [{"h": h, **v} for h, v in hours.items()],
            "kpi": {"calls": tot, "bad": sum(r["bad"] for r in rows), "mos": _avg([r["mos"] for r in rows if r["mos"]]),
                    "drops": sum(r["ws_down"] + r["ice_drop"] for r in rows), "weak": sum(1 for r in rows if r["score"] < 60)}}


def _net_advice(r: dict) -> str:
    if r["calls"] == 0 and not r["ws_down"]:
        return ""
    if (r["loss"] or 0) > 3:
        return "فقد في الصوت — غالبًا واي فاي ضعيف أو زحمة: كابل أو راوتر أقرب"
    if (r["rtt"] or 0) > 300:
        return "تأخير عالي — النت بعيد عن السيرفر (نقل السنترال للبحرين/الإمارات هيفرق)"
    if (r["jit"] or 0) > 40:
        return "تذبذب في النت — حد بينزّل/بيرفع على نفس الشبكة"
    if r["ws_down"] >= 5:
        return "الاتصال بالسنترال بيقع كتير — جرّب نت تاني أو كابل"
    if r["ice_drop"] + r["ice_fail"] >= 3:
        return "الصوت بيقطع وسط المكالمة — شغّل TURN (sudo nq-turn install)"
    return ""


@router.get("/api/netq")
def api_netq(days: int = 7):
    return netq(max(1, min(int(days or 7), 30)))


# ------------------------------------------------------------------ تحليلات المكالمات (مخزنة كملفات JSON)
_AN: dict = {"key": None, "items": []}


def analyses() -> list:
    d = CTX.get("analysis_dir")
    if not d or not Path(d).exists():
        return []
    files = [f for f in Path(d).glob("*.json") if not f.name.endswith(".tr.json") and f.name != "progress.json"]
    key = (len(files), max((f.stat().st_mtime for f in files), default=0))
    if _AN["key"] == key:
        return _AN["items"]
    items = []
    for f in files:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(r, dict) or not isinstance(r.get("analysis"), dict):
            continue
        m = r.get("meta") or {}
        items.append({"file": f.stem, "ext": str(m.get("extension") or ""), "number": str(m.get("number") or ""),
                      "time": str(m.get("time") or ""), "dir": m.get("direction", ""), "a": r["analysis"], "mtime": f.stat().st_mtime})
    items.sort(key=lambda x: x["time"])
    _AN.update(key=key, items=items)
    return items


# ------------------------------------------------------------------ 9-أ) الاعتراضات المتكررة
OBJ_CATS = [
    ("💰 السعر غالي", ("غالي", "السعر", "سعر", "تكلفة", "التكلفه", "التكلفة", "مكلف", "خصم", "الأسعار", "الاسعار", "فلوس")),
    ("🧾 الميزانية / مفيش سيولة", ("ميزانية", "ميزانيه", "سيولة", "سيوله", "مفيش فلوس", "الوضع المالي")),
    ("🖥️ عنده نظام تاني", ("نظام", "برنامج", "سيستم", "اودو", "أودو", "odoo", "sap", "ساب", "دفترة", "قيود", "مستخدم")),
    ("🤔 هفكر / مش دلوقتي", ("افكر", "أفكر", "هفكر", "بفكر", "مش دلوقتي", "مش الحين", "بعدين", "الشهر الجاي", "وقت تاني", "لاحقا", "لاحقًا")),
    ("👔 القرار مش عنده", ("المدير", "الإدارة", "الادارة", "الشريك", "صاحب الشركة", "صاحب الشركه", "القرار", "ارجع", "أرجع")),
    ("🙅 مش محتاج", ("مش محتاج", "مو محتاج", "ما احتاج", "مالوش لازمة", "مش مهتم", "مو مهتم", "لا يحتاج")),
    ("⏳ مشغول", ("مشغول", "مشغوله", "اجتماع", "سايق", "كلمني بعد")),
    ("🛟 الدعم والتنفيذ", ("دعم", "الدعم", "تدريب", "تطبيق", "تنفيذ", "تركيب", "صعب", "معقد")),
    ("🤝 الثقة / التجربة", ("ثقة", "ثقه", "تجربة", "تجربه", "عملاء", "مرجع", "ضمان", "شركة صغيرة", "مين انتم")),
    ("📄 العقد والالتزام", ("عقد", "التزام", "سنوي", "اشتراك", "مدة", "شروط")),
]


def obj_cat(text: str) -> str:
    t = str(text or "").lower()
    for name, kws in OBJ_CATS:
        if any(k.lower() in t for k in kws):
            return name
    return "💬 أخرى"


def objections(days: int = 30, ext: str = "") -> dict:
    since = (now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    names = _names()
    cats: dict = {}
    total = 0
    for it in analyses():
        if it["time"][:10] < since or (ext and it["ext"] != ext) or not _in_scope(it["ext"]):
            continue
        for o in it["a"].get("objections") or []:
            if not isinstance(o, dict) or not o.get("objection"):
                continue
            total += 1
            c = cats.setdefault(obj_cat(o["objection"]), {"count": 0, "resolved": 0, "examples": [], "answers": [], "by": {}})
            c["count"] += 1
            ok = bool(o.get("resolved"))
            c["resolved"] += 1 if ok else 0
            b = c["by"].setdefault(it["ext"], [0, 0])
            b[0] += 1
            b[1] += 1 if ok else 0
            if len(c["examples"]) < 4:
                c["examples"].append(str(o["objection"])[:160])
            if ok and o.get("how") and len(c["answers"]) < 3:
                c["answers"].append({"how": str(o["how"])[:240], "ext": it["ext"], "name": names.get(it["ext"], it["ext"])})
    rows = []
    for name, c in cats.items():
        best = sorted(((e, v) for e, v in c["by"].items() if v[0] >= 2), key=lambda x: -x[1][1] / x[1][0])[:2]
        weak = sorted(((e, v) for e, v in c["by"].items() if v[0] >= 2), key=lambda x: x[1][1] / x[1][0])[:2]
        rows.append({"cat": name, "count": c["count"], "pct": round(c["count"] * 100 / total) if total else 0,
                     "resolvedPct": round(c["resolved"] * 100 / c["count"]) if c["count"] else 0,
                     "examples": c["examples"], "answers": c["answers"],
                     "best": [{"ext": e, "name": names.get(e, e), "rate": round(v[1] * 100 / v[0])} for e, v in best],
                     "weak": [{"ext": e, "name": names.get(e, e), "rate": round(v[1] * 100 / v[0])} for e, v in weak if v[1] / v[0] < .5]})
    rows.sort(key=lambda r: -r["count"])
    return {"days": days, "total": total, "rows": rows}


@router.get("/api/objections")
def api_objections(days: int = 30, ext: str = ""):
    return objections(max(1, min(int(days or 30), 365)), ext)


# ------------------------------------------------------------------ 9-ب) أنسب وقت للاتصال
SLOTS = [(8, 10, "من 8 لـ 10 الصبح"), (10, 12, "من 10 لـ 12 الضهر"), (12, 14, "من 12 لـ 2 الضهر"),
         (14, 16, "من 2 لـ 4 العصر"), (16, 18, "من 4 لـ 6 العصر"), (18, 20, "من 6 لـ 8 بالليل"), (20, 23, "من 8 لـ 11 بالليل")]
DAYS_AR = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الحد"]


def _slot(h: int) -> int | None:
    for i, (a, b, _) in enumerate(SLOTS):
        if a <= h < b:
            return i
    return None


def best_index(wait: bool = False) -> dict:
    """فهرس كل رقم: كام مرة رد في كل فترة من اليوم (آخر 60 يوم) — بيتحسب مرة كل نص ساعة في الخلفية
    (عشان بطاقة العميل وقت الرنة ماتستناش استعلام 60 يوم)"""
    at, idx = STATE["best"]
    if idx is not None and time.time() - at < 1800:
        return idx
    if not wait:
        if not STATE.get("bestBusy"):
            STATE["bestBusy"] = True
            threading.Thread(target=lambda: (_best_build(), STATE.update(bestBusy=False)), daemon=True).start()
        return idx or {"nums": {}, "glob": [[0, 0] for _ in SLOTS], "days": [[0, 0] for _ in range(7)]}
    return _best_build()


def _best_build() -> dict:
    idx = {"nums": {}, "glob": [[0, 0] for _ in SLOTS], "days": [[0, 0] for _ in range(7)]}
    if CTX.get("calls"):
        d2 = now().date()
        try:
            calls = CTX["calls"](d2 - dt.timedelta(days=60), d2)
        except Exception as e:  # noqa: BLE001
            print("best_index:", e, flush=True)
            calls = []
        for c in calls:
            if c.get("dir") != "out" and c.get("status") != "تم الرد":
                continue
            try:
                t = _ts(c["time"]).astimezone(CTX["tz"]) if CTX.get("tz") else _ts(c["time"])
            except (KeyError, ValueError):
                continue
            s = _slot(t.hour)
            if s is None:
                continue
            ok = c.get("status") == "تم الرد" and int(c.get("talkSec") or 0) >= 10
            n = idx["nums"].setdefault(digits(c.get("number")), {"s": [[0, 0] for _ in SLOTS], "d": [[0, 0] for _ in range(7)]})
            for arr, i in ((n["s"], s), (idx["glob"], s), (n["d"], t.weekday()), (idx["days"], t.weekday())):
                arr[i][0] += 1
                arr[i][1] += 1 if ok else 0
    STATE["best"] = (time.time(), idx)
    return idx


def _best_of(arr, min_ans=1):
    sc = [(i, (a[1] + 1) / (a[0] + 2), a) for i, a in enumerate(arr) if a[1] >= min_ans]
    return max(sc, key=lambda x: x[1]) if sc else None


def best_for(number: str) -> dict | None:
    idx = best_index()
    n = idx["nums"].get(digits(number))
    if n and sum(a[1] for a in n["s"]) >= 2:
        b = _best_of(n["s"])
        dd = _best_of(n["d"])
        if b:
            return {"slot": SLOTS[b[0]][2], "day": DAYS_AR[dd[0]] if dd and dd[2][1] >= 2 else "",
                    "rate": round(b[2][1] * 100 / b[2][0]), "basis": "own", "tries": sum(a[0] for a in n["s"])}
    g = _best_of(idx["glob"], 5)
    if g:
        return {"slot": SLOTS[g[0]][2], "rate": round(g[2][1] * 100 / g[2][0]), "basis": "all"}
    return None


@router.post("/app/besttime")
async def app_besttime(request: Request):
    b = await _body(request)
    _auth(b)
    return JSONResponse({"best": await run_in_threadpool(best_for, str(b.get("number") or ""))}, headers=HDR)


@router.get("/api/besttime")
def api_besttime():
    idx = best_index(wait=True)
    return {"slots": [{"label": SLOTS[i][2], "calls": a[0], "answered": a[1], "rate": round(a[1] * 100 / a[0]) if a[0] else 0}
                      for i, a in enumerate(idx["glob"])],
            "days": [{"label": DAYS_AR[i], "calls": a[0], "answered": a[1], "rate": round(a[1] * 100 / a[0]) if a[0] else 0}
                     for i, a in enumerate(idx["days"])]}


# ------------------------------------------------------------------ 9-ج) ملخص المكالمة → مهام الموظف + الـ CRM
_DUE_WORDS = {"بكرة": 1, "بكره": 1, "غدا": 1, "غدًا": 1, "بعد بكرة": 2, "بعد بكره": 2, "الأسبوع الجاي": 7, "الاسبوع الجاي": 7,
              "الأسبوع القادم": 7, "الشهر الجاي": 30, "النهارده": 0, "اليوم": 0}


def due_date(txt, base: dt.date) -> str:
    """«2026-12-20» أو «بكرة» أو «الأسبوع الجاي» → تاريخ؛ مفيش → بعد يومين"""
    t = str(txt or "").strip()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            pass
    for w, n in sorted(_DUE_WORDS.items(), key=lambda x: -len(x[0])):
        if w in t:
            return (base + dt.timedelta(days=n)).isoformat()
    for i, d in enumerate(["الاتنين", "الثلاثاء", "التلات", "الأربعاء", "الاربع", "الخميس", "الجمعة", "السبت", "الأحد", "الحد"]):
        if d in t:
            wd = [0, 1, 1, 2, 2, 3, 4, 5, 6, 6][i]
            return (base + dt.timedelta(days=(wd - base.weekday()) % 7 or 7)).isoformat()
    return (base + dt.timedelta(days=2)).isoformat()


def ai_followup_pass() -> int:
    """كل تحليل جديد: المهام اللي فيه بتتحط في «مهامي» عند الموظف بتاريخها، والملخص بيروح للـ CRM لو المسار متظبط"""
    s = settings()
    if not s["aiTodo"] and not s["aiCrmPath"]:
        return 0
    done = _jload("ai_done.json", {})
    first = not done
    n = 0
    for it in analyses():
        if it["file"] in done:
            continue
        if first and time.time() - it["mtime"] > 2 * 86400:   # أول تشغيل: منرجعش نعمل مهام لتحليلات قديمة
            done[it["file"]] = "old"
            continue
        a, ext = it["a"], it["ext"]
        res = []
        try:
            base = dt.date.fromisoformat(it["time"][:10])
        except ValueError:
            base = now().date()
        if s["aiTodo"] and ext and CTX.get("todo_add"):
            for t in (a.get("follow_up_tasks") or [])[:3]:
                if isinstance(t, dict) and t.get("task"):
                    day = due_date(t.get("due"), base)
                    CTX["todo_add"](ext, day, f"🤖 {str(t['task'])[:200]} — {it['number']}")
                    res.append(day)
        if s["aiCrmPath"] and CTX.get("crm_request") and CTX.get("crm_full"):
            try:
                c = CTX["crm_full"](it["number"])
                if c:
                    nxt = next((t for t in a.get("follow_up_tasks") or [] if isinstance(t, dict) and t.get("task")), None)
                    body = {"customerId": c["id"], "isPotential": c.get("potential", False),
                            "note": f"{a.get('summary', '')}\nالنتيجة: {a.get('outcome', '')} — {a.get('outcome_reason', '')}",
                            "nextAction": (nxt or {}).get("task", ""),
                            "nextActionDate": due_date((nxt or {}).get("due"), base) if nxt else None,
                            "employeeExt": ext, "source": "NQ Phone AI", "callTime": it["time"]}
                    r = CTX["crm_request"]("POST", s["aiCrmPath"], body=body)
                    res.append(f"crm:{getattr(r, 'status_code', '?')}")
            except Exception as e:  # noqa: BLE001
                res.append("crm-err:" + str(e)[:60])
        done[it["file"]] = res or "none"
        n += 1
    if n or first:
        _jsave("ai_done.json", dict(list(done.items())[-20000:]))
    return n


# ------------------------------------------------------------------ 9-د) المدرّب الذكي
def _rep_stats(ext: str, days: int = 30) -> dict:
    since = (now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    mine = [x for x in analyses() if x["ext"] == ext and x["time"][:10] >= since]
    crit: dict = {}
    tips, weak = [], []
    for x in mine:
        for c in x["a"].get("criteria") or []:
            if isinstance(c, dict) and c.get("name"):
                v = crit.setdefault(c["name"], {"s": [], "imp": []})
                v["s"].append(float(c.get("score") or 0))
                if c.get("improvement"):
                    v["imp"].append(str(c["improvement"]))
        if x["a"].get("coaching_tip"):
            tips.append(str(x["a"]["coaching_tip"]))
        weak += [str(w) for w in x["a"].get("weaknesses") or []]
    cr = sorted(({"name": k, "avg": round(sum(v["s"]) / len(v["s"]), 1), "imp": v["imp"][-1] if v["imp"] else ""}
                 for k, v in crit.items() if v["s"]), key=lambda c: c["avg"])
    return {"calls": len(mine), "criteria": cr, "tips": tips[-5:], "weak": weak[-8:]}


def coach_tip(ext: str) -> dict:
    day = now().strftime("%Y-%m-%d")
    hit = STATE["coach"].get(ext)
    if hit and hit["day"] == day:
        return hit["tip"]
    st = _rep_stats(ext)
    if not st["calls"]:
        tip = {"title": "ابدأ يومك بهدف", "text": "حط لنفسك 3 مكالمات مهمة تخلّصها قبل الضهر، واكتب ملخص كل مكالمة أول ما تقفل.",
               "focus": "", "source": "عام"}
    else:
        low = st["criteria"][0] if st["criteria"] else None
        tip = {"title": f"ركّز النهارده على: {low['name']}" if low else "نصيحة النهارده",
               "text": (low["imp"] if low and low["imp"] else (st["tips"][-1] if st["tips"] else "")),
               "focus": low["name"] if low else "", "avg": low["avg"] if low else None, "source": f"من آخر {st['calls']} مكالمة متحللة"}
        if os.environ.get("ANTHROPIC_API_KEY"):
            try:
                import anthropic
                prompt = ("إنت مدرّب مبيعات تليفونية لشركة برامج ERP في السعودية. ده ملخص أداء موظف من تحليل مكالماته:\n"
                          + json.dumps({"lowest": st["criteria"][:3], "tips": st["tips"], "weaknesses": st["weak"]}, ensure_ascii=False)
                          + "\nاكتب نصيحة واحدة لليوم بالعامية المصرية: عنوان قصير، وجملتين عمليتين، وجملة يقولها حرفيًا للعميل."
                          + ' رجّع JSON بس: {"title": "...", "text": "...", "say": "..."}')
                msg = anthropic.Anthropic().messages.create(model=os.environ.get("NQ_CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=600,
                                                            messages=[{"role": "user", "content": prompt}])
                raw = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
                j = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
                tip.update({k: str(j[k])[:400] for k in ("title", "text", "say") if j.get(k)}, source="المدرّب الذكي")
            except Exception as e:  # noqa: BLE001
                print("coach tip:", e, flush=True)
    STATE["coach"][ext] = {"day": day, "tip": tip}
    return tip


def coach_reply(ext: str, msgs: list, objection: str = "", end: bool = False) -> dict:
    """تمرين محاكاة: Claude بيمثّل عميل عنده اعتراض من أكتر الاعتراضات اللي بتقابل الموظف"""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {"ok": False, "msg": "التمرين محتاج مفتاح Claude على السيرفر: sudo nq-setkey"}
    if not objection:
        rows = objections(60, ext)["rows"]
        objection = (rows[0]["cat"] if rows else "💰 السعر غالي").split(" ", 1)[-1]
    hist = [{"role": "user" if m.get("me") else "assistant", "content": str(m.get("text") or "")[:800]}
            for m in (msgs or [])[-16:] if m.get("text")]
    import anthropic
    if end:
        sysm = ("إنت مدرّب مبيعات. قيّم أداء الموظف في المحادثة دي (هو role=user، والعميل role=assistant) في الرد على اعتراض: "
                f"«{objection}». رجّع JSON بس: " + '{"score": 0-10, "good": "...", "improve": "...", "better": "جملة أحسن كان يقولها"}'
                " بالعامية المصرية.")
        conv = "\n".join(("الموظف: " if h["role"] == "user" else "العميل: ") + h["content"] for h in hist)
        msg = anthropic.Anthropic().messages.create(model=os.environ.get("NQ_CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=700,
                                                    system=sysm, messages=[{"role": "user", "content": conv or "مفيش كلام"}])
        raw = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        try:
            return {"ok": True, "result": json.loads(raw[raw.find("{"): raw.rfind("}") + 1]), "objection": objection}
        except ValueError:
            return {"ok": True, "result": {"score": None, "good": raw[:400]}, "objection": objection}
    sysm = ("إنت عميل سعودي صاحب شركة متوسطة، بيكلّمك موظف مبيعات بيعرض برنامج ERP اسمه NQ ERP. "
            f"اعتراضك الأساسي: «{objection}». خليك واقعي ومش سهل تقتنع، ورد في جملة أو اتنين بلهجة سعودية. "
            "لو الموظف رد ردّ مقنع فعلاً لان شوية واسأل سؤال تاني. متطلعش من الدور ومتقولش إنك ذكاء اصطناعي.")
    if not hist or hist[0]["role"] != "user":
        hist = [{"role": "user", "content": "ألو، السلام عليكم"}] + hist
    msg = anthropic.Anthropic().messages.create(model=os.environ.get("NQ_CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=300,
                                                system=sysm, messages=hist)
    return {"ok": True, "reply": "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip(), "objection": objection}


@router.post("/app/coach")
async def app_coach(request: Request):
    b = await _body(request)
    ext = await run_in_threadpool(_auth, b)
    if not settings()["coach"]:
        return JSONResponse({"ok": False, "msg": "المدرّب مقفول من الإعدادات"}, headers=HDR)
    act = b.get("action") or "tip"
    if act == "tip":
        return JSONResponse({"ok": True, "tip": await run_in_threadpool(coach_tip, ext)}, headers=HDR)
    try:
        r = await run_in_threadpool(coach_reply, ext, b.get("messages") or [], str(b.get("objection") or "")[:80], act == "end")
    except Exception as e:  # noqa: BLE001
        r = {"ok": False, "msg": "التمرين وقف: " + str(e)[:160]}
    return JSONResponse(r, headers=HDR)


# ------------------------------------------------------------------ 7) التقرير الأسبوعي
def weekly_text() -> str:
    t = now()
    d2 = t.date()
    d1 = d2 - dt.timedelta(days=6)
    calls = CTX["calls"](d1, d2) if CTX.get("calls") else []
    names = _names()
    per: dict = {}
    for c in calls:
        p = per.setdefault(str(c["ext"]), {"out": 0, "ans": 0, "in": 0, "miss": 0, "talk": 0})
        if c["dir"] == "out":
            p["out"] += 1
            p["ans"] += 1 if c["status"] == "تم الرد" else 0
        else:
            p["in"] += 1
            p["miss"] += 1 if c["status"] != "تم الرد" else 0
        p["talk"] += int(c.get("talkSec") or 0)
    rows = sorted(per.items(), key=lambda x: -x[1]["talk"])
    tot_out = sum(p["out"] for _, p in rows)
    tot_ans = sum(p["ans"] for _, p in rows)
    tot_miss = sum(p["miss"] for _, p in rows)
    lines = [f"📊 التقرير الأسبوعي — NQ Phone ({d1:%d/%m} → {d2:%d/%m})",
             f"صادرة {tot_out} · اترد {tot_ans} ({round(tot_ans * 100 / tot_out) if tot_out else 0}%) · فائتة {tot_miss}",
             f"وقت الكلام: {sum(p['talk'] for _, p in rows) // 60} دقيقة", "", "🏆 الموظفين (بوقت الكلام):"]
    for i, (e, p) in enumerate(rows[:12], 1):
        lines.append(f"{i}. {names.get(e, e)} — {p['out']} صادرة، {p['ans']} اترد، {p['talk'] // 60} د"
                     + (f"، فائتة {p['miss']}" if p["miss"] else ""))
    try:
        ob = objections(7)["rows"][:3]
        if ob:
            lines += ["", "🧱 أكتر الاعتراضات:"] + [f"• {r['cat']} — {r['count']} مرة (اتحل {r['resolvedPct']}%)" for r in ob]
    except Exception:  # noqa: BLE001
        pass
    try:
        nq = netq(7)
        if nq["kpi"]["calls"]:
            lines += ["", f"📶 جودة الشبكة: {nq['kpi']['bad']} مكالمة صوتها وحش من {nq['kpi']['calls']}"
                      + (f" · {nq['kpi']['weak']} موظف النت عنده ضعيف" if nq["kpi"]["weak"] else "")]
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)


def send_weekly() -> dict:
    txt = weekly_text()
    s = settings()
    res = {"telegram": False, "email": "", "wa": []}
    try:
        res["telegram"] = bool(CTX["tg_send"](txt)) if CTX.get("tg_send") else False
    except Exception as e:  # noqa: BLE001
        print("weekly tg:", e, flush=True)
    try:
        if CTX.get("mail_ready") and CTX["mail_ready"]() and CTX.get("emails"):
            to = CTX["emails"]()
            if to:
                html = "<div dir='rtl' style='font-family:Tahoma;white-space:pre-wrap;font-size:14px'>" + \
                       txt.replace("&", "&amp;").replace("<", "&lt;") + "</div>"
                res["email"] = CTX["mail_send"](to, txt.splitlines()[0], html, txt)
    except Exception as e:  # noqa: BLE001
        res["email"] = str(e)[:120]
    if s["weeklyTpl"] and s["weeklyWa"] and CTX.get("wa_send"):
        short = txt if len(txt) < 1000 else txt[:990] + "…"
        for ph in s["weeklyWa"]:
            p = re.sub(r"\D", "", str(ph))
            try:
                CTX["wa_send"](p, "admin", {"template": {"name": s["weeklyTpl"], "lang": s["weeklyLang"],
                                                         "params": [short.replace("\n", " • ")]}})
                res["wa"].append(p)
            except Exception as e:  # noqa: BLE001
                res["wa"].append(f"{p}: {str(getattr(e, 'detail', e))[:80]}")
    _jsave("weekly.json", {"at": now().isoformat(), "text": txt, "res": res})
    return res


def weekly_due(t: dt.datetime) -> str:
    s = settings()
    if not s["weekly"] or t.weekday() != int(s["weeklyDay"]) or t.hour < int(s["weeklyHour"]):
        return ""
    key = t.strftime("%G-W%V")
    if STATE["weeklyKey"] == key or _jload("weekly.json", {}).get("key") == key:
        return ""
    return key


# ------------------------------------------------------------------ المراقب (كل دقيقة)
def tick():
    try:
        pull_queue_callbacks()
    except Exception as e:  # noqa: BLE001
        print("plus queue:", e, flush=True)
    try:
        ai_followup_pass()
    except Exception as e:  # noqa: BLE001
        print("plus ai:", e, flush=True)
    k = weekly_due(now())
    if k:
        STATE["weeklyKey"] = k
        send_weekly()
        w = _jload("weekly.json", {})
        w["key"] = k
        _jsave("weekly.json", w)
    for e, t in list(STATE["tense"].items()):     # تنبيه قديم: نشيله
        if time.time() - t["at"] > 20 * 60:
            STATE["tense"].pop(e, None)


def _loop():
    time.sleep(45)
    while True:
        try:
            tick()
        except Exception as e:  # noqa: BLE001
            print("plus tick:", repr(e), flush=True)
        time.sleep(60)


def start():
    if os.environ.get("NQ_NO_MONITOR"):
        return
    threading.Thread(target=_loop, daemon=True, name="nq-plus").start()


# ------------------------------------------------------------------ الإعدادات من اللوحة
@router.get("/api/plus/settings")
def get_plus():
    s = settings()
    return {**s, "turnReady": bool(turn_secret()), "aiReady": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "lastWeekly": _jload("weekly.json", {}).get("at")}


@router.put("/api/plus/settings")
async def put_plus(request: Request):
    b = await _body(request)
    cur = settings()
    for k, v in b.items():
        if k not in DEFAULTS:
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool):
            cur[k] = bool(v)
        elif isinstance(d, int):
            try:
                cur[k] = max(0, int(v))
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k}: رقم غلط")
        elif isinstance(d, list):
            cur[k] = [str(x).strip() for x in (v if isinstance(v, list) else str(v).split(",")) if str(x).strip()][:20]
        elif isinstance(d, dict):
            if isinstance(v, dict):
                cur[k] = {**d, **{a: str(c).strip()[:200] for a, c in v.items() if a in d}}
        else:
            v = str(v or "").strip()[:200]
            if k == "aiCrmPath" and v and not v.startswith("/"):
                raise HTTPException(400, "مسار الـ CRM لازم يبدأ بـ /")
            cur[k] = v
    _jsave("plus.json", {k: cur[k] for k in DEFAULTS})
    return get_plus()


@router.post("/api/plus/weekly-now")
def weekly_now():
    return {"text": weekly_text(), "res": send_weekly()}


@router.get("/api/plus/weekly-preview")
def weekly_preview():
    return {"text": weekly_text()}
