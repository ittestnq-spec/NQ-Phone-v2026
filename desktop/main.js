// NQ Phone لويندوز — برنامج واحد: التليفون + لوحة التحكم في شباك واحد بقائمة جانبية.
// التليفون شغّال طول الوقت في الخلفية (عشان المكالمات توصل) حتى وأنت بتتصفح الداشبورد.
const { app, BrowserWindow, WebContentsView, Tray, Menu, shell, session, ipcMain, Notification, nativeImage, protocol, net, powerMonitor, screen, globalShortcut } = require("electron");
const path = require("path");
const os = require("os");
const crypto = require("crypto");
const { spawn } = require("child_process");
const fs = require("fs");
const { pathToFileURL } = require("url");

// ---------- الإعدادات ----------
function readCfg() { try { return JSON.parse(fs.readFileSync(path.join(app.getPath("userData"), "config.json"), "utf8")); } catch (e) { return {}; } }
function writeCfg(o) { try { fs.writeFileSync(path.join(app.getPath("userData"), "config.json"), JSON.stringify({ ...readCfg(), ...o })); } catch (e) {} }
const SERVER = process.env.NQ_SERVER || "https://3.89.245.93.sslip.io/phone/";
const ORIGIN = new URL(SERVER).origin, HOST = new URL(SERVER).host;
const PHONE_URL = ORIGIN + "/phone/", DASH_URL = process.env.NQ_DASH || ORIGIN + "/calls/";

const THEMES = { light: { side: "#0F2A44", sym: "#C9D1E6", top: "#FFFFFF", topSym: "#14202E" }, dark: { side: "#08111C", sym: "#C9D1E6", top: "#13202F", topSym: "#C9D1E6" } };
// أزرار الويندوز: على القايمة الغامقة لونها زي القايمة، وفي وضع القايمة المصغّرة (بتبقى تحت الشريط العلوي) لونها زي الشريط العلوي
function ovlOpts() { const t = THEMES[theme], mini = sideW <= 100; return { color: mini ? t.top : t.side, symbolColor: mini ? t.topSym : t.sym, height: focusMode ? topH : (mini ? 64 : 44) }; }
function applyOverlay() { try { win && win.setTitleBarOverlay && win.setTitleBarOverlay(ovlOpts()); } catch (e) {} }
let win = null, tray = null, quitting = false, phoneV = null, dashV = null, section = "phone", sideW = 256, topH = 64, theme = "light", noAuto = false;
let callActive = false, phoneLoadedAt = Date.now();

