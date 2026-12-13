# NQ Phone — مراجعة شاملة للمشروع على جهازك (Windows PowerShell 5.1 أو 7)
# التشغيل من فولدر المشروع:
#   powershell -ExecutionPolicy Bypass -File tools\nq-check.ps1
# مابيعدّلش ولا بيرفع أي حاجة — بيقرا ويقول بس.
$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$script:bad = 0; $script:warn = 0
function OK($m)   { Write-Host "  [OK]   $m" -ForegroundColor Green }
function BAD($m)  { Write-Host "  [X]    $m" -ForegroundColor Red; $script:bad++ }
function WARN($m) { Write-Host "  [!]    $m" -ForegroundColor Yellow; $script:warn++ }
function SEC($m)  { Write-Host ""; Write-Host "== $m" -ForegroundColor Cyan }
$repo = "ittestnq-spec/NQ-Phone-v2026"

Write-Host "NQ Phone — مراجعة المشروع  $(Get-Date -Format 'yyyy-MM-dd HH:mm')  ($root)"

SEC "1) Git: الفرع والمزامنة مع GitHub"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { BAD "git مش متثبّت"; exit 1 }
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -eq "main") { OK "الفرع: main" } else { WARN "انت على فرع $branch مش main" }
git fetch -q origin 2>$null
if ($LASTEXITCODE -ne 0) { BAD "مقدرش يعمل fetch من GitHub (النت أو الصلاحيات)" }
$ab = (git rev-list --left-right --count "HEAD...origin/main").Trim() -split "\s+"
if ($ab[0] -eq "0" -and $ab[1] -eq "0") { OK "جهازك مطابق لـ GitHub ($(git log -1 --format='%h %s' | Select-Object -First 1))" }
else {
  if ([int]$ab[1] -gt 0) { WARN "GitHub فيه $($ab[1]) تعديل مش عندك — اعمل: git pull" ; git log --oneline "HEAD..origin/main" | Select-Object -First 10 | ForEach-Object { Write-Host "         $_" } }
  if ([int]$ab[0] -gt 0) { WARN "عندك $($ab[0]) تعديل مش مرفوع — اعمل: git push" ; git log --oneline "origin/main..HEAD" | Select-Object -First 10 | ForEach-Object { Write-Host "         $_" } }
}
$dirty = git status --porcelain
if (-not $dirty) { OK "مفيش ملفات متعدّلة ومش متسجّلة" } else { WARN "ملفات متعدّلة/جديدة مش متسجّلة:"; $dirty | Select-Object -First 15 | ForEach-Object { Write-Host "         $_" } }
if (Test-Path ".git\rebase-apply") { BAD "فيه git am واقف في النص — كمّل بـ git am --continue أو الغيه بـ git am --abort" }
$patches = Get-ChildItem -Filter *.patch -File -ErrorAction SilentlyContinue
if ($patches) { WARN "ملفات باتش لسه في الفولدر: $($patches.Name -join ', ') (لو اتطبّقت امسحها)" } else { OK "مفيش ملفات باتش متسابة" }

SEC "2) النسخ"
$ver = (Get-Content VERSION -Raw).Trim()
$pkg = Get-Content desktop\package.json -Raw -Encoding UTF8 | ConvertFrom-Json
$gr = Get-Content app\build.gradle.kts -Raw
$vc = [regex]::Match($gr, 'versionCode\s*=\s*(\d+)').Groups[1].Value
$vn = [regex]::Match($gr, 'versionName\s*=\s*"([^"]+)"').Groups[1].Value
OK "السيرفر $ver · ويندوز $($pkg.version) · أندرويد $vn ($vc)"

