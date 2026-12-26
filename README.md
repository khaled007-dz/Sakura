# Sakura 🌸

A small Windows desktop widget: clock, Spotify controls, voice commands, timer, notes, weather, prayer times and free games.

أداة صغيرة لسطح مكتب ويندوز: ساعة، تحكم في Spotify، أوامر صوتية، مؤقت، ملاحظات، طقس، مواقيت الصلاة وألعاب مجانية.

## التحميل / Download
حمّل `Sakura.exe` من صفحة **Releases**. قد يظهر تحذير SmartScreen لأن الملف غير موقّع.
Get `Sakura.exe` from **Releases**. It is unsigned, so SmartScreen may warn you.

## الاستخدام / Usage
- زر ⚙ للإعدادات، واسحب الحافة لتغيير الحجم.
- زر 🎤 ثم قل **"screenshot"** أو **"clip it"** (English).
- تُحفظ اللقطات في `Pictures\Sakura`.
- "clip it" يحتاج إلى تفعيل التسجيل في الخلفية في Xbox Game Bar.

## الخصوصية / Privacy
الصوت يُعالَج على جهازك ولا يُرسل. Voice is processed on your PC and is not uploaded.

تتصل الأداة بهذه الخدمات عند تفعيل الميزة / Services contacted when a feature is on:

| Service | Data sent | Feature |
|---|---|---|
| Open-Meteo | City name / coordinates | Weather, prayer times |
| AlAdhan | Coordinates | Prayer times |
| Apple iTunes Search | Song artist and title | Album cover |
| GamerPower | No personal data (your IP is visible, as with any request) | Free games |

## البناء من الكود / Build from source
Python on Windows, then run `build.bat`.

## Credits
Data: [Open-Meteo](https://open-meteo.com), [AlAdhan](https://aladhan.com), [GamerPower](https://www.gamerpower.com), Apple iTunes Search. Speech: [Vosk](https://alphacephei.com/vosk/).

The MIT license covers the code only. `default.gif` shows a character owned by its rights holders and is not covered.
