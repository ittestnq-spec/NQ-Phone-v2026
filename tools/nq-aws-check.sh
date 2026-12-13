#!/bin/bash
# NQ Phone — مراجعة شاملة للسيرفر من AWS CloudShell (من برّه السيرفر: الشبكة والحماية والنسخ والموارد)
# التشغيل في CloudShell (منطقة us-east-1):
#   curl -sL https://raw.githubusercontent.com/ittestnq-spec/NQ-Phone-v2026/main/tools/nq-aws-check.sh | bash
# أو لو السيرفر IP تاني:  ... | NQ_IP=1.2.3.4 bash
# بيقرا بس — مابيغيّرش أي إعداد في AWS.
IP="${NQ_IP:-3.89.245.93}"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; C=$'\e[36m'; N=$'\e[0m'; BAD=0; WRN=0
ok()  { echo "  ${G}[OK]${N}  $*"; }
bad() { echo "  ${R}[X]${N}   $*"; BAD=$((BAD+1)); }
wrn() { echo "  ${Y}[!]${N}   $*"; WRN=$((WRN+1)); }
sec() { echo; echo "${C}== $*${N}"; }
aws() { command aws --region "$REGION" --output text "$@"; }
echo "NQ Phone — مراجعة السيرفر من AWS  $(date '+%F %T')  (IP $IP · $REGION)"

# اتشغّل على السيرفر نفسه (مش CloudShell)؟ السيرفر مالوش صلاحيات AWS، فبنعمل الفحص اللي ينفع من هنا ونقول نكمّل فين
if ! command aws sts get-caller-identity >/dev/null 2>&1; then
  if command -v nq-doctor >/dev/null 2>&1 || [[ -d /etc/asterisk ]]; then
    wrn "ده اتشغّل على السيرفر نفسه، والسيرفر مالوش صلاحيات على حساب AWS — فحص البورتات والـ Snapshots والـ CPU لازم يتعمل من CloudShell:"
    echo "        كونسول AWS ← الأيقونة >_ فوق (CloudShell) ← نفس الأمر"
    sec "فحص السيرفر من جوه"
    for s in nq-calls asterisk apache2 coturn fail2ban; do systemctl is-active --quiet "$s" 2>/dev/null && ok "$s شغال" || { [[ $s == coturn ]] && wrn "$s مش شغال (sudo nq-turn install)" || bad "$s واقف"; }; done
    read -r _ SZ US AV PC _ < <(df -h / | tail -1); p=${PC%\%}; (( p >= 90 )) && bad "القرص مليان $PC (فاضل $AV)" || { (( p >= 75 )) && wrn "القرص $PC (فاضل $AV)" || ok "القرص: مستخدم $PC من $SZ"; }
    read -r _ MT MU _ _ _ MA < <(free -m | sed -n 2p); (( MA < 300 )) && bad "الرام قربت تخلص: فاضل ${MA}MB من ${MT}MB" || ok "الرام: فاضل ${MA}MB من ${MT}MB"
    L=$(cut -d' ' -f1-3 /proc/loadavg); ok "الحمل (load): $L · المعالجات: $(nproc)"
    [[ -f /var/lib/nq-calls/backup.json ]] && ok "آخر نسخة احتياطية: $(grep -o '"at"[^,}]*' /var/lib/nq-calls/backup.json | head -1)" || wrn "مفيش سجل نسخ احتياطية (/var/lib/nq-calls/backup.json)"
    sec "فحص من برّه (زي ما الموظف شايف)"
  else
    bad "مفيش صلاحيات AWS هنا — شغّل الأمر من AWS CloudShell (كونسول AWS ← الأيقونة >_ فوق)"; exit 1
  fi
  ONLY_OUT=1
fi

if [[ -z "${ONLY_OUT:-}" ]]; then
sec "1) السيرفر"
ID=$(aws ec2 describe-instances --filters "Name=ip-address,Values=$IP" --query 'Reservations[0].Instances[0].InstanceId' 2>/dev/null)
if [[ -z "$ID" || "$ID" == None ]]; then
  ID=$(aws ec2 describe-addresses --public-ips "$IP" --query 'Addresses[0].InstanceId' 2>/dev/null)
