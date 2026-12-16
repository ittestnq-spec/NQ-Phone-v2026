"""الأرقام المحفوظة بتاعة المندوب (اسم/شركة/إيميل/ملاحظة) — نسخة على السيرفر لكل تحويلة.
قبل كده كانت على الموبايل بس، فلما التطبيق اتمسح واتسطّب تاني (تغيير مفتاح التوقيع) الأرقام راحت.
- put: التطبيق بيرفع الدفتر كله بعد أي حفظ/مسح.
- get: التطبيق بيجيبه لما يفتح ويدمجه. ولو مفيش نسخة على السيرفر، بنقترح أسماء من ملخصات مكالماته (آخر 6 شهور)."""
import datetime as dt
import json
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

router = APIRouter()
HDR = {"Access-Control-Allow-Origin": "*"}
CTX = {"dir": Path("/var/lib/nq-calls"), "check_ext": lambda e, p: False, "notes": lambda a, b: []}
LOCK = threading.Lock()
MAX = 5000


def _key(n) -> str:
    return re.sub(r"\D", "", str(n or ""))[-9:]


def _f(ext: str) -> Path:
    return CTX["dir"] / "books" / f"{ext}.json"


def _clean(book) -> dict:
    out = {}
    if not isinstance(book, dict):
        return out
    for k, v in list(book.items())[:MAX]:
        if not isinstance(v, dict):
            continue
        kk = _key(v.get("number") or k)
        name = str(v.get("name") or "").strip()[:80]
        if len(kk) < 6 or not name:
            continue
        out[kk] = {"number": str(v.get("number") or kk)[:30], "name": name, "company": str(v.get("company") or "")[:80],
                   "email": str(v.get("email") or "")[:120], "note": str(v.get("note") or "")[:500],
                   "at": int(v.get("at") or 0) if str(v.get("at") or "0").isdigit() else 0}
    return out


def from_notes(ext: str) -> dict:
    """أسماء العملاء من ملخصات مكالمات المندوب — عشان نرجّع دفتر اتمسح"""
    today = dt.date.today()
    out = {}
    for n in CTX["notes"](today - dt.timedelta(days=180), today + dt.timedelta(days=1)) or []:
        if str(n.get("ext")) != ext:
            continue
        name = str(n.get("customer") or "").strip()
        k = _key(n.get("number"))
        if not name or len(k) < 6:
            continue
        at = str(n.get("started") or n.get("savedAt") or "")
        if k not in out or at > out[k]["_t"]:
            out[k] = {"number": str(n.get("number")), "name": name[:80], "company": "", "email": "",
                      "note": "", "at": 0, "_t": at}
    for v in out.values():
        v.pop("_t", None)
    return out


@router.post("/app/book")
async def app_book(request: Request):
    try:
        b = await request.json()
    except ValueError:
        b = {}

    def _work():
        ext, pw = str(b.get("ext") or ""), str(b.get("password") or "")
        if not ext.isdigit() or not CTX["check_ext"](ext, pw):
            return JSONResponse({"detail": "unauthorized"}, 401, headers=HDR)
        f = _f(ext)
        if b.get("action") == "put":
            book = _clean(b.get("book"))
            with LOCK:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(book, ensure_ascii=False), encoding="utf-8")
                tmp.replace(f)
            return JSONResponse({"ok": True, "n": len(book)}, headers=HDR)
        try:
            book = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            book = None
        if book is None:
            return JSONResponse({"book": None, "fromNotes": from_notes(ext)}, headers=HDR)
        return JSONResponse({"book": book}, headers=HDR)
    return await run_in_threadpool(_work)
