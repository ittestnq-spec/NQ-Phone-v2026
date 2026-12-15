/// عنوان صفحة التليفون على السيرفر. التطبيق بيحمّلها من هنا (مش من جوه التطبيق)،
/// فأي تحديث على السيرفر بيوصل الموبايلات على طول من غير نسخة جديدة.
const String kServerUrl = 'https://3.89.245.93.sslip.io/phone/';

final Uri kServerUri = Uri.parse(kServerUrl);

/// الصفحات اللي تتفتح جوه التطبيق: صفحات السيرفر بتاعنا بس، والباقي بره.
bool isOurHost(Uri? u) => u != null && u.host == kServerUri.host;