fi
[[ -z "$ID" || "$ID" == None ]] && { bad "مالقيتش سيرفر بالـ IP ده في $REGION (جرّب: AWS_REGION=... أو NQ_IP=...)"; exit 1; }
read -r TYPE STATE AZ LAUNCH < <(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].[InstanceType,State.Name,Placement.AvailabilityZone,LaunchTime]')
[[ "$STATE" == running ]] && ok "$ID · $TYPE · $AZ · شغال" || bad "$ID حالته: $STATE"
read -r SYS INS < <(aws ec2 describe-instance-status --instance-ids "$ID" --query 'InstanceStatuses[0].[SystemStatus.Status,InstanceStatus.Status]')
[[ "$SYS" == ok && "$INS" == ok ]] && ok "فحوصات AWS (System + Instance): ok" || wrn "فحوصات AWS: System=$SYS Instance=$INS"
EIP=$(aws ec2 describe-addresses --public-ips "$IP" --query 'Addresses[0].AllocationId' 2>/dev/null)
[[ -n "$EIP" && "$EIP" != None ]] && ok "الـ IP ثابت (Elastic IP) — مش هيتغيّر لو السيرفر اتعمله restart" || bad "الـ IP مش Elastic — لو السيرفر وقف وقام الـ IP هيتغيّر وكل الأجهزة والبرامج هتفصل"
case "$TYPE" in t2.micro|t3.micro|t3a.micro|t2.nano|t3.nano|t4g.micro|t4g.nano) wrn "النوع $TYPE صغير على سنترال + تحليل المكالمات — t3.medium أو أكبر أحسن";; esac
[[ "$TYPE" == t* ]] && { CR=$(aws cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name CPUCreditBalance --dimensions Name=InstanceId,Value="$ID" --start-time "$(date -u -d '-3 hours' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 3600 --statistics Minimum --query 'sort_by(Datapoints,&Timestamp)[-1].Minimum' 2>/dev/null)
  [[ -n "$CR" && "$CR" != None ]] && { awk -v c="$CR" 'BEGIN{exit !(c<20)}' && bad "رصيد الـ CPU (credits) قرب يخلص: $CR — السيرفر هيبطّأ والصوت هيقطع" || ok "رصيد الـ CPU: $CR"; }; }

sec "2) الـ CPU والشبكة آخر 24 ساعة"
CPU=$(aws cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name CPUUtilization --dimensions Name=InstanceId,Value="$ID" --start-time "$(date -u -d '-24 hours' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 3600 --statistics Average Maximum --query 'Datapoints[].[Average,Maximum]' 2>/dev/null)
if [[ -n "$CPU" ]]; then
  read -r AVG MAX < <(echo "$CPU" | awk '{a+=$1; if($2>m)m=$2; n++} END{printf "%.0f %.0f", a/n, m}')
  (( MAX >= 90 )) && bad "الـ CPU وصل $MAX% (المتوسط $AVG%) — ضغط عالي وقت الشغل" || { (( MAX >= 70 )) && wrn "الـ CPU وصل $MAX% (المتوسط $AVG%)" || ok "الـ CPU: متوسط $AVG% · أقصى $MAX%"; }
else wrn "مفيش بيانات CPU"; fi
SF=$(aws cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name StatusCheckFailed --dimensions Name=InstanceId,Value="$ID" --start-time "$(date -u -d '-24 hours' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 3600 --statistics Maximum --query 'max(Datapoints[].Maximum)' 2>/dev/null)
[[ "$SF" == "1.0" ]] && bad "السيرفر فشل في فحص AWS مرة على الأقل آخر 24 ساعة" || ok "مفيش أعطال في فحوصات AWS آخر 24 ساعة"

sec "3) البورتات المفتوحة (Security Group)"
SGS=$(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].SecurityGroups[].GroupId')
RULES=$(aws ec2 describe-security-groups --group-ids $SGS --query 'SecurityGroups[].IpPermissions[].[IpProtocol,FromPort,ToPort,join(`,`,IpRanges[].CidrIp)]' 2>/dev/null)
covered() { # proto from to → مفتوح للنت كله؟
  echo "$RULES" | awk -v p="$1" -v f="$2" -v t="$3" '($1==p||$1=="-1") && ($1=="-1" || ($2<=f && $3>=t)) && $4 ~ /0\.0\.0\.0\/0/ {found=1} END{exit !found}'; }
anyrule() { echo "$RULES" | awk -v p="$1" -v f="$2" -v t="$3" '($1==p||$1=="-1") && ($1=="-1" || ($2<=t && $3>=f)) {found=1} END{exit !found}'; }
chk() { local p=$1 f=$2 t=$3 why=$4
  local r=$f; [[ "$f" != "$t" ]] && r="$f-$t"
  if covered "$p" "$f" "$t"; then ok "$why: $p $r مفتوح"
  elif anyrule "$p" "$f" "$t"; then wrn "$why: $p $r مفتوح لعناوين معيّنة بس (مش للنت كله) — الموظفين برّه الشركة ممكن مايوصلوش"
  else bad "$why: $p $r مقفول"; fi; }
chk tcp 443 443 "اللوحة والبرنامج (HTTPS)"
chk tcp 80 80 "شهادة الأمان (Let's Encrypt)"
chk udp 10000 20000 "صوت المكالمات (RTP)"
chk udp 3478 3478 "TURN"
chk tcp 3478 3478 "TURN (TCP)"
chk tcp 5349 5349 "TURN (TLS)"
chk udp 49160 49200 "صوت TURN"
if covered udp 5060 5060 || covered tcp 5060 5060; then wrn "SIP 5060 مفتوح للنت كله — هجمات تخمين كتير؛ الأحسن تقفله على IP الشركة بس (الشرايح بتسجّل من 37.217.213.132)"; fi
if covered tcp 22 22; then wrn "SSH 22 مفتوح للنت كله — الأحسن تقفله على IP مكتبك أو تستخدم Session Manager"; else ok "SSH مش مفتوح للنت كله"; fi
covered tcp 3306 3306 && bad "قاعدة البيانات 3306 مفتوحة للنت — اقفلها فورًا"

fi  # نهاية الجزء اللي محتاج صلاحيات AWS
[[ -z "${ONLY_OUT:-}" ]] && sec "4) فحص من برّه (زي ما الموظف شايف)"
code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$IP.sslip.io/calls-app/ping")
[[ "$code" == 200 ]] && ok "البرنامج بيرد من النت (ping 200)" || bad "البرنامج مابيردش من النت (ping = $code)"
code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$IP.sslip.io/calls/")
[[ "$code" =~ ^(200|302|401)$ ]] && ok "لوحة التحكم بترد ($code)" || bad "لوحة التحكم مابتردش ($code)"
v=$(curl -s -m 10 "https://$IP.sslip.io/calls-app/version" | tr -d '"{} ' | head -c 80)
[[ -n "$v" ]] && ok "نسخة السيرفر: $v" || wrn "مقدرش يقرا نسخة السيرفر"
exp=$(echo | timeout 10 openssl s_client -connect "$IP:443" -servername "$IP.sslip.io" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
if [[ -n "$exp" ]]; then d=$(( ($(date -d "$exp" +%s) - $(date +%s)) / 86400 )); (( d < 15 )) && bad "شهادة الأمان بتخلص بعد $d يوم" || ok "شهادة الأمان سليمة ($d يوم)"; else wrn "مقدرش يقرا شهادة الأمان"; fi
timeout 5 bash -c "echo > /dev/tcp/$IP/5349" 2>/dev/null && ok "TURN TLS بيرد من النت" || wrn "TURN TLS (5349) مابيردش من برّه — البورت مقفول أو coturn واقف"

if [[ -z "${ONLY_OUT:-}" ]]; then
sec "5) النسخ الاحتياطية (Snapshots) والقرص"
VOLS=$(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].BlockDeviceMappings[].Ebs.VolumeId')
for v in $VOLS; do
  read -r SZ VT < <(aws ec2 describe-volumes --volume-ids "$v" --query 'Volumes[0].[Size,VolumeType]')
  LAST=$(aws ec2 describe-snapshots --owner-ids self --filters "Name=volume-id,Values=$v" --query 'sort_by(Snapshots,&StartTime)[-1].StartTime')
  if [[ -z "$LAST" || "$LAST" == None ]]; then bad "القرص $v (${SZ}GB $VT): مفيش ولا Snapshot — لو السيرفر باظ هتخسر كل حاجة (فعّل AWS Backup أو Data Lifecycle Manager)"
  else age=$(( ($(date +%s) - $(date -d "$LAST" +%s)) / 86400 )); (( age > 7 )) && wrn "القرص $v: آخر Snapshot من $age يوم" || ok "القرص $v (${SZ}GB): آخر Snapshot من $age يوم"; fi
done
DLM=$(aws dlm get-lifecycle-policies --query 'Policies[?State==`ENABLED`].PolicyId' 2>/dev/null)
[[ -n "$DLM" ]] && ok "فيه جدول Snapshots تلقائي (DLM)" || wrn "مفيش جدول Snapshots تلقائي (DLM) في $REGION"

sec "6) من جوه السيرفر (لو Session Manager متفعّل)"
if [[ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$ID" --query 'InstanceInformationList[0].PingStatus' 2>/dev/null)" == Online ]]; then
  cat > /tmp/nqssm.json <<'J'
{"commands":["sudo nq-doctor 2>&1 | tail -45","echo","df -h / | tail -1","free -m | sed -n 2p","for s in nq-calls asterisk coturn apache2; do echo \"$s: $(systemctl is-active $s)\"; done"]}
J
  CID=$(aws ssm send-command --instance-ids "$ID" --document-name AWS-RunShellScript --comment "nq-check (read only)" \
        --parameters file:///tmp/nqssm.json --query 'Command.CommandId')
  sleep 8
  aws ssm get-command-invocation --command-id "$CID" --instance-id "$ID" --query 'StandardOutputContent' | sed 's/^/  /'
else
  wrn "Session Manager مش متفعّل على السيرفر — شغّل على السيرفر نفسه: sudo nq-doctor ؛ df -h ؛ free -m"
fi

fi
echo
(( BAD == 0 && WRN == 0 )) && echo "${G}النتيجة: كله تمام${N}" || echo "${Y}النتيجة: $BAD مشكلة · $WRN تنبيه — ابعت الشاشة دي كاملة${N}"
