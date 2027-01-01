"""تطبيق الإدارة (NQ Admin): ملخص كل مندوب في فترة — المكالمات الصادرة، اللي أكتر من دقيقتين، اللي اترد عليها،
ونسبة تحقيق التارجت (التارجت = عدد مكالمات مردود عليها في اليوم × أيام الشغل في الفترة، الافتراضي 100).
المدير بيشوف الكل، قائد الفريق فريقه، والمندوب نفسه بس (نفس صلاحيات اللوحة)."""
import datetime as dt

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
CTX = {"calls": lambda a, b: [], "reps": lambda: [], "teams": lambda: {}, "scope": lambda: None,
       "workdays": None, "is_workday": None, "holiday": None, "today": None, "hr": lambda: {}}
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


# ---------------- الحضور الشهري: كل موظف بدأ أول مكالمة امتى في كل يوم شغل، وغاب كام يوم ----------------
# «حاضر» = في اليوم ده عمل مكالمة صادرة (أي نتيجة) أو رد على مكالمة جاية. «غايب» = يوم شغل (الأحد → الخميس، من غير
# الأجازات الرسمية المتسجلة في تقويم الشغل) عدّى من غير ولا مكالمة. النهارده مابيتعدّش غياب لحد ما اليوم يخلص.
def _is_workday(d: dt.date) -> bool:
    if CTX.get("is_workday"):
        try:
            return bool(CTX["is_workday"](d))
        except Exception:  # noqa: BLE001
            pass
    return d.weekday() in {6, 0, 1, 2, 3}


def _holiday(d: dt.date) -> str:
    try:
        return (CTX["holiday"](d) or "") if CTX.get("holiday") else ""
    except Exception:  # noqa: BLE001
        return ""


def _today() -> dt.date:
    try:
        return CTX["today"]() if CTX.get("today") else dt.date.today()
    except Exception:  # noqa: BLE001
        return dt.date.today()


AR_DOW = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الأحد"]


def attendance(month: str, mode: str = "") -> dict:
    y, m = (int(x) for x in month.split("-"))
    a = dt.date(y, m, 1)
    b = (a + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    today = _today()
    days = []
    d = a
    while d <= b:
        work = _is_workday(d)
        days.append({"date": d.isoformat(), "dow": AR_DOW[d.weekday()], "day": d.day, "work": work,
                     "holiday": "" if work else _holiday(d), "past": d < today, "today": d == today})
        d += dt.timedelta(days=1)
    sc = CTX["scope"]()
    admin = sc is None                       # الرواتب للمدير بس
    allowed = {str(x) for x in sc["exts"]} if sc else None
    td = CTX["teams"]() or {}
    teams = {str(t.get("id")): t.get("name", "") for t in td.get("teams", [])}
    assign = {str(k): str(v) for k, v in (td.get("assign") or {}).items()}
    try:
        hr = CTX["hr"]() or {}
    except Exception:  # noqa: BLE001
        hr = {}
    reps = {}
    for r in CTX["reps"]() or []:
        e = str(r.get("id") or "")
        if not e or (allowed is not None and e not in allowed) or r.get("hidden") or r.get("suspended"):
            continue
        h = hr.get(e) or {}
        wm = h.get("mode") if h.get("mode") in ("online", "office") else "office"
        if mode in ("online", "office") and wm != mode:
            continue
        reps[e] = {"ext": e, "name": r.get("name") or e, "team": teams.get(assign.get(e) or str(r.get("team") or ""), ""), "days": {},
                   "mode": wm, "salary": (float(h.get("salary") or 0) if admin else None)}
    end = min(b, today)
    if end >= a:
        for c in CTX["calls"](a, end) or []:
            e = str(c.get("ext") or "")
            if e not in reps:
                continue
            if not (c.get("dir") == "out" or (c.get("dir") == "in" and c.get("status") == "تم الرد")):
                continue
            t = str(c.get("time") or "")
            if len(t) < 16:
                continue
            day, hm = t[:10], t[11:16]
            x = reps[e]["days"].setdefault(day, {"first": hm, "last": hm, "n": 0})
            x["n"] += 1
            if hm < x["first"]:
                x["first"] = hm
            if hm > x["last"]:
                x["last"] = hm
    work_days = [x for x in days if x["work"]]
    counted = [x for x in work_days if x["past"]]           # الأيام اللي خلصت — عليها الغياب
    rows = []
    for r in reps.values():
        present = [x for x in work_days if x["date"] in r["days"]]
        absent = [x["date"] for x in counted if x["date"] not in r["days"]]
        extra = [x["date"] for x in days if not x["work"] and x["date"] in r["days"]]
        firsts = [r["days"][x["date"]]["first"] for x in present]
        mins = [int(h) * 60 + int(mm) for h, mm in (f.split(":") for f in firsts)]
        avg = sum(mins) // len(mins) if mins else None
        rows.append({**r, "workdays": len(counted) + (1 if any(x["today"] for x in work_days) and any(x["today"] and x["date"] in r["days"] for x in work_days) else 0),
                     "present": len(present), "absent": len(absent), "absentDays": absent, "extraDays": extra,
                     "avgStart": f"{avg // 60:02d}:{avg % 60:02d}" if avg is not None else "",
                     "earliest": min(firsts) if firsts else "", "latest": max(firsts) if firsts else ""})
        sal = r.get("salary")
        if sal:   # قيمة اليوم = الراتب ÷ أيام الشغل في الشهر كله، والخصم = قيمة اليوم × أيام الغياب
            rate = sal / max(1, len(work_days))
            rows[-1].update(dayRate=round(rate, 2), deduction=round(rate * len(absent), 2), net=round(sal - rate * len(absent), 2))
    rows.sort(key=lambda x: (-x["absent"], x["name"]))
    return {"month": month, "from": a.isoformat(), "to": b.isoformat(), "today": today.isoformat(), "days": days,
            "workdays": len(work_days), "counted": len(counted), "rows": rows,
            "admin": admin, "mode": mode,
            "total": {"absent": sum(x["absent"] for x in rows), "present": sum(x["present"] for x in rows), "reps": len(rows),
                      "salary": round(sum(x.get("salary") or 0 for x in rows), 2), "deduction": round(sum(x.get("deduction") or 0 for x in rows), 2),
                      "net": round(sum((x.get("net") if x.get("net") is not None else (x.get("salary") or 0)) for x in rows), 2)}}


@router.get("/api/mgr/attendance")
def api_attendance(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), mode: str = Query("")):
    y, m = (int(x) for x in month.split("-"))
    if not (2020 <= y <= 2100 and 1 <= m <= 12):
        raise HTTPException(400, "الشهر مش صح")
    return attendance(month, mode if mode in ("online", "office") else "")
