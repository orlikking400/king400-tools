# כיבוי NAS

> ⬇️ **[הורדה (shutdown-nas.zip)](https://github.com/orlikking400/king400-tools/raw/main/downloads/shutdown-nas.zip)**: מחלצים את ה-ZIP · בפעם הראשונה מריצים את `התקנה ראשונה.bat`.

**כיבוי ה-NAS מהמחשב**

```text
לחיצה כפולה -> מנתק את כונן Z: ושולח ל-NAS פקודת כיבוי (דרך SSH).
בפעם הראשונה מבקש פעם אחת: כתובת ה-NAS, שם משתמש וסיסמה (נשמרים במחשב).
כדי שזה יעבוד צריך שב-NAS יהיה מופעל SSH (בהגדרות -> שירותים / Terminal -> SSH).
```

## הפעלה

- `shutdown-nas.bat`: לחיצה כפולה.
- או ישירות: `python "shutdown_nas.py"`

## דרישות

- Windows 10/11 ו-Python 3.10 ומעלה
- חבילות: `pip install paramiko`

---
[← לכל הכלים](../README.md) · נוצר ע״י king400
