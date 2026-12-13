"""استمرار المكالمة (NQCont في phone.html — كل المنصات)

بيشغّل الكود الحقيقي في Node على مكالمة متمثّلة:
- النت وقع وسط المكالمة (ICE disconnected لمدة 4 ثواني / failed) → ICE restart (re-INVITE) — مرة كل 12 ثانية، 3 بالكتير
- الاتصال بالسنترال واقع → بيستنى، وأول ما يرجع يعمل الـ restart
- الاتصال بالسنترال رجع والصوت سليم → re-INVITE عادي بس (يجدد الطريق عشان قفل العميل يوصل — ضد شاشة «الزومبي»)
- مكالمة متعلّقة / مكالمة جماعية → مابيلمسش حاجة
- فحص الاتصال (OPTIONS كل 25 ثانية) بقى شغال في كل المنصات مش الويندوز بس
"""
import json, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "app/src/main/assets/phone.html").read_text(encoding="utf-8")


def cut(start, end):
    i = SRC.index(start)
    return SRC[i:SRC.index(end, i)]


def main():
    assert SRC == (ROOT / "desktop/web/phone/phone.html").read_text(encoding="utf-8"), "شغّل node desktop/scripts/sync-web.js"
    assert "NQCont.wire(s);" in SRC and "NQCont.onConnected()" in SRC and "\nNQGuard.start();" in SRC
    assert SRC.count("const NQCont") == 1
    if not shutil.which("node"):
        print("SKIP (no node)"); return
    js = cut("const NQCont = {", "window.NQCont = NQCont;")
    harness = r"""
const diag = [], toasts = []; global.NQDiag = { add: (k, m) => diag.push(k + ":" + m) }; global.toast = t => toasts.push(t); global.window = {};
let connected = true; const reneg = [];
const NQPhone = global.NQPhone = { ua: { isConnected: () => connected }, conf: null, held: null, peer: "0555" };
function mk() { const h = {}; const s = { ended: false, est: true, hold: { local: false, remote: false }, ice: "connected", rcv: 0,
  isEnded() { return this.ended; }, isEstablished() { return this.est; }, isOnHold() { return this.hold; },
  on(e, f) { (h[e] = h[e] || []).push(f); }, emit(e) { (h[e] || []).forEach(f => f()); },
  renegotiate(o, cb) { reneg.push(!!(o.rtcOfferConstraints && o.rtcOfferConstraints.iceRestart)); cb && cb(); return true; } };
  s.connection = { get iceConnectionState() { return s.ice; }, getStats: async () => new Map([["i", { type: "inbound-rtp", kind: "audio", packetsReceived: s.rcv }]]) };
  return s; }
""" + js + r"""
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const o = {};
  let s = mk(); NQPhone.session = s; NQCont.wire(s); s.emit("confirmed"); clearInterval(NQCont.iv);
  // صوت سليم: مفيش حاجة
  s.rcv = 10; await NQCont._tick(); s.rcv = 20; await NQCont._tick(); o.healthyNoop = reneg.length === 0;
  // ICE disconnected مرتين (4 ثواني) → restart
  s.ice = "disconnected"; await NQCont._tick(); o.oneTickNoop = reneg.length === 0; await NQCont._tick();
  o.restart = reneg.length === 1 && reneg[0] === true && toasts.includes("📶 الصوت اتقطع — بنرجّعه…") && toasts.includes("✅ الصوت رجع");
  // في خلال 12 ثانية مابيكررش
  s.ice = "failed"; await NQCont._tick(); o.rateLimited = reneg.length === 1;
  // 3 بالكتير
  for (let i = 0; i < 5; i++) { NQCont.st.last = 0; await NQCont._tick(); } o.max3 = reneg.length === 3;
  // الاتصال بالسنترال واقع → يستنى، ولما يرجع يعمل restart
  s = mk(); NQPhone.session = s; NQCont.wire(s); s.emit("confirmed"); clearInterval(NQCont.iv); reneg.length = 0;
  connected = false; s.ice = "failed"; await NQCont._tick(); o.waitsForWs = reneg.length === 0 && !!NQCont.st.pend;
  connected = true; NQCont.onConnected(); await sleep(1300); o.restartAfterWs = reneg.length === 1 && reneg[0] === true;
  // الاتصال رجع والصوت سليم → re-INVITE عادي (من غير ICE restart)
  s = mk(); NQPhone.session = s; NQCont.wire(s); s.emit("confirmed"); clearInterval(NQCont.iv); reneg.length = 0;
  NQCont.onConnected(); await sleep(1300); o.refreshOnly = reneg.length === 1 && reneg[0] === false;
  // صوت العميل واقف 10 ثواني → بيتسجّل بس
  s.rcv = 5; for (let i = 0; i < 7; i++) await NQCont._tick(); o.silenceLogged = diag.some(d => d.startsWith("call_bad:no inbound audio")) && reneg.length === 1;
  // مكالمة جماعية / مكالمة اتقفلت → مابيلمسش
  reneg.length = 0; NQPhone.conf = {}; s.ice = "failed"; NQCont.st.last = 0; NQCont.st.tries = 0; await NQCont._tick(); await NQCont._tick(); o.confUntouched = reneg.length === 0; NQPhone.conf = null;
  s.ended = true; s.emit("ended"); o.stoppedOnEnd = NQCont.s === null;
  console.log(JSON.stringify(o));
})().catch(e => console.log(JSON.stringify({ error: String(e.stack || e) })));
"""
    r = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=60)
    line = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        o = json.loads(line)
    except ValueError:
        print(r.stdout, r.stderr); sys.exit(1)
    if "error" in o:
        print(o["error"]); sys.exit(1)
    keys = ["healthyNoop", "oneTickNoop", "restart", "rateLimited", "max3", "waitsForWs", "restartAfterWs", "refreshOnly", "silenceLogged", "confUntouched", "stoppedOnEnd"]
    bad = [k for k in keys if o.get(k) is not True]
    for k in keys:
        print(("PASS " if k not in bad else "FAIL ") + k)
    if bad:
        sys.exit(1)
    print("ALL OK")


if __name__ == "__main__":
    main()
