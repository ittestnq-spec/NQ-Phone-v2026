"""4.52 — المميزات الجديدة في التليفون (ويندوز/ويب/أندرويد) في Chrome حقيقي:
Opus FEC، رجّع المكالمة بعد القطع، واتساب بضغطة، ملف العميل من NQ ERP، الاتصال المتتابع، المدرّب، الشريط اللي فوق.
محتاج playwright + Chrome — من غيرهم بيعدّي (SKIP) بعد الفحوص الثابتة."""
import re, shutil, sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
ph = (R / "app/src/main/assets/phone.html").read_text(encoding="utf-8")
main = (R / "desktop/main.js").read_text(encoding="utf-8")
bad = []


def need(c, m):
    if not c:
        bad.append(m)


need("const NQPlus = {" in ph and "try { NQPlus.start(); } catch (e) {}" in ph, "NQPlus لازم يتعرّف ويبدأ في حماية try")
need("try { NQPlus.wire(s); } catch (e) {}" in ph and "try { NQPlus.afterCall(s, info, ev); } catch (e) {}" in ph, "NQPlus متوصّل بالمكالمة ونهايتها في حماية try")
need('CONFIG.api + "/ping"' in ph and '"/turn"' in ph and '"/link"' in ph and '"/tense"' in ph, "مسارات السيرفر الجديدة")
need("NO_WA" in ph[ph.find("  tenseStart(s) {"):ph.find("  tenseStop() {")], "كشف التوتر مايشتغلش على الأجهزة اللي WebAudio بتبوّظ فيها الصوت")
need('globalShortcut.register("MediaPlayPause"' in main and "mediaKeys(!!(st.inCall || st.ringing))" in main, "زرار السماعة متسجّل بس وقت الرنة/المكالمة")
need("setDevicePermissionHandler" in main and "HID_VENDORS" in main, "سماعات USB (HID) مسموح بيها لشركات السماعات بس")
need((R / "desktop/web/phone/phone.html").read_text(encoding="utf-8") == ph, "desktop/web/phone/phone.html لازم تبقى نسخة (node desktop/scripts/sync-web.js)")

