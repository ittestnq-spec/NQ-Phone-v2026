"""تطبيق الإدارة (NQ Admin): ملخص كل مندوب في فترة — المكالمات الصادرة، اللي أكتر من دقيقتين، اللي اترد عليها،
ونسبة تحقيق التارجت (التارجت = عدد مكالمات مردود عليها في اليوم × أيام الشغل في الفترة، الافتراضي 100).
المدير بيشوف الكل، قائد الفريق فريقه، والمندوب نفسه بس (نفس صلاحيات اللوحة)."""
import datetime as dt

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
CTX = {"calls": lambda a, b: [], "reps": lambda: [], "teams": lambda: {}, "scope": lambda: None,
       "workdays": None}
LONG_SEC = 120   # «أكتر من دقيقتين»


def _workdays(a: dt.date, b: dt.date) -> int:
    if CTX.get("workdays"):
        try:
            return max(1, int(CTX["workdays"](a, b)))
        except Exception:  # noqa: BLE001
            pass
    n, d = 0, a
    while d <= b:
        n += d.weekday() in {6, 0, 1, 2, 3}   # الأحد → الخميس
        d += dt.timedelta(days=1)
    return max(1, n)


def summary(a: dt.date, b: dt.date, per_day: int = 100) -> dict:
    sc = CTX["scope"]()
    allowed = {str(x) for x in sc["exts"]} if sc else None
    td = CTX["teams"]() or {}
    teams = {str(t.get("id")): t.get("name", "") for t in td.get("teams", [])}
    assign = {str(k): str(v) for k, v in (td.get("assign") or {}).items()}
    reps = {}
    for r in CTX["reps"]() or []:
        e = str(r.get("id") or "")
        if not e or (allowed is not None and e not in allowed) or r.get("hidden") or r.get("suspended"):
            continue
        reps[e] = {"ext": e, "name": r.get("name") or e, "team": teams.get(assign.get(e) or str(r.get("team") or ""), ""),
                   "out": 0, "answered": 0, "long": 0, "talkSec": 0}
    for c in CTX["calls"](a, b) or []:
        e = str(c.get("ext") or "")
        if c.get("dir") != "out" or e not in reps:
            continue
        x = reps[e]
        x["out"] += 1
        if c.get("status") == "تم الرد":
            x["answered"] += 1
            x["talkSec"] += int(c.get("talkSec") or 0)
        if int(c.get("talkSec") or 0) > LONG_SEC:
            x["long"] += 1
    days = _workdays(a, b)
    target = per_day * days
    rows = []
    for x in reps.values():
        x["target"] = target
        x["pct"] = round(100 * x["answered"] / target, 1) if target else 0
        rows.append(x)
    rows.sort(key=lambda x: (-x["pct"], -x["out"], x["name"]))
    tot = {k: sum(x[k] for x in rows) for k in ("out", "answered", "long", "talkSec")}
    tot["target"] = target * len(rows)
    tot["pct"] = round(100 * tot["answered"] / tot["target"], 1) if tot["target"] else 0
    return {"from": a.isoformat(), "to": b.isoformat(), "days": days, "perDay": per_day, "rows": rows, "total": tot}


@router.get("/api/mgr/summary")
def api_summary(date_from: dt.date = Query(alias="from"), date_to: dt.date = Query(alias="to"),
                per_day: int = Query(100, alias="perDay")):
    if date_to < date_from or (date_to - date_from).days > 400:
        raise HTTPException(400, "الفترة لازم تكون سنة أو أقل")
    return summary(date_from, date_to, max(1, min(per_day, 1000)))