if (!app.requestSingleInstanceLock()) { app.quit(); }
// الاتصال من الـ CRM: روابط tel: و callto: و nqcall: بتفتح البرنامج (أو بتتبعت للنسخة المفتوحة) والرقم بيتكتب في شاشة الاتصال
function numFromArgs(argv) {
  for (const a of argv || []) {
    const m = /^(?:tel|callto|sip|nqcall):(?:\/\/)?(?:dial\/)?(.+)$/i.exec(String(a).trim());
    if (!m) continue;
    let n = ""; try { n = decodeURIComponent(m[1]); } catch (e) { n = m[1]; }
    n = n.split("@")[0].split("?")[0].replace(/[^\d+*#]/g, "").slice(0, 20);
    if (n.replace(/\D/g, "").length >= 2) return n;
  }
  return "";
}
let pendingDial = "";
function dialFromCrm(n) {
  if (!n) return;
  pendingDial = n;
  if (win) { setSection("phone"); showWin(); }
  const wc = phoneV && phoneV.webContents;
  if (!wc || wc.isDestroyed() || wc.isLoading()) return;   // هيتكتب أول ما صفحة التليفون تخلص تحميل
  pendingDial = "";
  wc.executeJavaScript(`try{show("scrDial");NQHome.fill(${JSON.stringify(n)});const d=document.getElementById("dialNum");d&&d.focus()}catch(e){}`).catch(() => {});
}
app.on("second-instance", (e, argv) => { showWin(); dialFromCrm(numFromArgs(argv)); });
pendingDial = numFromArgs(process.argv);
app.setAppUserModelId("sa.nq.phone");
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
app.commandLine.appendSwitch("disable-background-timer-throttling");
app.commandLine.appendSwitch("disable-renderer-backgrounding");
app.commandLine.appendSwitch("disable-backgrounding-occluded-windows");
// وضع التوافق: أجهزة كارت شاشتها بيوقع (تعريفات قديمة) بتخلّي البرنامج يهنّج — بنشغّل من غيره.
// بيتفعّل لوحده بعد ما كارت الشاشة يقع مرتين، أو من قايمة الأيقونة.
const NO_GPU = !!readCfg().noGpu;
if (NO_GPU) app.disableHardwareAcceleration();

protocol.registerSchemesAsPrivileged([]);

function showWin() { if (!win) return; if (win.isMinimized()) win.restore(); win.show(); win.focus(); stuckCallCheck(); }

/* فحص احتياطي (2.6.2 — شاشة معلقة): لو شاشة المكالمة ظاهرة من غير جلسة
   حية (جلسة يتيمة علّقت من غير إشعار انتهاء)، بنرجّع اللوحة. ده ضمان
   تاني فوق حارس phone-extra.js — بيشتغل حتى لو phone-extra.js ما
   اتنفذش في الفيو لأي سبب. مكالمة حية فعلاً (جلسة مش منتهية وأقل من
   75 ثانية من غير رد، أو متجاوبة) مابتتلمسش أبداً. */
function stuckCallCheck() {
  const wc = phoneV && phoneV.webContents;
  if (!wc || wc.isDestroyed() || wc.isLoading()) return;
  wc.executeJavaScript(`(function(){try{
    var c=document.getElementById('scrCall'),i=document.getElementById('scrIncoming');
    var on=(c&&c.classList.contains('on'))||(i&&i.classList.contains('on'));
    if(!on) return 'ok';
    var P=window.NQPhone; if(!P) return 'nophone';
    var s=P.session,held=P.held;
    if(!s||(s.isEnded&&s.isEnded())){
      if(held&&!(held.isEnded&&held.isEnded())){try{P.backToHeld();}catch(e){} return 'held';}
      try{P._forceReset();}catch(e){try{show('scrDial');}catch(_){}} return 'reset';
    }
    try{if(P._clearStale&&P._clearStale()) return 'stale';}catch(e){}
    return 'live';
  }catch(e){return 'err';}})()`).then(r => { if (r === 'reset' || r === 'stale' || r === 'held') diag('call_stuck', 'stuck call screen cleared: ' + r); }).catch(() => {});
}

// ---------- نسخة التليفون المدمجة (فيها تحسينات الصوت وانتظار المكالمات) بتتخدم على نفس عنوان السيرفر ----------
const WEB = path.join(__dirname, "web", "phone");
function bundledPhone() {
  session.defaultSession.protocol.handle("https", (req) => {
    try {
      const u = new URL(req.url);
      if (u.host === HOST && (u.pathname === "/phone" || u.pathname.startsWith("/phone/"))) {
        let rel = u.pathname.replace(/^\/phone\/?/, "");
        if (!rel || rel === "index.html") rel = "phone.html";
        const f = path.normalize(path.join(WEB, rel));
        if (f.startsWith(WEB) && fs.existsSync(f) && fs.statSync(f).isFile()) {
          if (rel === "phone.html") {
            const html = fs.readFileSync(f, "utf8").replace(/__VER__/g, app.getVersion());
            return new Response(html, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
          }
          return net.fetch(pathToFileURL(f).toString());
        }
      }
    } catch (e) {}
    return net.fetch(req, { bypassCustomProtocolHandlers: true });
  });
}

// لينك من الصفحة: يتفتح بره بس لو نوعه آمن — مش file: ولا أي بروتوكول بيشغّل برامج على الجهاز
const SAFE_EXT = new Set(["http:", "https:", "mailto:", "tel:", "sms:", "whatsapp:"]);
function safeOpen(u) {
  try { const x = new URL(u); if (SAFE_EXT.has(x.protocol)) shell.openExternal(x.toString()); else diag("main_err", "blocked link " + x.protocol); } catch (e) {}
}

// ---------- ثبات وحماية من الأعطال + سجل الأعطال ----------
// كل حدث بيتكتب في %APPDATA%\NQ Phone\logs\YYYY-MM-DD.jsonl (آخر 14 يوم)، وبيتبعت لصفحة التليفون
// اللي بتبعته للسيرفر (لوحة «🩺 صحة الأجهزة»). من قايمة الأيقونة: «فتح فولدر السجلات» و«بلّغ عن مشكلة».
const LOG_DIR = () => path.join(app.getPath("userData"), "logs");
function writeLog(ev) {
  try { fs.mkdirSync(LOG_DIR(), { recursive: true });
    fs.appendFileSync(path.join(LOG_DIR(), new Date().toISOString().slice(0, 10) + ".jsonl"), JSON.stringify(ev) + "\n"); } catch (e) {}
}
function pruneLogs() {
  try { const cut = Date.now() - 14 * 864e5;
    fs.readdirSync(LOG_DIR()).forEach(f => { const p = path.join(LOG_DIR(), f); try { if (fs.statSync(p).mtimeMs < cut) fs.unlinkSync(p); } catch (e) {} }); } catch (e) {}
}
const pendingDiag = [];
// حدث من البرنامج نفسه (مش من الصفحة): يتكتب في الملف ويتبعت للصفحة عشان يوصل للسيرفر
function diag(k, m, d) {
  const ev = { t: new Date().toISOString(), k, m: m ? String(m).slice(0, 300) : "", d: Object.assign({ src: "win" }, d || {}) };
  writeLog(ev); pendingDiag.push(ev); if (pendingDiag.length > 200) pendingDiag.splice(0, pendingDiag.length - 200);
  diagToPage();
}
function diagToPage() {
  const wc = phoneV && phoneV.webContents;
  if (!pendingDiag.length || !wc || wc.isDestroyed() || wc.isLoading() || wc._nqHung) return;
  const evs = pendingDiag.splice(0);
  wc.executeJavaScript(`try{if(window.NQDiag){${JSON.stringify(evs)}.forEach(e=>NQDiag.add(e.k,e.m,e.d,1));true}else false}catch(e){false}`)
    .then(ok => { if (!ok) pendingDiag.unshift(...evs); }).catch(() => pendingDiag.unshift(...evs));
}
function logErr(m) { diag("main_err", m); }
process.on("uncaughtException", e => logErr(String(e && e.stack || e).slice(0, 300)));
process.on("unhandledRejection", e => logErr(String(e && e.stack || e).slice(0, 300)));
app.whenReady().then(() => {
  pruneLogs();
  try { ["nqcall", "callto", "tel"].forEach(p => app.setAsDefaultProtocolClient(p)); } catch (e) {}
  diag("start", "Win " + app.getVersion(), { os: os.release(), ram: Math.round(os.totalmem() / 1048576), cpu: (os.cpus()[0] || {}).model || "" });
  const kick = () => [phoneV, dashV].forEach(v => { try { if (v && !v.webContents.isDestroyed()) v.webContents.executeJavaScript("try{window.dispatchEvent(new Event('online'));if(window.NQPhone&&NQPhone.ua&&!NQPhone.ua.isConnected())NQPhone.ua.start();}catch(e){}"); } catch (e) {} });
  try {
    powerMonitor.on("suspend", () => diag("sleep"));
    powerMonitor.on("resume", () => { diag("wake"); setTimeout(kick, 3000); setTimeout(repaint, 2000); });
    powerMonitor.on("lock-screen", () => writeLog({ t: new Date().toISOString(), k: "lock" }));
    powerMonitor.on("unlock-screen", () => { writeLog({ t: new Date().toISOString(), k: "unlock" }); setTimeout(kick, 1500); setTimeout(repaint, 1500); });
  } catch (e) {}
  setInterval(kick, 60000);
  setInterval(stuckCallCheck, 10000);
  setInterval(blankCheck, 20000);
  // كارت الشاشة / خدمة الصوت وقعت
  let gpuFalls = 0;
  app.on("child-process-gone", (e, d) => { if (!d || d.reason === "clean-exit") return;
    diag(d.type === "GPU" ? "gpu_gone" : "render_gone", d.type + " " + d.reason, { code: d.exitCode || 0, noGpu: NO_GPU ? 1 : 0 });
    if (d.type === "GPU") { setTimeout(repaint, 1500); setTimeout(repaint, 4000); }
    if (d.type === "GPU" && !NO_GPU && ++gpuFalls >= 2 && !readCfg().noGpu) {
      writeCfg({ noGpu: true }); diag("main_err", "GPU crashed twice → compatibility mode next start");
      try { new Notification({ title: "NQ Phone", body: "كارت الشاشة وقع أكتر من مرة — البرنامج هيشتغل في وضع التوافق من المرة الجاية عشان مايهنّجش." }).show(); } catch (z) {}
    } });
  // الذاكرة كل 10 دقايق في الملف بس، ولو عالية جدًا تتبعت
  setInterval(() => {
    try { const mb = Math.round(app.getAppMetrics().reduce((a, x) => a + ((x.memory && x.memory.workingSetSize) || 0), 0) / 1024);
      writeLog({ t: new Date().toISOString(), k: "mem", d: { mb } });
      if (mb > 1500) diag("mem_high", "", { mb }); } catch (e) {}
  }, 600000);
  setInterval(diagToPage, 15000);
  // تحديث هادي لصفحة التليفون كل 8 ساعات (لما تكون فاضية): البرنامج بيفضل مفتوح أيام، والصفحة بتتقل مع الوقت
  setInterval(() => {
    const wc = phoneV && phoneV.webContents;
    if (!wc || wc.isDestroyed() || wc.isLoading() || callActive || Date.now() - phoneLoadedAt < 8 * 3600e3) return;
    wc.executeJavaScript(`(function(){try{const on=document.querySelector(".screen.on");const d=document.getElementById("dialNum");
      const busy=!!(window.NQPhone&&NQPhone.session)||!!(window.NQPhone&&NQPhone.held)||(d&&d.textContent.trim())||(document.activeElement&&/INPUT|TEXTAREA/.test(document.activeElement.tagName))||!on||on.id!=="scrDial";
      return !busy}catch(e){return false}})()`).then(idle => { if (idle && !callActive) { diag("reload", "idle refresh after " + Math.round((Date.now() - phoneLoadedAt) / 3600e3) + "h"); wc.reload(); } }).catch(() => {});
  }, 15 * 60 * 1000);
});

// ---------- الشباك والـ views ----------
function mkView(url, kind) {
  const v = new WebContentsView({ webPreferences: { preload: path.join(__dirname, "preload-view.js"), contextIsolation: true, sandbox: false, backgroundThrottling: false, spellcheck: false } });
  v.kind = kind; v.setVisible(false);
  const wc = v.webContents;
  wc.setWindowOpenHandler(({ url: u }) => {
    try { const x = new URL(u); if (x.protocol === "https:" && x.host === HOST) { wc.loadURL(u); return { action: "deny" }; } } catch (e) {}
    safeOpen(u); return { action: "deny" };
  });
  // البرنامج مايفتحش جواه غير صفحات السيرفر بتاعنا — أي حاجة تانية تتفتح بره (لو نوعها آمن) أو تترفض
  wc.on("will-navigate", (e, u) => {
    let x = null; try { x = new URL(u); } catch (z) {}
    if (x && x.protocol === "https:" && x.host === HOST) return;
    e.preventDefault(); safeOpen(u);
  });
  /* 2.8.5: كانت بتعيد كل 5 ثواني للأبد — لوحة التحكم سجّلت 1124 فشل في يومين (ERR_UNEXPECTED)، وكل محاولة
     بتحمّل صفحة كاملة في الخلفية وتتقّل الجهاز. دلوقتي: 5 ← 10 ← 20 ← 40 ← 60 ثانية، والتسجيل أول مرة وكل 20 مرة. */
  let failN = 0;
  wc.on("did-finish-load", () => { if (/^https:/.test(wc.getURL())) failN = 0; });
  wc.on("did-fail-load", (e, code, desc, u, isMain) => {
    if (!isMain || code === -3) return;
    failN++;
    if (failN === 1 || failN % 20 === 0) diag("load_fail", kind + " " + desc, { code, n: failN });
    wc.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(
      `<html dir="rtl"><body style="font-family:Segoe UI,Tahoma;text-align:center;padding:90px 20px;color:#47516b;background:#f4f6f8"><div style="font-size:52px">📡</div><h2>مش قادر يوصل للسيرفر</h2><p style="opacity:.7">بيحاول تاني لوحده كل 5 ثواني…</p><p style="opacity:.55;font-size:13px">لو المواقع التانية بتفتح عندك عادي، يبقى السيرفر بيتحدّث أو واقف لحظات — مش مشكلة في جهازك</p></body></html>`));
    setTimeout(() => { if (!wc.isDestroyed()) wc.loadURL(url); }, [5, 10, 20, 40, 60][Math.min(failN, 5) - 1] * 1000);
  });
  // لو الصفحة وقعت أو علقت: نرجّعها لوحدها من غير ما الموظف يعمل حاجة
  wc.on("render-process-gone", (e, d) => { diag("render_gone", kind + " " + (d && d.reason), { code: (d && d.exitCode) || 0, call: callActive ? 1 : 0 });
    if (!wc.isDestroyed()) setTimeout(() => { try { wc.reload(); } catch (z) {} }, 800); });
  // علقت: نستنى 20 ثانية. لو رجعت لوحدها خلاص. ولو في مكالمة شغالة مانعملش reload أبدًا (كان بيقطع المكالمة).
  wc.on("unresponsive", () => {
    wc._nqHung = Date.now(); diag("unresponsive", kind, { call: kind === "phone" && callActive ? 1 : 0 });
    clearTimeout(wc._nqHangT);
    const check = () => {
      if (wc.isDestroyed() || !wc._nqHung) return;
      if (kind === "phone" && callActive) { wc._nqHangT = setTimeout(check, 10000); return; }
      diag("reload", kind + " after hang " + Math.round((Date.now() - wc._nqHung) / 1000) + "s");
      // 2.8.6: الصفحة المعلقة مابتردش على reload — بنقفل الـ renderer بالقوة، و render-process-gone فوق بيرجّعها
      wc._nqHung = 0; try { wc.forcefullyCrashRenderer(); } catch (z) { try { wc.reload(); } catch (y) {} }
    };
    wc._nqHangT = setTimeout(check, 20000);
  });
  /* 2.8.6: صفحة التليفون فيها beforeunload (بيمنع الخروج بالغلط في المتصفح). جوه البرنامج ده كان بيمنع
     «خروج» و«إعادة تحميل» وإصلاح التعليق — فالبرنامج يفضل مفتوح ومايتقفلش غير من Task Manager.
     دلوقتي: بنتجاهله دايمًا، إلا لو فيه مكالمة شغالة وإحنا مش بنقفل البرنامج. */
  wc.on("will-prevent-unload", (e) => { if (quitting || !callActive) e.preventDefault(); });
  wc.on("responsive", () => { if (!wc._nqHung) return; const ms = Date.now() - wc._nqHung; wc._nqHung = 0; clearTimeout(wc._nqHangT); diag("responsive", kind, { ms }); });
  if (kind === "phone") wc.on("did-finish-load", () => { phoneLoadedAt = Date.now(); setTimeout(diagToPage, 3000); setTimeout(stuckCallCheck, 3000); if (pendingDial) setTimeout(() => dialFromCrm(pendingDial), 800); });
  hotkeys(wc);
  wc.on("dom-ready", () => { applyThemeTo(v); applyDensityTo(v); applyFontTo(v); applyZoom(); layout(); });
  wc.loadURL(url);
  win.contentView.addChildView(v);
  return v;
}

function layout() {
  if (!win) return;
  const b = win.getContentBounds(); const w = b.width, h = b.height;
  const r = { x: 0, y: topH, width: Math.max(0, w - sideW), height: Math.max(0, h - topH) };
  [phoneV, dashV].forEach(v => v && v.setBounds(r));
  applyOverlay();
}
let ovlOn = false;
function overlay(on) {
  ovlOn = !!on;
  if (on) { [phoneV, dashV].forEach(v => v && v.setVisible(false)); }
  else { if (phoneV) phoneV.setVisible(section === "phone"); if (dashV) dashV.setVisible(section === "dash"); }
}
/* 2.8.4 الشاشة البيضا: بعد ما الشباك يستخبى في الأيقونة ويرجع (أو يتصغّر، أو الجهاز يصحى من السكون،
   أو كارت الشاشة يقع) صفحة التليفون ساعات بتفضل بيضا لحد ما حاجة ترسمها من جديد — والقايمة الجانبية
   بتبان عادي لأنها بتترسم مع حركة الماوس. هنا بنرجّع المقاس والظهور ونطلب رسم كامل. مابيلمسش المكالمة. */
let repaintAt = 0;
function repaint() {
  if (!win || win.isDestroyed()) return;
  const n = Date.now(); if (n - repaintAt < 800) return; repaintAt = n;
  try { layout(); if (!ovlOn) { if (phoneV) phoneV.setVisible(section === "phone"); if (dashV) dashV.setVisible(section === "dash" && !focusMode); } } catch (e) {}
  [phoneV, dashV].forEach(v => { try { if (v && !v.webContents.isDestroyed()) v.webContents.invalidate(); } catch (e) {} });
}
/* 2.8.4: صفحة التليفون فاضية (مفيش ولا شاشة ظاهرة فيها) مرتين ورا بعض (40 ثانية) — نصلحها لوحدها.
   وقت مكالمة أو رنة مفيش reload أبدًا: بنرجّع شاشة المكالمة بس. */
let blankN = 0;
function blankCheck() {
  const wc = phoneV && phoneV.webContents;
  if (!win || win.isDestroyed() || !wc || wc.isDestroyed() || wc.isLoading() || wc._nqHung) return;
  if (!win.isVisible() || win.isMinimized() || section !== "phone" || ovlOn) { blankN = 0; return; }
  if (!/^https:/.test(wc.getURL())) return;   // صفحة «مش قادر يوصل للسيرفر» بتعيد المحاولة لوحدها
  let late = false; const to = setTimeout(() => { late = true; }, 5000);
  wc.executeJavaScript(`(function(){try{var s=document.querySelector(".screen.on");return !!(s&&s.getBoundingClientRect().height>40)}catch(e){return false}})()`).then(ok => {
    clearTimeout(to); if (late || wc.isDestroyed()) return;
    if (ok) { blankN = 0; return; }
    if (++blankN < 2) { repaint(); return; }
    blankN = 0;
    if (callActive || ringNum) { diag("blank", "phone page empty in call → call screen", { call: 1 });
      wc.executeJavaScript("try{show(NQPhone.direction==='in'&&!NQPhone.callStart?'scrIncoming':'scrCall')}catch(e){}").catch(() => {}); return; }
    diag("blank", "phone page empty → reload"); wc.reload();
  }).catch(() => {});
}
function hotkeys(wc) {
  wc.on("before-input-event", (e, i) => {
    if (i.type !== "keyDown" || !(i.control || i.meta)) return;
    if (i.key.toLowerCase() === "k") { e.preventDefault(); send("shell:palette"); }
    else if (i.key === "=" || i.key === "+") { e.preventDefault(); setZoom("in"); }
    else if (i.key === "-" || i.key === "_") { e.preventDefault(); setZoom("out"); }
    else if (i.key === "0") { e.preventDefault(); setZoom("reset"); }
    else if (i.shiftKey && i.key.toLowerCase() === "d") { e.preventDefault(); setDensity("toggle"); }
    /* الشكل 1 (v2.6.1): اختصارات التنقل Ctrl+1..5 — 1 اتصال، 2 سجل، 3 واتساب، 4 تارجت، 5 لوحة تحكم.
       مفيش تعارض: Ctrl+رقم مش حرف كتابة، وويندوز بيحجز Win+رقم (شريط المهام) مش Ctrl+رقم،
       وElectron نفسه معندوش تبديل تبويبات بـ Ctrl+رقم زي المتصفح. */
    else if (["1", "2", "3", "4", "5"].includes(i.key)) { e.preventDefault(); navShortcut(i.key); }
  });
}
/* التنقل من الاختصارات ومن القايمة الجانبية — نفس الدالة عشان السلوك واحد */
const NAVKEYS = { "1": ["phone", "scrDial"], "2": ["phone", "scrLog"], "3": ["phone", "scrChats"], "4": ["phone", "scrTargets"], "5": ["dash", "dash"] };
function navTo(view, id) {
  setSection(view); const v = view === "dash" ? dashV : phoneV;
  if (v && id) v.webContents.send("nq:nav", id);
}
function navShortcut(k) { const t = NAVKEYS[k]; if (t) navTo(t[0], t[1]); }
function setSection(s) {
  section = s === "dash" ? "dash" : "phone"; writeCfg({ section });
  if (phoneV) phoneV.setVisible(section === "phone"); if (dashV) dashV.setVisible(section === "dash");
  const v = section === "phone" ? phoneV : dashV; try { v && v.webContents.focus(); } catch (e) {}
  send("shell:section", section);
}
function send(ch, ...a) { try { win && !win.isDestroyed() && win.webContents.send(ch, ...a); } catch (e) {} }

function applyThemeTo(v) {
  if (!v || v.webContents.isDestroyed()) return;
  v.webContents.executeJavaScript(`(function(){try{localStorage.setItem('nq_theme','${theme}')}catch(e){}document.documentElement.dataset.theme='${theme}';document.documentElement.dataset.themePref='${theme}';})()`).catch(() => {});
}
function setTheme(t) {
  theme = t === "dark" ? "dark" : "light"; writeCfg({ theme });
  [phoneV, dashV].forEach(applyThemeTo);
  applyOverlay();
  send("shell:theme", theme);
  try { dashV && dashV.webContents.executeJavaScript("try{window.refresh&&refresh()}catch(e){}").catch(() => {}); } catch (e) {}
}

/* الشكل 1: كثافة العرض — مريح / مدمج. نفس الشكل، مسافات وخط أقل درجة في المدمج.
   بتتطبق على التليفون واللوحة والقايمة مع بعض، وبتتحفظ زي الثيم والزوم. */
let density = "comfortable";
function applyDensityTo(v) {
  if (!v || v.webContents.isDestroyed()) return;
  v.webContents.executeJavaScript(`(function(){try{document.documentElement.dataset.density='${density}'}catch(e){}})()`).catch(() => {});
}
/* 2.8.0: الخط — Readex Pro (الجديد) أو IBM Plex (القديم)، من قايمة «عرض» */
let font = "readex";
function applyFontTo(v) {
  if (!v || v.webContents.isDestroyed()) return;
  v.webContents.executeJavaScript(`(function(){try{document.documentElement.classList.toggle('nq-plex',${font === "plex"})}catch(e){}})()`).catch(() => {});
}
function setFont(f, save = true) {
  if (f === "toggle") f = font === "plex" ? "readex" : "plex";
  if (f !== "plex" && f !== "readex") return;
  font = f; if (save) writeCfg({ font });
  [phoneV, dashV].forEach(applyFontTo);
  send("shell:font", font);
}
function setDensity(d, save = true) {
  if (d === "toggle") d = density === "compact" ? "comfortable" : "compact";
  if (d !== "compact" && d !== "comfortable") return;
  density = d; if (save) writeCfg({ density });
  [phoneV, dashV].forEach(applyDensityTo);
  send("shell:density", density);
}

/* مقاسات جاهزة (مدمج / صغير / كبير) — والشباك نفسه حر: بيتصغّر ويتكبّر بالماوس وبيتكبّر للآخر.
   الحد الأدنى 1024×640 عشان التليفون واللوحة مايتكسرش شكلهم، ومفيش حد أقصى. */
const SIZES = { compact: { w: 1024, h: 640 }, small: { w: 1180, h: 720 }, large: { w: 1440, h: 880 } };
const SIZE_ORDER = ["compact", "small", "large"];
const MIN_W = 1024, MIN_H = 640;
let winSize = "small";
/* الزوم: 80% / 90% / 100% / 110% — بيتطبق على التليفون واللوحة والقايمة، وبيتحفظ */
const ZOOMS = [0.8, 0.9, 1, 1.1];
let zoom = 1;
function applyZoom() {
  try { win && win.webContents.setZoomFactor(zoom); } catch (e) {}
  [phoneV, dashV].forEach(v => { try { v && v.webContents.setZoomFactor(zoom); } catch (e) {} });
  send("shell:zoom", zoom);
}
function setZoom(z, save = true) {
  let i = ZOOMS.indexOf(zoom); if (i < 0) i = 2;
  if (z === "in") i = Math.min(i + 1, ZOOMS.length - 1);
  else if (z === "out") i = Math.max(i - 1, 0);
  else if (z === "reset") i = 2;
  else if (typeof z === "number" && ZOOMS.includes(z)) i = ZOOMS.indexOf(z);
  else return;
  zoom = ZOOMS[i]; if (save) writeCfg({ zoom });
  applyZoom();
}
function fitSize(k) {
  const { screen } = require("electron");
  const wa = (win ? screen.getDisplayMatching(win.getBounds()) : screen.getPrimaryDisplay()).workArea;
  const z = SIZES[k] || SIZES.small;
  return { width: Math.min(z.w, wa.width), height: Math.min(z.h, wa.height), wa };
}
function setWinSize(k, save = true) {
  if (k === "toggle") k = SIZE_ORDER[(SIZE_ORDER.indexOf(winSize) + 1) % SIZE_ORDER.length];
  if (!SIZES[k]) return;
  winSize = k; if (save) writeCfg({ size: winSize });
  if (!win) return;
  const { width, height, wa } = fitSize(winSize), b = win.getBounds();
  let x = Math.round(b.x + (b.width - width) / 2), y = Math.round(b.y + (b.height - height) / 2);
  x = Math.max(wa.x, Math.min(x, wa.x + wa.width - width)); y = Math.max(wa.y, Math.min(y, wa.y + wa.height - height));
  try { if (win.isMaximized()) win.unmaximize(); } catch (e) {}
  win.setResizable(true); win.setMinimumSize(MIN_W, MIN_H); win.setMaximumSize(10000, 10000);
  win.setBounds({ x, y, width, height });
  layout(); send("shell:size", winSize);
}

/* الشكل 1 (v2.6.1): وضع التركيز — شباك 420px فيه التليفون بس، والقايمة واللوحة مخفيين.
   مابيقطعش مكالمة شغالة: مفيش reload ولا لمس لصفحة التليفون، والخروج بيرجّع المقاس القديم زي ما كان.
   الهندسة هنا مباشرة في main (sideW=0 وtopH=44) عشان التليفون يملا الشباك من أول لحظة،
   من غير ما يستنى رسالة الشيل — والـ 44px اللي فوق شريط أزرار الويندوز بس، مش الهيدر. */
let focusMode = false, prevBounds = null;
function setFocusMode(on) {
  if (!win || on === focusMode) return;
  focusMode = on;
  if (on) {
    prevBounds = win.getBounds();
    try { if (win.isMaximized()) win.unmaximize(); } catch (e) {}
    setSection("phone"); showWin();
    if (dashV) dashV.setVisible(false);
    // 2.8.8: شكل موبايل (زي الآيفون) — 360×740 بدل 420 بعرض الشاشة، والشريط اللي فوق بيتسحب منه الشباك
    // 2.8.9: الشباك بيكبر ويصغر بالسحب من أطرافه (أصغر حاجة 260×440)، والأرقام بتكبر وتصغر معاه، والمقاس بيتحفظ للمرة الجاية
    win.setResizable(true); win.setMinimumSize(260, 440); win.setMaximumSize(10000, 10000);
    sideW = 0; topH = 44;
    const b = win.getBounds();
    let wa = null; try { wa = screen.getDisplayMatching(b).workArea; } catch (e) {}
    const fs0 = readCfg().focusSize || {};
    const fw = Math.max(260, Math.min(fs0.w || 320, wa ? wa.width : 2000)), fh = Math.max(440, Math.min(fs0.h || 600, wa ? wa.height - 16 : 2000));
    const fx = wa ? Math.min(Math.max(b.x, wa.x), wa.x + wa.width - fw) : b.x, fy = wa ? Math.min(Math.max(b.y, wa.y), wa.y + wa.height - fh) : b.y;
    win.setBounds({ x: fx, y: fy, width: fw, height: fh });
    send("shell:focus", true);
    try { phoneV && phoneV.webContents.send("nq:focus", true); } catch (e) {}
    layout();
  } else {
    try { const fb = win.getBounds(); writeCfg({ focusSize: { w: fb.width, h: fb.height } }); } catch (e) {}
    win.setMinimumSize(MIN_W, MIN_H);
    sideW = 256; topH = 64;
    if (prevBounds) win.setBounds(prevBounds);
    if (dashV) dashV.setVisible(section === "dash");
    send("shell:focus", false);
    try { phoneV && phoneV.webContents.send("nq:focus", false); } catch (e) {}
    layout();
  }
}

function createWin() {
  const cfg = readCfg(); theme = cfg.theme === "dark" ? "dark" : "light"; section = cfg.section === "dash" ? "dash" : "phone";
  if (typeof cfg.zoom === "number" && ZOOMS.includes(cfg.zoom)) zoom = cfg.zoom;
  if (cfg.density === "compact") density = "compact";
  if (cfg.font === "plex") font = "plex";
  if (SIZES[cfg.size]) winSize = cfg.size;
  win = new BrowserWindow({
    width: 1180, height: 720, minWidth: MIN_W, minHeight: MIN_H, resizable: true, maximizable: true, fullscreenable: true, title: "NQ Phone",
    icon: path.join(__dirname, "assets", "icon.png"), autoHideMenuBar: true, backgroundColor: theme === "dark" ? "#0B1522" : "#F4F6F8",
    titleBarStyle: "hidden", titleBarOverlay: ovlOpts(),
    webPreferences: { preload: path.join(__dirname, "preload-shell.js"), contextIsolation: true, backgroundThrottling: false },
  });
  win.loadFile(path.join(__dirname, "shell", "index.html")); hotkeys(win.webContents);
  // القائمة الجانبية علقت: نرجّعها بعد 15 ثانية (التليفون شغال في view لوحده فالمكالمة مابتتأثرش)
  win.webContents.on("unresponsive", () => { diag("unresponsive", "shell"); clearTimeout(win._nqHangT);
    win._nqHangT = setTimeout(() => { try { diag("reload", "shell after hang"); win.webContents.reload(); } catch (z) {} }, 15000); });
  win.webContents.on("responsive", () => clearTimeout(win._nqHangT));
  win.webContents.on("render-process-gone", (e, d) => { diag("render_gone", "shell " + (d && d.reason)); setTimeout(() => { try { win.webContents.reload(); } catch (z) {} }, 800); });
  phoneV = mkView(PHONE_URL, "phone"); dashV = mkView(DASH_URL, "dash");
  win.on("resize", layout); win.on("maximize", layout); win.on("unmaximize", layout);
  // 2.8.4: بعد الرجوع من الأيقونة / التصغير / الرجوع للشباك — رسم من جديد عشان الصفحة ماتفضلش بيضا
  ["show", "restore", "focus"].forEach(ev => win.on(ev, () => setTimeout(repaint, 150)));
  setWinSize(winSize, false); applyZoom(); setDensity(density, false);
  win.webContents.on("did-finish-load", () => { setSection(section); setTheme(theme); applyZoom(); setDensity(density, false); layout(); send("shell:cfg", { phone: PHONE_URL, dash: DASH_URL, version: app.getVersion() }); send("shell:size", winSize); send("shell:zoom", zoom); send("shell:density", density); send("shell:font", font); });
  win.on("close", (e) => {
    if (!quitting) {
      e.preventDefault(); win.hide();
      if (!app._hintShown && Notification.isSupported()) { app._hintShown = true;
        new Notification({ title: "NQ Phone لسه شغّال", body: "البرنامج في الأيقونة جنب الساعة وهيرن لما تيجي مكالمة. للخروج: كليك يمين على الأيقونة ← خروج." }).show(); }
    }
  });
}

function createTray() {
  tray = new Tray(nativeImage.createFromPath(path.join(__dirname, "assets", "tray.png")));
  tray.setToolTip("NQ Phone — متصل بالسنترال");
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "افتح NQ Phone", click: () => { setSection("phone"); showWin(); } },
    { label: "افتح لوحة التحكم", click: () => { setSection("dash"); showWin(); } },
    { label: "إعادة تحميل", click: () => { overlay(false); showWin(); repaintAt = 0; repaint();
      if (callActive) { try { new Notification({ title: "NQ Phone", body: "فيه مكالمة شغالة — رجّعت الشاشة من غير إعادة تحميل عشان المكالمة ماتتقطعش." }).show(); } catch (e) {} return; }
      diag("reload", "tray reload"); phoneV && phoneV.webContents.reload(); dashV && dashV.webContents.reload(); } },
    { type: "separator" },
    { label: "📣 بلّغ عن مشكلة", click: () => { setSection("phone"); showWin(); try { phoneV.webContents.executeJavaScript("try{NQDiag.openReport()}catch(e){}"); } catch (e) {} } },
    { label: "⬇️ دوّر على تحديث", click: () => { showWin(); checkUpdate(true); } },
    { label: "🔄 إعادة تشغيل البرنامج", click: () => restartApp() },
    { label: "📂 فتح فولدر السجلات", click: () => { try { fs.mkdirSync(LOG_DIR(), { recursive: true }); } catch (e) {} shell.openPath(LOG_DIR()); } },
    { type: "separator" },
    { label: "وضع التوافق (لو البرنامج بيهنّج)", type: "checkbox", checked: NO_GPU, click: (m) => { writeCfg({ noGpu: m.checked }); diag("main_err", "compat mode " + (m.checked ? "on" : "off") + " (manual)"); restartApp(); } },
    { label: "يشتغل مع تشغيل الويندوز", type: "checkbox", checked: app.getLoginItemSettings().openAtLogin, click: (m) => app.setLoginItemSettings({ openAtLogin: m.checked, args: ["--hidden"] }) },
    { type: "separator" },
    { label: "خروج", click: () => { quitting = true; app.quit(); } },
  ]));
  tray.on("click", showWin);
}