INIT = "window.NQDesk = { ring(){}, ringName(){}, callState(){}, version(){ return 't'; }, clip(){ return ''; }, diag(){}, sideMini(){}, focusExit(){} };"
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
if sync_playwright:
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        except Exception:  # noqa: BLE001
            br = None
        if br:
            pg = br.new_page(viewport={"width": 1280, "height": 800}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
            pg.add_init_script(INIT)
            pg.goto((R / "desktop/web/phone/phone.html").as_uri(), wait_until="load"); pg.wait_for_timeout(1200)
            need(not errs, f"أخطاء JS: {errs[:3]}")
            sdp = "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111 0\r\na=rtpmap:111 opus/48000/2\r\na=fmtp:111 minptime=10;useinbandfec=0\r\na=rtpmap:0 PCMU/8000\r\n"
            out = pg.evaluate("s=>NQPlus.opusFec(s)", sdp)
            need("a=fmtp:111 minptime=10;useinbandfec=1;usedtx=0;maxaveragebitrate=32000\r\n" in out and out.count("fmtp") == 1, "Opus FEC: " + repr(out))
            out = pg.evaluate("s=>NQPlus.opusFec(s)", sdp.replace("a=fmtp:111 minptime=10;useinbandfec=0\r\n", ""))
            need("a=rtpmap:111 opus/48000/2\r\na=fmtp:111 useinbandfec=1" in out, "Opus FEC من غير fmtp: " + repr(out))
            need(pg.evaluate("s=>NQPlus.opusFec(s)", "a=rtpmap:0 PCMU/8000\r\n") == "a=rtpmap:0 PCMU/8000\r\n", "من غير Opus مابيتغيّرش")
            pg.evaluate("()=>{NQWA.data={items:[{title:'كتالوج',text:'x'}]}; NQPlus.afterCall(null,{number:'0501234567',answered:true,duration:60,cause:'BYE',name:'سعد'})}")
            need("كتالوج" in pg.evaluate("document.getElementById('plusBar').innerText"), "واتساب بضغطة بعد مكالمة عادية")
            pg.evaluate("()=>NQPlus.afterCall(null,{number:'0501234567',answered:true,duration:60,cause:'Connection Error',name:'سعد'})")
            need("رجّع المكالمة" in pg.evaluate("document.getElementById('plusBar').innerText"), "رجّع المكالمة بعد قطع النت")
            h = pg.evaluate("document.getElementById('plusBar').getBoundingClientRect().height")
            need(0 < h < 200, f"الشريط اللي فوق مايغطيش الشاشة (ارتفاعه {h})")
            pg.evaluate("()=>{NQPlus._rd=null; NQPlus.hide(); NQPlus.afterCall(null,{number:'0501234567',answered:true,duration:60,cause:'BYE'}); NQPhone._userHang=true; NQPlus.afterCall(null,{number:'0501234567',answered:true,duration:60,cause:'Connection Error'})}")
            need("رجّع" not in pg.evaluate("document.getElementById('plusBar').innerText"), "الموظف هو اللي قفل → مفيش «رجّع المكالمة»")
            pg.evaluate("NQPhone._userHang=false")
            pg.evaluate("()=>{NQPhone.call=n=>{window.__c=(window.__c||[]).concat(n)}; NQDialer.startItems([{number:'0501',name:'أ'},{number:'0502'}],3)}")
            need(pg.evaluate("window.__c") == ["0501"], "الاتصال المتتابع بيبدأ بأول رقم")
            pg.evaluate("NQDialer.after()"); pg.wait_for_timeout(3800)
            need(pg.evaluate("window.__c") == ["0501", "0502"], "وبعد الثواني بيتصل باللي بعده: %s" % pg.evaluate("window.__c"))
            pg.evaluate("NQDialer.stop()")
            hx = pg.evaluate("()=>NQPlus.erpHtml({ok:true,found:true,customer:{name:'النور'},sections:{invoices:[{no:'INV1',date:'2026-12-01',amount:'100',status:'مدفوعة'}]},errors:{complaints:'x'}})")
            need("INV1" in hx and "مش متاح" in hx, "ملف العميل: الفواتير + اللي مش متاح")
            need("<script" not in pg.evaluate("()=>NQPlus.erpHtml({ok:true,found:true,customer:{name:'<script>x'},sections:{}})"), "ملف العميل بيهرّب النصوص")
            pg.evaluate("NQPlus.coachShow({title:'ركّز',text:'اسأل',say:'إيه؟'})")
            need(pg.evaluate("getComputedStyle(document.getElementById('coachSheet')).display") == "flex" and pg.evaluate("getComputedStyle(document.getElementById('coachIn')).display") == "none", "شاشة المدرّب")
            # 2.8.3: فحص النت مايلومش الموظف على بُعد السيرفر، ومايزنّش مع كل تحميل
            NET = """async ([svMs, svOk, refMs, refOk]) => {
              const real = window.fetch; CONFIG.api = CONFIG.api || 'https://x/calls-app';
              window.fetch = (u, o) => { const sv = String(u).includes('/ping'); const ok = sv ? svOk : refOk; const ms = sv ? svMs : refMs;
                return new Promise((res, rej) => setTimeout(() => ok ? res(new Response('')) : rej(new TypeError('Failed to fetch')), ms)); };
              NQPlus.hide(); store.set('nq_netcheck_at', 0); NQPlus._svDownOnce = false;
              const r = await NQPlus.netcheck(); window.fetch = real;
              return [r && r.grade, document.getElementById('plusBar').classList.contains('on') ? document.getElementById('plusBar').innerText : ''];
            }"""
            g, bar = pg.evaluate(NET, [280, True, 30, True])
            need(g == "ممتاز" and not bar, f"السيرفر بعيد (280ms) والنت سريع: مفيش رسالة للموظف — طلع {g!r} / {bar!r}")
            g, bar = pg.evaluate(NET, [30, False, 30, True])
            need(not bar, f"السيرفر مارادش مرة واحدة (ممكن restart): مايظهرش حاجة لسه — {bar!r}")
            pg.evaluate("NQPlus._svDownOnce = true")
            g, bar = pg.evaluate("""async () => { const real = window.fetch; window.fetch = (u) => String(u).includes('/ping') ? Promise.reject(new TypeError('x')) : Promise.resolve(new Response(''));
              store.set('nq_netcheck_at', 0); const r = await NQPlus.netcheck(); window.fetch = real; return [r.grade, document.getElementById('plusBar').innerText]; }""")
            need("السيرفر مش بيرد" in bar and "مش عندك" in bar, f"السيرفر مارادش مرتين: لازم يقول إن المشكلة عند السيرفر — {bar!r}")
            g, bar = pg.evaluate(NET, [600, True, 600, True])
            need("ضعيف" in bar, f"النت نفسه بطيء (حتى Google): لازم يقول للموظف — {bar!r}")
            pg.evaluate("NQPlus.hide(); store.set('nq_netcheck_at', Date.now())")
            r = pg.evaluate("async () => { let n = 0; const real = window.fetch; window.fetch = (...a) => { n++; return real(...a); }; await NQPlus.netcheck(); window.fetch = real; return n; }")
            need(r == 0, f"الفحص التلقائي مايتكررش قبل 30 دقيقة (اتعمل {r} طلب)")
            need(not errs, f"أخطاء JS: {errs[:3]}")
            br.close()
for b in bad:
    print("✖", b)
print("plus client:", "OK" if not bad else f"{len(bad)} مشكلة")
sys.exit(1 if bad else 0)
