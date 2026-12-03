# חילוץ כתוביות צרובות

> ⬇️ **[הורדה (burnsub.zip)](https://github.com/orlikking400/king400-tools/raw/main/downloads/burnsub.zip)**: מחלצים את ה-ZIP · בפעם הראשונה מריצים את `התקנה ראשונה.bat`.

**burnsub.py - חילוץ כתוביות צרובות מסרט לקובץ SRT נקי.**

```text
גוררים סרט על burnsub-drop.bat, או:
    python burnsub.py movie.mkv

מה הוא עושה:
  1. סורק את תחתית המסך ומזהה כתוביות (OCR בעברית)
  2. סורק שוב, ברגישות גבוהה יותר, קטעים שבהם לא נמצאו כתוביות
  3. מנקה: פרסומות, כתוביות סיום, ג'יבריש, סימנים מיותרים, שגיאות OCR נפוצות
  4. מתקן זמנים ושומר SRT ליד הסרט

דרישות: ffmpeg, tesseract עם עברית, pip install opencv-python numpy pytesseract
```

## הפעלה

- `burnsub-drop.bat`: גוררים עליו קבצים או תיקייה, או לחיצה כפולה.
- או ישירות: `python "burnsub.py"`

## דרישות

- Windows 10/11 ו-Python 3.10 ומעלה
- חבילות: `pip install numpy opencv-python pytesseract`
- Tesseract OCR עם עברית (צריך להיות ב-PATH)
- ffmpeg (צריך להיות ב-PATH)

---
[← לכל הכלים](../README.md) · נוצר ע״י king400
