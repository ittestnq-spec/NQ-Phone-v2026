"""نوع شغل كل موظف (أونلاين / أوفيس) وراتبه — للمدير بس (قادة الفرق والمناديب ممنوعين حتى من القراية).
بيتحفظ في DATA/hr.json (صلاحيات 600). تقرير الحضور بيفلتر بيه وبيحسب خصم الغياب من الراتب."""
import json
import os
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException

router = APIRouter()
CTX = {"dir": Path("/var/lib/nq-calls")}
MODES = ("online", "office")


def _f() -> Path:
    return Path(CTX["dir"]) / "hr.json"


def load() -> dict:
    try:
        d = json.loads(_f().read_text(encoding="utf-8"))
        return {str(k): v for k, v in (d.get("reps") or {}).items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        return {}


def get(ext) -> dict:
    x = load().get(str(ext)) or {}
    return {"mode": x.get("mode") if x.get("mode") in MODES else "office", "salary": x.get("salary") or 0}


@router.get("/api/hr")
def api_get():
    return {"reps": load()}


@router.put("/api/hr")
def api_put(body: dict = Body(...)):
    reps = body.get("reps")
    if not isinstance(reps, dict) or len(reps) > 2000:
        raise HTTPException(400, "البيانات مش صح")
    out = {}
    for k, v in reps.items():
        k = "".join(ch for ch in str(k) if ch.isdigit())[:6]
        if not k or not isinstance(v, dict):
            continue
        mode = v.get("mode") if v.get("mode") in MODES else "office"
        try:
            sal = round(float(v.get("salary") or 0), 2)
        except (TypeError, ValueError):
            raise HTTPException(400, f"راتب التحويلة {k} مش رقم")
        if sal < 0 or sal > 10_000_000:
            raise HTTPException(400, f"راتب التحويلة {k} مش منطقي")
        out[k] = {"mode": mode, "salary": sal}
    f = _f()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"reps": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(f)
    return {"reps": out}
