"""رسايل الشرايح (SMS) اللي بتوصل على أجهزة Dinstar.
الجهاز بيبعت كل رسالة واصلة على نفس رابط الأحداث (/calls-app/gw-event?d=<رقم الجهاز>) — شكلها في Dinstar API:
  {"sn": "...", "sms_num": 1, "sms": [{"incoming_sms_id": 1, "port": 2, "number": "Bank", "timestamp": "...", "text": "..."}]}
البورت بيتحوّل للتحويلة بنفس ترتيب الشرايح في ops.devices().
- الموظف يشوف رسايل شريحته بس من التطبيق (/app/sms بالتحويلة وكلمة السر).
- المدير يشوف كله من اللوحة (/api/sms)، وقائد الفريق يشوف فريقه بس.
الرسايل فيها أكواد تفعيل وكلمات سر مرة واحدة — علشان كده مابتتكتبش في سجل أحداث الأجهزة."""
import base64
import datetime as dt
import hashlib
import json
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

router = APIRouter()
LOCK = threading.Lock()
HDR = {"Access-Control-Allow-Origin": "*"}
CTX = {"dir": Path("/var/lib/nq-calls"), "tz": dt.timezone(dt.timedelta(hours=3)),
       "check_ext": lambda e, p: False, "names": lambda: {}, "scope": lambda: None, "devices": lambda: [],
       "lines": lambda: {}}   # رقم الخط من بيانات الموظف (لو متسجّل)
KEEP = 5000          # آخر كام رسالة بتتحفظ (كل الشرايح)
KEEP_DAYS = 90

_NUM = ("number", "from", "sender", "phone", "src", "originator", "caller")
_TXT = ("text", "content", "message", "msg", "body", "sms_text")
_PORT = ("port", "port_no", "portid", "slot", "channel")
_TS = ("timestamp", "time", "date", "datetime", "recv_time")


def _f() -> Path:
    return CTX["dir"] / "sms.json"