SEC "3) سلامة الملفات"
$h1 = (Get-FileHash app\src\main\assets\phone.html -Algorithm SHA256).Hash
$h2 = (Get-FileHash desktop\web\phone\phone.html -Algorithm SHA256).Hash
if ($h1 -eq $h2) { OK "صفحة التليفون: نسخة أندرويد = نسخة الويندوز" } else { BAD "صفحة التليفون مختلفة بين أندرويد والويندوز — شغّل: node desktop\scripts\sync-web.js" }
foreach ($f in @("desktop\package.json")) { try { Get-Content $f -Raw | ConvertFrom-Json | Out-Null; OK "$f سليم" } catch { BAD "$f فيه غلط JSON" } }
$mk = git grep -l -E "^(<<<<<<<|>>>>>>>) " -- . 2>$null
if ($mk) { BAD "فيه علامات تعارض (merge conflict) في: $($mk -join ', ')" } else { OK "مفيش علامات تعارض في الملفات" }
$fonts = Get-ChildItem desktop\assets\fonts -Filter "readex-pro-*.woff2" -ErrorAction SilentlyContinue
if ($fonts.Count -ge 8) { OK "خط Readex Pro موجود ($($fonts.Count) ملف)" } else { BAD "ملفات خط Readex Pro ناقصة ($($fonts.Count)/8)" }
if (Get-Command node -ErrorAction SilentlyContinue) {
  $js = @("desktop\main.js", "desktop\preload-view.js", "desktop\preload-shell.js", "desktop\phone-extra.js", "desktop\shell\shell.js")
  $fail = @(); foreach ($f in $js) { node -e "new (require('vm').Script)(require('fs').readFileSync(process.argv[1],'utf8'))" $f 2>$null; if ($LASTEXITCODE -ne 0) { $fail += $f } }
  if ($fail) { BAD "أخطاء JavaScript في: $($fail -join ', ')" } else { OK "ملفات الويندوز (JavaScript) من غير أخطاء ($($js.Count) ملف)" }
} else { WARN "node مش متثبّت — اتخطّى فحص JavaScript" }
$py = Get-Command python -ErrorAction SilentlyContinue
if ($py) {
  python tests\check_syntax.py 2>$null | Select-Object -Last 1 | ForEach-Object { if ($_ -match "OK") { OK "كود السيرفر (Python): $_" } else { BAD "كود السيرفر (Python): $_" } }
} else { WARN "python مش متثبّت — اتخطّى فحص كود السيرفر (الاختبارات الكاملة بتشتغل على GitHub)" }

SEC "4) أسرار مش لازم تبقى في Git"
$tracked = git ls-files
$secret = $tracked | Where-Object { $_ -match '\.(p8|p12|pem|key|keystore|jks)$|(^|/)\.env$|AuthKey_|service-account.*\.json$' }
if ($secret) { BAD "ملفات حساسة متسجّلة في Git: $($secret -join ', ')" } else { OK "مفيش مفاتيح أو كلمات سر متسجّلة في Git" }
$big = $tracked | ForEach-Object { $i = Get-Item $_ -ErrorAction SilentlyContinue; if ($i -and $i.Length -gt 5MB) { "$_ ($([math]::Round($i.Length/1MB,1))MB)" } }
if ($big) { WARN "ملفات كبيرة في Git: $($big -join ', ')" } else { OK "مفيش ملفات أكبر من 5MB" }

SEC "5) GitHub: آخر بناء ونسخة التحديث"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try {
  $runs = (Invoke-RestMethod "https://api.github.com/repos/$repo/actions/runs?per_page=20" -Headers @{ "User-Agent" = "nq-check" }).workflow_runs
  foreach ($wf in ($runs | Group-Object name)) {
    $r = $wf.Group | Sort-Object created_at -Descending | Select-Object -First 1
    $t = ([datetime]$r.created_at).ToLocalTime().ToString("MM-dd HH:mm")
    if ($r.status -ne "completed") { WARN "$($wf.Name): شغال دلوقتي ($t)" }
    elseif ($r.conclusion -eq "success") { OK "$($wf.Name): نجح ($t · $($r.head_sha.Substring(0,7)))" }
    elseif ($r.conclusion -eq "skipped") { OK "$($wf.Name): اتخطّى ($t)" }
    else { BAD "$($wf.Name): $($r.conclusion) ($t) — $($r.html_url)" }
  }
} catch { WARN "مقدرش يقرا حالة GitHub Actions: $($_.Exception.Message)" }
try {
  $raw = Invoke-WebRequest "https://github.com/$repo/releases/latest/download/latest.json" -Headers @{ "User-Agent" = "nq-check" } -UseBasicParsing
  $txt = if ($raw.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($raw.Content) } else { [string]$raw.Content }
  $lj = $txt | ConvertFrom-Json
  if ($lj.version -eq $pkg.version) { OK "نسخة التحديث المنشورة للموظفين: $($lj.version) (زي package.json)" }
  else { WARN "المنشور للموظفين $($lj.version) لكن package.json $($pkg.version) — البناء لسه ماخلصش أو فشل" }
} catch { WARN "مقدرش يقرا latest.json: $($_.Exception.Message)" }

Write-Host ""
if ($script:bad -eq 0 -and $script:warn -eq 0) { Write-Host "النتيجة: كله تمام" -ForegroundColor Green }
else { Write-Host "النتيجة: $($script:bad) مشكلة · $($script:warn) تنبيه — ابعت الشاشة دي كاملة" -ForegroundColor Yellow }