// إعادة تشغيل نضيفة من قايمة الأيقونة — بدل ما الموظف يقفله من Task Manager. مابتقطعش مكالمة شغالة.
function restartApp() {
  if (callActive) { try { new Notification({ title: "NQ Phone", body: "فيه مكالمة شغالة — اقفلها الأول وبعدين أعد التشغيل." }).show(); } catch (e) {} return; }
  diag("reload", "restart from tray"); quitting = true; app.relaunch(); app.exit(0);
}

// ---------- دخول واحد: نفس بيانات التليفون تفتح لوحة التحكم ----------
async function dashLogin(user, pass) {
  if (noAuto || !user || !pass) return;
  try {
    const r = await session.defaultSession.fetch(DASH_URL + "api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: user, password: pass, remember: true }), credentials: "include" });
    if (r.ok && dashV) dashV.webContents.reload();
  } catch (e) {}
}

app.whenReady().then(() => {
  const ok = (wc, perm) => { try { return new URL(wc.getURL()).host === HOST && ["media", "notifications", "clipboard-read", "clipboard-sanitized-write", "fullscreen", "hid"].includes(perm); } catch (e) { return false; } };
  session.defaultSession.setPermissionRequestHandler((wc, perm, cb) => cb(ok(wc, perm)));
  session.defaultSession.setPermissionCheckHandler((wc, perm) => ok(wc, perm));
  /* 4.52: أزرار سماعات الكول سنتر (Jabra / Poly / EPOS / Yealink / Logitech / Microsoft): زرار الرد والقفل والكتم
     بتوصل للتليفون من غير ما الموظف يدوس على الشاشة. بنسمح بأجهزة HID بتاعة الشركات دي بس (مش أي جهاز). */
  const HID_VENDORS = new Set([0x0B0E, 0x047F, 0x1395, 0x6993, 0x046D, 0x045E, 0x1FB1]);
  try { session.defaultSession.setDevicePermissionHandler((d) => d.deviceType === "hid" && d.device && HID_VENDORS.has(d.device.vendorId)); } catch (e) {}
  session.defaultSession.on("select-hid-device", (ev, details, cb) => { ev.preventDefault(); const d = (details.deviceList || []).find((x) => HID_VENDORS.has(x.vendorId)); cb(d ? d.deviceId : ""); });
  bundledPhone();
  if (!app.getLoginItemSettings().wasOpenedAtLogin && process.argv.indexOf("--hidden") < 0 && !fs.existsSync(path.join(app.getPath("userData"), ".nq-login"))) {
    app.setLoginItemSettings({ openAtLogin: true, args: ["--hidden"] });
    try { fs.writeFileSync(path.join(app.getPath("userData"), ".nq-login"), "1"); } catch (e) {}
  }
  createWin(); createTray();
  if (process.argv.includes("--hidden")) win.once("ready-to-show", () => win.hide());
});

// ---------- IPC ----------
/* 2.8.7: في وضع التركيز (شباك 420) القايمة مخفية — أي رسالة من القايمة بمقاس 256/76 كانت بتسيب للتليفون ~160px بس
   (الأرقام مقصوصة وفيه شريط تمرير بالعرض). وقت وضع التركيز المقاس ثابت: التليفون واخد الشباك كله. */
ipcMain.on("shell:layout", (e, o) => { if (focusMode) { sideW = 0; topH = 44; layout(); return; } if (typeof o.side === "number") sideW = o.side; if (typeof o.top === "number") topH = o.top; layout(); });
ipcMain.on("shell:section", (e, s) => setSection(s));
ipcMain.on("shell:overlay", (e, on) => overlay(!!on));
ipcMain.on("shell:dial", (e, n) => {
  const num = String(n || "").replace(/[^\d+*#]/g, ""); if (!num || !phoneV) return;
  setSection("phone"); overlay(false);
  phoneV.webContents.executeJavaScript(`try{show('scrDial');document.getElementById('dialNum').textContent=${JSON.stringify(num)};NQPhone.call(${JSON.stringify(num)})}catch(e){}`).catch(() => {});
});
ipcMain.on("shell:theme", (e, t) => setTheme(t));
ipcMain.on("shell:size", (e, k) => setWinSize(k));
ipcMain.on("shell:zoom", (e, z) => setZoom(z === "toggle" ? "in" : z));
ipcMain.on("shell:density", (e, d) => setDensity(d));
ipcMain.on("shell:font", (e, f) => setFont(f));
/* 2.8.0: شريط المكالمة في التاسك بار — رد / رفض / كتم / إنهاء من أي شاشة */
ipcMain.on("shell:call", (e, a) => {
  if (a === "answer") { setSection("phone"); phoneJs("NQPhone.session&&NQPhone.answer()"); }
  else if (a === "decline" || a === "hangup") phoneJs("NQPhone.session&&NQPhone.hangup()");
  else if (a === "mute") phoneJs("NQPhone.session&&NQPhone.toggleMute()");
  else if (a === "back") { setSection("phone"); showWin(); }
});
ipcMain.on("shell:nav", (e, o) => navTo(o.view, o.id));
ipcMain.on("shell:focus", (e, on) => setFocusMode(!!on));
/* تصغير القايمة أثناء المكالمة (من شريط المكالمة العائم جوه التليفون) — الشيل هو اللي بينفذ */
ipcMain.on("view:miniside", (e, on) => send("shell:miniside", !!on));
ipcMain.on("shell:click", (e, o) => { const v = o.view === "dash" ? dashV : phoneV; v && v.webContents.send("nq:click", o.selector); });
ipcMain.on("shell:dashLogout", async () => {
  noAuto = true;
  try { await session.defaultSession.fetch(DASH_URL + "api/auth/logout", { method: "POST", credentials: "include" }); } catch (e) {}
  dashV && dashV.webContents.reload();
});
/* 4.52: زرار السماعة البلوتوث/الميديا (Play/Pause) بيرد على المكالمة أو يقفلها — بنمسكه بس وقت الرنة أو المكالمة،
   وبنسيبه للبرامج التانية (Spotify/YouTube) باقي الوقت */
let mediaKeyOn = false;
function mediaKeys(on) {
  if (on === mediaKeyOn) return; mediaKeyOn = on;
  try {
    if (on) {
      globalShortcut.register("MediaPlayPause", () => phoneJs("window.NQHeadset&&NQHeadset('key')"));
      globalShortcut.register("MediaStop", () => phoneJs("NQPhone.session&&NQPhone.hangup()"));
    } else { globalShortcut.unregister("MediaPlayPause"); globalShortcut.unregister("MediaStop"); }
  } catch (e) {}
}
app.on("will-quit", () => { try { globalShortcut.unregisterAll(); } catch (e) {} });
ipcMain.on("view:state", (e, st) => {
  if (st.kind === "phone") {
    callActive = !!st.inCall;
    mediaKeys(!!(st.inCall || st.ringing));
    if (st.ringing) ringSeenOn = Date.now();
    // الرنة خلصت (اترد عليها / اترفضت / المتصل قفل): النافذة الصغيرة تختفي
    else if (ringNum && Date.now() - ringSince > 2500 && Date.now() - ringSeenOn > 1500) ringPopHide();
  }
  send("shell:state", st);
});
// حماية: النافذة الصغيرة متفضلش أكتر من دقيقتين لو أي حاجة فاتت
setInterval(() => { if (ringNum && Date.now() - ringSeenOn > 120000) ringPopHide(); }, 5000);
ipcMain.on("view:creds", (e, c) => { noAuto = false; setTimeout(() => dashLogin(c.user, c.pass), 1500); });
/* ---------- 2.6.8: نافذة المكالمة الواردة (زي Teams) ----------
   المشكلة (موظفة 2026-12-13): الرنة كانت شغالة في السماعة لكن شاشة الرد/الرفض ماظهرتش قدامها،
   وبعدين جالها «مكالمة فائتة». شاشة الرد نفسها شغالة (اتجربت في Chrome حقيقي من كل الشاشات وكل المقاسات)
   — المشكلة إن الشباك نفسه مابيطلعش قدّام: ويندوز بيمنع أي برنامج في الخلفية ياخد الـ focus
   (Focus stealing prevention)، والشباك كان بيبقى always-on-top 3 ثواني بس.
   الحل: نافذة صغيرة مستقلة فوق كل حاجة في ركن الشاشة (من غير ما تسرق الـ focus — فويندوز مايمنعهاش)
   فيها الرقم والاسم وزرارين «رد» و«رفض»، بتفضل لحد ما المكالمة يترد عليها أو تخلص.
   + الشباك الرئيسي بيفضل فوق طول ما بيرن (مش 3 ثواني)، + حدث تشخيص ring_ui بحالة الشباك وقت الرنة. */
let ringPop = null, ringNum = "", ringSince = 0, ringSeenOn = 0, ringTop = false;
function ringPopHtml(num, name) {
  const e = (x) => String(x || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  return `<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>
  html,body{margin:0;height:100%;font-family:"Segoe UI",Tahoma,sans-serif;background:#0F2A44;color:#fff;overflow:hidden;user-select:none}
  .w{display:flex;align-items:center;gap:12px;height:100%;padding:0 16px;box-sizing:border-box;border:2px solid #3FC1C4;border-radius:10px;-webkit-app-region:drag}
  .i{width:46px;height:46px;border-radius:50%;background:#3FC1C4;display:grid;place-items:center;font-size:22px;animation:p 1s infinite}
  @keyframes p{50%{transform:scale(1.12)}}
  .t{flex:1;min-width:0}.t small{opacity:.75;font-size:12px}.t b{display:block;font-size:17px;direction:ltr;text-align:right;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .t span{display:block;font-size:13px;opacity:.9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  button{-webkit-app-region:no-drag;border:0;border-radius:22px;height:40px;padding:0 14px;font:600 14px inherit;font-family:inherit;color:#fff;cursor:pointer}
  .a{background:#1FA463}.r{background:#D93A3A}</style></head><body><div class="w"><div class="i">📞</div>
  <div class="t"><small>مكالمة واردة — NQ Phone</small><b>${e(num)}</b><span>${e(name)}</span></div>
  <button class="r" onclick="document.title='nq:decline'">رفض</button><button class="a" onclick="document.title='nq:answer'">رد</button></div></body></html>`;
}
function phoneJs(code) { const wc = phoneV && phoneV.webContents; if (wc && !wc.isDestroyed()) wc.executeJavaScript(`try{${code}}catch(e){}`).catch(() => {}); }
function ringPopShow(num, name) {
  ringNum = String(num || ""); ringSince = Date.now(); ringSeenOn = Date.now();
  const html = "data:text/html;charset=utf-8," + encodeURIComponent(ringPopHtml(ringNum, name));
  try {
    if (!ringPop || ringPop.isDestroyed()) {
      const wa = screen.getPrimaryDisplay().workArea, W = 380, H = 96;
      ringPop = new BrowserWindow({ width: W, height: H, x: wa.x + wa.width - W - 16, y: wa.y + wa.height - H - 16, frame: false, resizable: false,
        minimizable: false, maximizable: false, skipTaskbar: true, alwaysOnTop: true, show: false, focusable: true, backgroundColor: "#0F2A44",
        webPreferences: { contextIsolation: true, sandbox: true, javascript: true } });
      ringPop.setAlwaysOnTop(true, "screen-saver");
      ringPop.webContents.on("page-title-updated", (ev, t) => {
        ev.preventDefault();
        if (t === "nq:answer") { setSection("phone"); showWin(); phoneJs("NQPhone.answer()"); ringPopHide(); }
        else if (t === "nq:decline") { phoneJs("NQPhone.hangup()"); ringPopHide(); }
      });
      ringPop.webContents.on("will-navigate", (ev) => ev.preventDefault());
      ringPop.on("closed", () => { ringPop = null; });
    }
    ringPop.loadURL(html).then(() => { try { ringPop && !ringPop.isDestroyed() && ringPop.showInactive(); } catch (e) {} }).catch(() => {});
  } catch (e) { diag("main_err", "ring popup: " + (e && e.message)); }
}
function ringPopHide() {
  ringNum = ""; ringSince = 0;
  try { if (ringPop && !ringPop.isDestroyed()) ringPop.hide(); } catch (e) {}
  if (ringTop && win && !win.isDestroyed()) { ringTop = false; try { win.setAlwaysOnTop(false); } catch (e) {} }
}
function winState() {
  try { return { vis: win.isVisible() ? 1 : 0, min: win.isMinimized() ? 1 : 0, foc: win.isFocused() ? 1 : 0, sec: section, focus: focusMode ? 1 : 0 }; } catch (e) { return {}; }
}
ipcMain.on("nq:ring", (e, num) => {
  const before = winState();
  setSection("phone"); showWin();
  if (win) { ringTop = true; win.setAlwaysOnTop(true, "floating"); try { win.moveTop(); } catch (x) {} win.flashFrame(true); }
  ringPopShow(num, "");
  // بعد ثانية: الشاشة ظهرت فعلاً جوه الصفحة؟ (عشان لو حصلت تاني نعرف السبب من السجل)
  setTimeout(() => {
    const wc = phoneV && phoneV.webContents; if (!wc || wc.isDestroyed()) return;
    wc.executeJavaScript(`(function(){try{var i=document.getElementById('scrIncoming');var r=i.getBoundingClientRect();
      return {on:i.classList.contains('on')?1:0,w:Math.round(r.width),h:Math.round(r.height),scr:(document.querySelector('.screen.on')||{}).id||'',
      sess:(window.NQPhone&&NQPhone.session&&!NQPhone.session.isEnded())?1:0,hid:document.hidden?1:0}}catch(e){return {err:String(e).slice(0,80)}}})()`)
      .then((d) => diag("ring_ui", String(num || ""), Object.assign({}, before, { after: winState() }, d || {}))).catch(() => {});
  }, 1000);
});
// اسم العميل يوصل بعد البحث — بنحدّثه في النافذة الصغيرة
ipcMain.on("nq:ringName", (e, name) => { if (ringPop && !ringPop.isDestroyed() && ringNum) ringPop.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(ringPopHtml(ringNum, String(name || "").slice(0, 60)))).catch(() => {}); });
ipcMain.on("nq:call", (e, on) => { if (on) ringPopHide(); if (win) { win.flashFrame(false); tray && tray.setToolTip(on ? "NQ Phone — في مكالمة" : "NQ Phone — متصل بالسنترال"); } });
ipcMain.on("nq:version", (e) => { e.returnValue = app.getVersion(); });
ipcMain.on("nq:diag", (e, ev) => { if (ev && typeof ev === "object" && typeof ev.k === "string") writeLog({ t: String(ev.t || new Date().toISOString()).slice(0, 30), k: ev.k.slice(0, 20), m: String(ev.m || "").slice(0, 300), d: ev.d, from: "page" }); });

// ---------- التحديث من جوه البرنامج ----------
// بترفع على GitHub Release ملفين بس: latest.json + ملف الـ Setup. كل موظف بيظهرله زرار "تحديث" وبيدوس عليه وخلاص.
const UPDATE_BASE = process.env.NQ_UPDATE || (readCfg().updateUrl || "https://github.com/ittestnq-spec/NQ-Phone-v2026/releases/latest/download/");
let updInfo = null, updBusy = false;
const vnum = (v) => String(v || "0").split(".").map((x) => parseInt(x, 10) || 0);
const newer = (a, b) => { const x = vnum(a), y = vnum(b); for (let i = 0; i < 3; i++) { if ((x[i] || 0) > (y[i] || 0)) return true; if ((x[i] || 0) < (y[i] || 0)) return false; } return false; };
const sendUpd = (o) => { try { win.webContents.send("shell:updprog", o); } catch (e) {} };
async function checkUpdate(manual) {
  if (updBusy) return;
  if (manual) sendUpd({ state: "checking" });
  try {
    const r = await session.defaultSession.fetch(UPDATE_BASE + "latest.json?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const j = await r.json();
    if (j && j.version && j.file && /^[\w.\- ]+\.exe$/i.test(j.file) && j.sha256 && newer(j.version, app.getVersion())) {
      updInfo = j; win && win.webContents.send("shell:update", { version: j.version, notes: j.notes || "" });
      if (manual) installUpdate();
    } else if (manual) sendUpd({ state: "uptodate" });
  } catch (e) { if (manual) sendUpd({ error: "مقدرش أوصل لسيرفر التحديثات — اتأكد من النت وجرّب تاني" }); }
}
ipcMain.on("shell:update-check", (e, manual) => checkUpdate(!!manual));
ipcMain.on("shell:update-install", () => installUpdate());
async function installUpdate() {
  if (!updInfo || updBusy) return; updBusy = true;
  const send = sendUpd;
  try {
    const r = await session.defaultSession.fetch(UPDATE_BASE + encodeURIComponent(updInfo.file), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const total = +r.headers.get("content-length") || 0, hash = crypto.createHash("sha256"), chunks = []; let got = 0;
    const rd = r.body.getReader();
    for (;;) { const { done, value } = await rd.read(); if (done) break; chunks.push(Buffer.from(value)); hash.update(value); got += value.length; send({ pct: total ? Math.round(got * 100 / total) : 0 }); }
    if (hash.digest("hex").toLowerCase() !== String(updInfo.sha256).toLowerCase()) throw new Error("الملف مش سليم (sha256)");
    const f = path.join(os.tmpdir(), "NQ-Phone-Update-" + updInfo.version + ".exe");
    fs.writeFileSync(f, Buffer.concat(chunks), { mode: 0o755 });
    send({ done: true });
    const ch = spawn(f, ["/S", "/R"], { detached: true, stdio: "ignore" });
    ch.on("error", (e) => { updBusy = false; send({ error: "مقدرش يشغّل المثبّت: " + e.message }); });
    ch.on("spawn", () => { ch.unref(); setTimeout(() => { quitting = true; app.quit(); }, 600); });
  } catch (e) { updBusy = false; send({ error: String(e.message || e) }); }
}
app.whenReady().then(() => { setTimeout(checkUpdate, 15000); setInterval(checkUpdate, 30 * 60 * 1000); });


app.on("before-quit", () => {
  quitting = true;
  // 2.8.6: لو حاجة علّقت الخروج (صفحة معلقة / خدمة مابتردش) — نخرج بالقوة بعد 4 ثواني بدل Task Manager
  if (!app._nqExitT) app._nqExitT = setTimeout(() => { diag("main_err", "quit stuck → force exit"); app.exit(0); }, 4000);
});
app.on("window-all-closed", () => { /* بيفضل شغّال في الأيقونة */ });