def _load() -> list:
    try:
        return json.loads(_f().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []


def _save(items: list):
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    items = [x for x in items if x.get("at", "") >= cut][:KEEP]
    tmp = _f().with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(_f())


def _pick(d: dict, keys):
    for k in keys:
        for kk, v in d.items():
            if str(kk).lower() == k and v not in (None, ""):
                return v
    return None


def _text(it: dict) -> str:
    t = _pick(it, _TXT)
    t = "" if t is None else str(t)
    enc = str(it.get("encoding") or it.get("text_encoding") or "").lower()
    if enc in ("base64", "b64"):
        try:
            t = base64.b64decode(t).decode("utf-8", "replace")
        except (ValueError, TypeError):
            pass
    elif enc in ("ucs2", "unicode", "hex") and re.fullmatch(r"(?:[0-9a-fA-F]{4})+", t or "x"):
        try:
            t = bytes.fromhex(t).decode("utf-16-be", "replace")
        except ValueError:
            pass
    return t[:2000]


def extract(data) -> list:
    """الرسايل من أي شكل جاي من الجهاز: {"sms":[...]} أو رسالة لوحدها أو ليستة"""
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        s = data.get("sms") or data.get("SMS") or data.get("messages") or data.get("recv_sms")
        items = s if isinstance(s, list) else [s] if isinstance(s, dict) else [data]
    else:
        return []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        txt, num, port = _text(it), _pick(it, _NUM), _pick(it, _PORT)
        if not txt or port is None or not str(port).strip().lstrip("-").isdigit():
            continue
        out.append({"port": int(str(port).strip()), "from": str(num or "")[:40], "text": txt,
                    "ts": str(_pick(it, _TS) or "")[:25], "sid": str(it.get("incoming_sms_id") or it.get("id") or "")})
    return out


def _local(n) -> str:
    """966566152702 / +966… → 0566152702"""
    d = re.sub(r"\D", "", str(n or ""))
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("966") and len(d) == 12:
        d = "0" + d[3:]
    return d


def _nums_f() -> Path:
    return CTX["dir"] / "sim_numbers.json"


def sim_numbers() -> dict:
    """رقم شريحة كل تحويلة: من بيانات الموظف الأول، وإلا اللي الجهاز بلّغ بيه في حالة الشرايح"""
    try:
        seen = json.loads(_nums_f().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        seen = {}
    try:
        seen.update({k: _local(v) for k, v in (CTX["lines"]() or {}).items() if v})
    except Exception:  # noqa: BLE001
        pass
    return seen


def remember_numbers(dev: int, data):
    """حدث حالة الشرايح (register) فيه رقم كل شريحة — بنحفظه عشان يبان جنب رسايلها"""
    reg = data.get("register") if isinstance(data, dict) else None
    if not isinstance(reg, list):
        return
    devs = CTX["devices"]() or []
    d = devs[dev - 1] if 1 <= dev <= len(devs) else None
    if not d:
        return
    new = {}
    for it in reg:
        if isinstance(it, dict) and str(it.get("port", "")).isdigit() and it.get("number"):
            p = int(it["port"])
            if 0 <= p < len(d["exts"]):
                new[str(d["exts"][p])] = _local(it["number"])
    if not new:
        return
    with LOCK:
        try:
            cur = json.loads(_nums_f().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cur = {}
        if any(cur.get(k) != v for k, v in new.items()):
            cur.update(new)
            _nums_f().write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")


def ingest(dev: int, data) -> int:
    """بيتنادى من gw-event: بيحفظ الرسايل الجديدة ويرجّع عددها (وبيحفظ أرقام الشرايح من حالة البورتات)"""
    try:
        remember_numbers(dev, data)
    except Exception:  # noqa: BLE001
        pass
    msgs = extract(data)
    if not msgs:
        return 0
    devs = CTX["devices"]() or []
    d = devs[dev - 1] if 1 <= dev <= len(devs) else None
    names = CTX["names"]() or {}
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    added = 0
    with LOCK:
        items = _load()
        seen = {x["id"] for x in items[:800]}
        for m in msgs:
            ext = str(d["exts"][m["port"]]) if d and 0 <= m["port"] < len(d["exts"]) else ""
            key = f"{dev}|{m['port']}|{m['sid']}|{m['from']}|{m['ts']}|{m['text']}"
            mid = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
            if mid in seen:   # الجهاز بيعيد البعت لو مارديناش — مانكررش
                continue
            seen.add(mid)
            items.insert(0, {"id": mid, "at": now, "ts": m["ts"], "dev": dev, "device": d["name"] if d else f"جهاز {dev}",
                             "port": m["port"], "ext": ext, "name": names.get(ext, ""), "from": m["from"],
                             "text": m["text"], "read": False})
            added += 1
        if added:
            _save(items)
    return added


def redact(data):
    """نسخة من الحدث من غير نص الرسايل — للسجل اللي بيبان في حالة السيستم"""
    if isinstance(data, dict) and isinstance(data.get("sms"), list):
        return {**data, "sms": [{k: ("…" if str(k).lower() in _TXT else v) for k, v in s.items()} if isinstance(s, dict) else "…"
                               for s in data["sms"]]}
    return data


@router.get("/api/sms")
def api_sms(ext: str = "", q: str = "", limit: int = 300):
    """للوحة: المدير يشوف كله، وقائد الفريق يشوف شرايح فريقه بس"""
    sc = CTX["scope"]()
    allowed = set(sc["exts"]) if sc else None
    names = CTX["names"]() or {}
    lines = sim_numbers()
    q = q.strip().lower()
    out, per = [], {}
    for x in _load():
        if allowed is not None and x.get("ext") not in allowed:
            continue
        per[x.get("ext", "")] = per.get(x.get("ext", ""), 0) + 1
        if ext and x.get("ext") != ext:
            continue
        line = lines.get(x.get("ext", ""), "")
        if q and q not in (x.get("text", "") + " " + x.get("from", "") + " " + line + " " + x.get("ext", "")).lower():
            continue
        if len(out) < max(1, min(limit, 1000)):
            out.append({**x, "name": names.get(x.get("ext", ""), x.get("name", "")), "line": line})
    exts = sorted((e for e in per if e), key=lambda e: int(e) if e.isdigit() else 0)
    return {"items": out, "exts": [{"ext": e, "name": names.get(e, ""), "line": lines.get(e, ""), "n": per[e]} for e in exts],
            "unassigned": per.get("", 0) if allowed is None else 0}


@router.post("/app/sms")
async def app_sms(request: Request):
    """للتطبيق: رسايل شريحة الموظف بس — action: list (الافتراضي) أو read (يعلّمهم مقروءة)"""
    try:
        b = await request.json()
    except ValueError:
        b = {}

    def _work():   # الشغل نفسه في thread — عشان السيرفر مايقفش لباقي الموظفين
        ext, pw = str(b.get("ext") or ""), str(b.get("password") or "")
        if not ext.isdigit() or not CTX["check_ext"](ext, pw):
            return JSONResponse({"detail": "unauthorized"}, 401, headers=HDR)
        with LOCK:
            items = _load()
            if b.get("action") == "read":
                ch = False
                for x in items:
                    if x.get("ext") == ext and not x.get("read"):
                        x["read"] = True
                        ch = True
                if ch:
                    _save(items)
        mine = [{k: x.get(k) for k in ("id", "at", "ts", "from", "text", "read", "device", "port")}
                for x in items if x.get("ext") == ext][:150]
        return JSONResponse({"items": mine, "unread": sum(1 for x in mine if not x["read"]), "line": sim_numbers().get(ext, "")},
                            headers=HDR)
    return await run_in_threadpool(_work)
