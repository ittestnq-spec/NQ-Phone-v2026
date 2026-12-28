"""Dinstar بيرجّع 503 لما العميل مايردش بعد ما يرن ~56 ثانية — ده «لم يرد» مش «الخط مشغول» ومش مكالمة فيها مشكلة"""
from pathlib import Path
R = Path(__file__).resolve().parent.parent
ph = (R / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
assert ph == (R / "desktop/web/phone/phone.html").read_text(encoding="utf-8")
assert "NOANS_503_AFTER: 25" in ph
assert "const noAns503 = !info.answered" in ph and "!noAns503 && (code === 488" in ph
assert '(code === 503 || code === 502 || q === 34) && waited >= NQDiag.NOANS_503_AFTER' in ph
i, j = ph.index("waited >= NQDiag.NOANS_503_AFTER)\n      return { k: \"noans\""), ph.index('t: "الخط مشغول أو مفيش شبكة على الشريحة"')
assert i < j, "قاعدة «لم يرد» لازم تيجي قبل «الخط مشغول»"
print("PASS noans 503")

# 4.75: صوت من الشبكة من غير «رد» → الجرس يقف، و503 بعدها = «اتقطعت من الجيت واي» (مش «لم يرد») ومكالمة فيها مشكلة
assert "packetsReceived" in ph and "s._nqEm" in ph, "اكتشاف الصوت بالباكتات"
assert "const earlyHeard = !!(s && s._nqSig && s._nqSig.early)" in ph and "&& !earlyHeard;" in ph
assert 't: "المكالمة اتقطعت من الجيت واي"' in ph
print("PASS early media cut")
