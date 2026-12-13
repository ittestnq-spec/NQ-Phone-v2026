# 4.54 — TURN TLS (بورت 5349) ماكانش شغال

**اللي ظهر:** فحص CloudShell قال إن 5349 مفتوح في AWS بس مابيردش، و`ss` على السيرفر وراه إن coturn شغال على 3478 (UDP + TCP) بس، ومفيش حاجة على 5349.

**السبب:** `nq-turn` كان بيدوّر على الشهادة في `/etc/letsencrypt/live/...`، لكن FreePBX بيحط شهادته في `/etc/asterisk/keys/`، فـ coturn اشتغل من غير شهادة وقفل جزء الـ TLS لوحده. وكمان سجل coturn ماكانش بيتكتب (`/var/log/turnserver.log` مالوش صلاحية).

**التصليح:**
- أداة جديدة `nq-turn-cert`: بتاخد **نفس الشهادة اللي Apache شغال بيها** وتنسخها لـ `/etc/coturn/certs` بصلاحيات مستخدم coturn، وبتشتغل لوحدها كل يوم (لو FreePBX جدّد الشهادة بيتعمل restart لـ coturn).
- `nq-update` بيصلّح إعداد TURN الموجود من غير ما يغيّر السر (البرامج مش محتاجة حاجة).
- سجل coturn بقى في `journalctl -u coturn`.
- `nq-turn status` و`nq-doctor` بقوا يقولوا حالة 5349.
- اتشال `chmod` اللي كان بيفتح صلاحيات مفاتيح letsencrypt.
