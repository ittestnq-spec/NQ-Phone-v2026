"""إجبار المناديب على آخر نسخة من البرنامج (أندرويد / ويندوز / آيفون).
- آخر نسخة أندرويد وويندوز بتتكتب من الريبو وقت nq-update (install.sh ← client_versions.json).
- الإجبار مابيبدأش غير بعد GRACE دقيقة من ما النسخة الجديدة تظهر — عشان الـ APK/EXE ياخد وقته يتبني على GitHub،
  وإلا المندوب هينزّل النسخة القديمة ويفضل محبوس.
- الآيفون بيتوزّع من TestFlight يدوي، فمالوش إجبار غير لو المدير حط أقل نسخة ورابط من اللوحة.
- المدير يقدر يقفل الإجبار كله من الإعدادات."""
import datetime as dt
import json
import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()
HDR = {"Access-Control-Allow-Origin": "*"}
REPO = "https://github.com/ittestnq-spec/NQ-Phone-v2026/releases/latest/download/"
CTX = {"dir": Path("/var/lib/nq-calls"), "app": Path(__file__).resolve().parent, "scope": lambda: None}
GRACE_MIN = 20


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _rj(p: Path, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return d


def vkey(v) -> tuple:
    """"7.0.28" / "v7.0.28" / "Win 2.8.5 · 4.63" → (7, 0, 28)"""
    m = re.search(r"\d+(?:\.\d+)*", str(v or ""))
    return tuple(int(x) for x in m.group(0).split(".")) if m else ()


def settings() -> dict:
    s = {"enforce": True, "iosMin": "", "iosUrl": ""}
    s.update(_rj(CTX["dir"] / "client_update.json", {}))
    return s


def latest() -> dict:
    """آخر نسخة لكل منصة + من إمتى ظهرت (عشان مهلة البناء)"""
    cur = _rj(CTX["app"] / "client_versions.json", {})
    seen_p = CTX["dir"] / "client_seen.json"
    seen = _rj(seen_p, {})
    ch = False
    for k, v in cur.items():
        if v and (seen.get(k) or {}).get("v") != v:
            seen[k] = {"v": v, "since": _now().isoformat()}
            ch = True
    if ch:
        try:
            seen_p.write_text(json.dumps(seen), encoding="utf-8")
        except OSError:
            pass
    return seen


def info() -> dict:
    s, seen = settings(), latest()
    out = {"enforce": bool(s["enforce"])}
    for k, url in (("android", REPO + "NQPhone.apk"), ("windows", REPO + "NQ-Phone-Setup.exe")):
        x = seen.get(k) or {}
        try:
            ready = (_now() - dt.datetime.fromisoformat(x["since"])).total_seconds() >= GRACE_MIN * 60
        except (KeyError, ValueError):
            ready = False
        out[k] = {"latest": x.get("v", ""), "url": url, "active": bool(s["enforce"] and x.get("v") and ready)}
    out["ios"] = {"latest": s["iosMin"], "url": s["iosUrl"], "active": bool(s["enforce"] and s["iosMin"] and s["iosUrl"])}
    return out


@router.get("/app/client-version")
def client_version():
    """البرنامج بيسأل كل ما يفتح: آخر نسخة ورابطها، والإجبار شغّال ولا لأ"""
    return JSONResponse(info(), headers=HDR)


@router.get("/api/client-update")
def get_update():
    return {**settings(), "info": info()}


@router.put("/api/client-update")
async def put_update(request: Request):
    if CTX["scope"]() is not None:   # المدير بس
        return JSONResponse({"detail": "للمدير بس"}, 403)
    b = await request.json()
    s = settings()
    if "enforce" in b:
        s["enforce"] = bool(b["enforce"])
    if "iosMin" in b:
        v = str(b["iosMin"] or "").strip()[:20]
        if v and not vkey(v):
            return JSONResponse({"detail": "رقم نسخة الآيفون مش مفهوم (مثال 1.1.0)"}, 400)
        s["iosMin"] = v
    if "iosUrl" in b:
        u = str(b["iosUrl"] or "").strip()[:300]
        if u and not u.startswith("https://"):
            return JSONResponse({"detail": "الرابط لازم يبدأ بـ https://"}, 400)
        s["iosUrl"] = u
    (CTX["dir"] / "client_update.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, **s, "info": info()}
