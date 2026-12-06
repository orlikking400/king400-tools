package com.king400.sleeptimer;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DatePickerDialog;
import android.app.TimePickerDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.format.DateFormat;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

public class MainActivity extends Activity {

    private static final String PREFS = "sleep";
    private static final String KEY_START = "start";
    private static final String KEY_HISTORY = "history"; // lines: start;end
    private static final int MAX_HISTORY = 120;
    private static final long H = 3600_000L;
    private static final String[] DAYS = {"ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"};
    private static final String DAY_LETTERS = "אבגדהוש";
    private static final int DIALOG_THEME = android.R.style.Theme_Material_Dialog_Alert;

    // colors
    private static final int BG = 0xFF0B0E22, CARD = 0xFF161A36, CARD2 = 0xFF1E2347, LINE = 0xFF2A3060;
    private static final int MUT = 0xFF9AA1D6, DIM = 0xFF6E75A8, BLUE = 0xFF5B64E8, SUN = 0xFFF2A541;
    private static final int GOLD = 0xFFFFD479, GOOD = 0xFF4CD69B, MID = 0xFFF2C94C, BAD = 0xFFF2706B;

    private SharedPreferences prefs;
    private TextView today, status, timer, result, sLast, sAvg, sBest, undoText;
    private Button mainButton, cancelButton, clearButton;
    private LinearLayout historyList, chartCard, undoBar;
    private ChartView chart;
    private Runnable undoAction;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable hideUndo = () -> undoBar.setVisibility(View.GONE);

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            long start = prefs.getLong(KEY_START, 0);
            if (start > 0) {
                timer.setText(formatClock(System.currentTimeMillis() - start));
                handler.postDelayed(this, 1000);
            }
        }
    };

    // ---------- lifecycle ----------

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        setContentView(buildUi());
        refresh();
    }

    @Override protected void onResume() { super.onResume(); refresh(); }
    @Override protected void onPause() { super.onPause(); handler.removeCallbacks(tick); }

    // ---------- data ----------

    private List<long[]> loadHistory() {
        List<long[]> list = new ArrayList<>();
        String raw = prefs.getString(KEY_HISTORY, "");
        if (raw.isEmpty()) return list;
        for (String line : raw.split("\n")) {
            String[] p = line.split(";");
            if (p.length != 2) continue;
            try { list.add(new long[]{Long.parseLong(p[0]), Long.parseLong(p[1])}); } catch (NumberFormatException ignored) {}
        }
        Collections.sort(list, (a, b) -> Long.compare(b[1], a[1]));
        return list;
    }

    private void saveHistory(List<long[]> list) {
        Collections.sort(list, (a, b) -> Long.compare(b[1], a[1]));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < list.size() && i < MAX_HISTORY; i++) {
            if (i > 0) sb.append("\n");
            sb.append(list.get(i)[0]).append(";").append(list.get(i)[1]);
        }
        prefs.edit().putString(KEY_HISTORY, sb.toString()).apply();
    }

    // ---------- UI ----------

    private View buildUi() {
        FrameLayout frame = new FrameLayout(this);
        frame.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0xFF22276A, BG, BG}));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        frame.addView(scroll);

        LinearLayout root = vertical();
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        root.setPadding(dp(18), dp(28), dp(18), dp(40));
        scroll.addView(root);

        // header
        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text("🌙 מד שינה", 26, Color.WHITE, true);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        today = text("", 15, MUT, false);
        header.addView(today);
        root.addView(header);
        space(root, 16);

        // hero card
        LinearLayout hero = card();
        hero.setGravity(Gravity.CENTER_HORIZONTAL);
        status = text("", 17, MUT, false);
        status.setGravity(Gravity.CENTER);
        status.setOnClickListener(v -> { if (prefs.getLong(KEY_START, 0) > 0) editStart(); });
        hero.addView(status);
        timer = text("", 44, Color.WHITE, true);
        timer.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        timer.setGravity(Gravity.CENTER);
        hero.addView(timer);

        mainButton = new Button(this);
        mainButton.setTextSize(22);
        mainButton.setTextColor(Color.WHITE);
        mainButton.setTypeface(Typeface.DEFAULT_BOLD);
        mainButton.setAllCaps(false);
        mainButton.setStateListAnimator(null);
        mainButton.setElevation(dp(12));
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(dp(200), dp(200));
        blp.topMargin = dp(14);
        blp.bottomMargin = dp(6);
        hero.addView(mainButton, blp);
        mainButton.setOnClickListener(v -> onMainPressed());

        cancelButton = flatButton("ביטול", DIM);
        cancelButton.setOnClickListener(v -> {
            long old = prefs.getLong(KEY_START, 0);
            prefs.edit().remove(KEY_START).apply();
            result.setText("");
            refresh();
            showUndo("השינה בוטלה", () -> prefs.edit().putLong(KEY_START, old).apply());
        });
        hero.addView(cancelButton);

        result = text("", 20, GOLD, true);
        result.setGravity(Gravity.CENTER);
        hero.addView(result);
        root.addView(hero);
        space(root, 14);

        // stats
        LinearLayout stats = new LinearLayout(this);
        sLast = statTile(stats, "לילה אחרון");
        sAvg = statTile(stats, "ממוצע 7 לילות");
        sBest = statTile(stats, "הכי ארוך");
        root.addView(stats);
        space(root, 14);

        // chart
        chartCard = card();
        chartCard.addView(sectionTitle("7 הלילות האחרונים", "יעד: 8 שעות"));
        chart = new ChartView(this);
        chartCard.addView(chart, new LinearLayout.LayoutParams(-1, dp(150)));
        root.addView(chartCard);
        space(root, 14);

        // history
        LinearLayout histCard = card();
        histCard.addView(sectionTitle("היסטוריה", "לחיצה על לילה = עריכה"));
        historyList = vertical();
        histCard.addView(historyList);
        LinearLayout tools = new LinearLayout(this);
        tools.setPadding(0, dp(14), 0, 0);
        Button add = pillButton("＋ הוספת לילה", Color.WHITE, CARD2, LINE);
        add.setOnClickListener(v -> editNight(-1));
        LinearLayout.LayoutParams tl = new LinearLayout.LayoutParams(0, dp(48), 1);
        tools.addView(add, tl);
        clearButton = pillButton("מחיקת הכל", BAD, CARD2, 0xFF6A3A4E);
        clearButton.setOnClickListener(v -> confirmClearAll());
        LinearLayout.LayoutParams tr = new LinearLayout.LayoutParams(0, dp(48), 1);
        tr.setMarginStart(dp(10));
        tools.addView(clearButton, tr);
        histCard.addView(tools);
        root.addView(histCard);

        // undo bar
        undoBar = new LinearLayout(this);
        undoBar.setGravity(Gravity.CENTER_VERTICAL);
        undoBar.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        undoBar.setPadding(dp(18), dp(6), dp(10), dp(6));
        undoBar.setBackground(round(Color.WHITE, 14, 0));
        undoBar.setElevation(dp(8));
        undoText = text("", 15, 0xFF111111, false);
        undoBar.addView(undoText, new LinearLayout.LayoutParams(0, -2, 1));
        Button undoBtn = flatButton("ביטול", 0xFF3E46C2);
        undoBtn.setTypeface(Typeface.DEFAULT_BOLD);
        undoBtn.setOnClickListener(v -> {
            if (undoAction != null) undoAction.run();
            undoAction = null;
            undoBar.setVisibility(View.GONE);
            refresh();
        });
        undoBar.addView(undoBtn);
        undoBar.setVisibility(View.GONE);
        FrameLayout.LayoutParams ulp = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        ulp.setMargins(dp(16), 0, dp(16), dp(20));
        frame.addView(undoBar, ulp);

        return frame;
    }

    private void refresh() {
        handler.removeCallbacks(tick);
        Calendar now = Calendar.getInstance();
        today.setText("יום " + DAYS[now.get(Calendar.DAY_OF_WEEK) - 1] + ", " + dayMonth(now.getTimeInMillis()));

        long start = prefs.getLong(KEY_START, 0);
        if (start > 0) {
            status.setText("נרדמת ב-" + hm(start) + " ✏️");
            status.setTextColor(GOLD);
            mainButton.setText("☀️\nקמתי");
            mainButton.setBackground(glowCircle(SUN, 0xFFE07B2E));
            cancelButton.setVisibility(View.VISIBLE);
            handler.post(tick);
        } else {
            status.setText("לוחצים לפני שנרדמים");
            status.setTextColor(MUT);
            timer.setText("");
            mainButton.setText("🌙\nהולך לישון");
            mainButton.setBackground(glowCircle(BLUE, 0xFF3E46C2));
            cancelButton.setVisibility(View.GONE);
        }

        List<long[]> hist = loadHistory();
        // stats
        if (hist.isEmpty()) {
            sLast.setText("–"); sAvg.setText("–"); sBest.setText("–");
        } else {
            long total = 0, best = 0;
            int n = Math.min(7, hist.size());
            for (int i = 0; i < n; i++) total += hist.get(i)[1] - hist.get(i)[0];
            for (long[] e : hist) best = Math.max(best, e[1] - e[0]);
            sLast.setText(shortDur(hist.get(0)[1] - hist.get(0)[0]));
            sAvg.setText(shortDur(total / n));
            sBest.setText(shortDur(best));
        }
        chartCard.setVisibility(hist.isEmpty() ? View.GONE : View.VISIBLE);
        chart.setData(hist.subList(0, Math.min(7, hist.size())));

        // list
        historyList.removeAllViews();
        clearButton.setVisibility(hist.isEmpty() ? View.GONE : View.VISIBLE);
        if (hist.isEmpty()) {
            TextView empty = text("עדיין אין נתונים", 15, DIM, false);
            empty.setGravity(Gravity.CENTER);
            empty.setPadding(0, dp(12), 0, dp(12));
            historyList.addView(empty);
        }
        for (int i = 0; i < hist.size(); i++) {
            final int idx = i;
            long s = hist.get(i)[0], e = hist.get(i)[1];
            LinearLayout row = new LinearLayout(this);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(4), dp(12), dp(4), dp(12));
            row.setOnClickListener(v -> editNight(idx));
            row.setBackgroundResource(android.R.drawable.list_selector_background);

            View dot = new View(this);
            dot.setBackground(round(qualityColor(e - s), 5, 0));
            LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(dp(10), dp(10));
            dlp.setMarginEnd(dp(12));
            row.addView(dot, dlp);

            LinearLayout col = vertical();
            col.addView(text("יום " + DAYS[dow(e)] + " · " + dayMonth(e), 15, Color.WHITE, true));
            TextView times = text(hm(s) + " – " + hm(e), 13, MUT, false);
            times.setTextDirection(View.TEXT_DIRECTION_LTR);
            times.setGravity(Gravity.START);
            col.addView(times);
            row.addView(col, new LinearLayout.LayoutParams(0, -2, 1));

            row.addView(text(longDur(e - s), 16, Color.WHITE, true));
            TextView pen = text("  ✏️", 13, DIM, false);
            row.addView(pen);
            historyList.addView(row);

            if (i < hist.size() - 1) {
                View sep = new View(this);
                sep.setBackgroundColor(LINE);
                historyList.addView(sep, new LinearLayout.LayoutParams(-1, 1));
            }
        }
    }

    private void onMainPressed() {
        long start = prefs.getLong(KEY_START, 0);
        long now = System.currentTimeMillis();
        if (start == 0) {
            prefs.edit().putLong(KEY_START, now).apply();
            result.setText("לילה טוב 🌙");
        } else {
            List<long[]> hist = loadHistory();
            hist.add(new long[]{start, now});
            saveHistory(hist);
            prefs.edit().remove(KEY_START).apply();
            result.setText("ישנת " + longDur(now - start) + " ☀️");
        }
        refresh();
    }

    // ---------- editing ----------

    /** Edit the bedtime while still sleeping. */
    private void editStart() {
        final long[] t = {prefs.getLong(KEY_START, System.currentTimeMillis())};
        pickDateTime(t[0], picked -> {
            if (picked >= System.currentTimeMillis()) { toastInfo("השעה צריכה להיות בעבר"); return; }
            prefs.edit().putLong(KEY_START, picked).apply();
            refresh();
        });
    }

    /** idx >= 0 edits a night, idx == -1 adds a new one. */
    private void editNight(int idx) {
        List<long[]> hist = loadHistory();
        final long[] v = new long[2];
        if (idx >= 0) {
            v[0] = hist.get(idx)[0];
            v[1] = hist.get(idx)[1];
        } else {
            Calendar c = Calendar.getInstance();
            c.set(Calendar.HOUR_OF_DAY, 7); c.set(Calendar.MINUTE, 0); c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0);
            v[1] = c.getTimeInMillis();
            v[0] = v[1] - 8 * H;
        }

        LinearLayout box = vertical();
        box.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        box.setPadding(dp(22), dp(8), dp(22), 0);
        box.addView(text("הלכתי לישון", 14, MUT, false));
        Button startBtn = pillButton("", Color.WHITE, CARD2, LINE);
        box.addView(startBtn, new LinearLayout.LayoutParams(-1, dp(52)));
        space(box, 12);
        box.addView(text("קמתי", 14, MUT, false));
        Button endBtn = pillButton("", Color.WHITE, CARD2, LINE);
        box.addView(endBtn, new LinearLayout.LayoutParams(-1, dp(52)));
        TextView durView = text("", 17, GOLD, true);
        durView.setPadding(0, dp(14), 0, 0);
        box.addView(durView);
        TextView err = text("", 14, BAD, false);
        box.addView(err);

        Runnable update = () -> {
            startBtn.setText(fullStamp(v[0]));
            endBtn.setText(fullStamp(v[1]));
            durView.setText(v[1] > v[0] ? "משך: " + longDur(v[1] - v[0]) : "");
            err.setText("");
        };
        update.run();
        startBtn.setOnClickListener(x -> pickDateTime(v[0], p -> { v[0] = p; update.run(); }));
        endBtn.setOnClickListener(x -> pickDateTime(v[1], p -> { v[1] = p; update.run(); }));

        AlertDialog.Builder b = new AlertDialog.Builder(this, DIALOG_THEME)
                .setTitle(idx >= 0 ? "עריכת לילה" : "הוספת לילה")
                .setView(box)
                .setPositiveButton("שמירה", null)
                .setNegativeButton("ביטול", null);
        if (idx >= 0) b.setNeutralButton("🗑 מחיקה", null);
        AlertDialog d = b.create();
        d.setOnShowListener(x -> {
            d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(y -> {
                if (v[1] <= v[0]) { err.setText("שעת הקימה צריכה להיות אחרי שעת השינה"); return; }
                if (v[1] - v[0] > 24 * H) { err.setText("יותר מ-24 שעות? כדאי לבדוק את התאריך"); return; }
                List<long[]> h = loadHistory();
                if (idx >= 0) h.set(idx, new long[]{v[0], v[1]}); else h.add(new long[]{v[0], v[1]});
                saveHistory(h);
                d.dismiss();
                refresh();
            });
            if (idx >= 0) {
                Button del = d.getButton(AlertDialog.BUTTON_NEUTRAL);
                del.setTextColor(BAD);
                del.setOnClickListener(y -> {
                    List<long[]> h = loadHistory();
                    final long[] gone = h.remove(idx);
                    saveHistory(h);
                    d.dismiss();
                    refresh();
                    showUndo("הלילה נמחק", () -> { List<long[]> r = loadHistory(); r.add(gone); saveHistory(r); });
                });
            }
        });
        d.show();
    }

    private void confirmClearAll() {
        new AlertDialog.Builder(this, DIALOG_THEME)
                .setTitle("למחוק את כל ההיסטוריה?")
                .setMessage("כל הלילות יימחקו מהטלפון.")
                .setPositiveButton("מחיקה", (dd, w) -> {
                    final String old = prefs.getString(KEY_HISTORY, "");
                    prefs.edit().putString(KEY_HISTORY, "").apply();
                    refresh();
                    showUndo("כל ההיסטוריה נמחקה", () -> prefs.edit().putString(KEY_HISTORY, old).apply());
                })
                .setNegativeButton("ביטול", null)
                .show();
    }

    private interface Picked { void on(long millis); }

    private void pickDateTime(long initial, Picked cb) {
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(initial);
        new DatePickerDialog(this, DIALOG_THEME, (view, y, m, day) -> {
            c.set(y, m, day);
            new TimePickerDialog(this, DIALOG_THEME, (tv, hour, min) -> {
                c.set(Calendar.HOUR_OF_DAY, hour);
                c.set(Calendar.MINUTE, min);
                c.set(Calendar.SECOND, 0);
                c.set(Calendar.MILLISECOND, 0);
                cb.on(c.getTimeInMillis());
            }, c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE), true).show();
        }, c.get(Calendar.YEAR), c.get(Calendar.MONTH), c.get(Calendar.DAY_OF_MONTH)).show();
    }

    private void showUndo(String msg, Runnable action) {
        undoAction = action;
        undoText.setText(msg);
        undoBar.setVisibility(View.VISIBLE);
        handler.removeCallbacks(hideUndo);
        handler.postDelayed(hideUndo, 5000);
    }

    private void toastInfo(String msg) {
        android.widget.Toast.makeText(this, msg, android.widget.Toast.LENGTH_SHORT).show();
    }

    // ---------- chart ----------

    private class ChartView extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF r = new RectF();
        private List<long[]> data = new ArrayList<>();

        ChartView(Context c) { super(c); }

        void setData(List<long[]> d) {
            data = new ArrayList<>(d);
            Collections.reverse(data); // oldest first, newest at the left end in RTL
            invalidate();
        }

        @Override protected void onDraw(Canvas cv) {
            if (data.isEmpty()) return;
            float w = getWidth(), h = getHeight();
            float top = dp(18), bottom = h - dp(20), area = bottom - top;
            long max = 10 * H;
            for (long[] e : data) max = Math.max(max, e[1] - e[0]);

            // goal line at 8h
            float gy = bottom - area * (8f * H / max);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(dp(1));
            p.setColor(DIM);
            p.setPathEffect(new DashPathEffect(new float[]{dp(4), dp(4)}, 0));
            cv.drawLine(0, gy, w, gy, p);
            p.setPathEffect(null);
            p.setStyle(Paint.Style.FILL);
            p.setTextSize(dp(11));
            p.setTextAlign(Paint.Align.LEFT);
            cv.drawText("8", 0, gy - dp(4), p);

            int n = 7;
            float slot = w / n, bw = Math.min(dp(34), slot - dp(10));
            p.setTextAlign(Paint.Align.CENTER);
            for (int i = 0; i < data.size(); i++) {
                long dur = data.get(i)[1] - data.get(i)[0];
                // RTL: newest at the left, oldest at the right
                float cx = w - slot * (i + 0.5f) - slot * (n - data.size());
                float bh = Math.max(dp(4), area * ((float) dur / max));
                r.set(cx - bw / 2, bottom - bh, cx + bw / 2, bottom);
                p.setColor(qualityColor(dur));
                cv.drawRoundRect(r, dp(8), dp(8), p);
                p.setColor(Color.WHITE);
                cv.drawText(shortDur(dur), cx, bottom - bh - dp(5), p);
                p.setColor(MUT);
                cv.drawText(DAY_LETTERS.charAt(dow(data.get(i)[1])) + "׳", cx, h - dp(4), p);
            }
        }
    }

    // ---------- formatting ----------

    private static String pad(long n) { return n < 10 ? "0" + n : String.valueOf(n); }

    private String hm(long t) { return DateFormat.format("HH:mm", t).toString(); }

    private String dayMonth(long t) { return DateFormat.format("dd/MM", t).toString(); }

    private String fullStamp(long t) { return "יום " + DAYS[dow(t)] + " " + dayMonth(t) + "  ·  " + hm(t); }

    private static int dow(long t) {
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(t);
        return c.get(Calendar.DAY_OF_WEEK) - 1;
    }

    private static String formatClock(long ms) {
        long s = Math.max(0, ms / 1000);
        return pad(s / 3600) + ":" + pad(s % 3600 / 60) + ":" + pad(s % 60);
    }

    private static String shortDur(long ms) {
        long m = Math.max(0, Math.round(ms / 60000.0));
        return (m / 60) + ":" + pad(m % 60);
    }

    private static String longDur(long ms) {
        long m = Math.max(0, Math.round(ms / 60000.0));
        return (m / 60) + " שע׳ " + (m % 60) + " דק׳";
    }

    private static int qualityColor(long ms) {
        return ms >= 7 * H ? GOOD : ms >= 6 * H ? MID : BAD;
    }

    // ---------- view helpers ----------

    private LinearLayout vertical() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    private LinearLayout card() {
        LinearLayout c = vertical();
        c.setPadding(dp(20), dp(20), dp(20), dp(20));
        c.setBackground(round(CARD, 22, LINE));
        return c;
    }

    private View sectionTitle(String title, String hint) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, 0, 0, dp(12));
        row.addView(text(title, 18, Color.WHITE, true), new LinearLayout.LayoutParams(0, -2, 1));
        row.addView(text(hint, 13, DIM, false));
        return row;
    }

    private TextView statTile(LinearLayout parent, String label) {
        LinearLayout tile = vertical();
        tile.setGravity(Gravity.CENTER);
        tile.setPadding(dp(6), dp(14), dp(6), dp(14));
        tile.setBackground(round(CARD, 18, LINE));
        TextView value = text("–", 20, Color.WHITE, true);
        value.setGravity(Gravity.CENTER);
        tile.addView(value);
        TextView l = text(label, 13, MUT, false);
        l.setGravity(Gravity.CENTER);
        tile.addView(l);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
        if (parent.getChildCount() > 0) lp.setMarginStart(dp(10));
        parent.addView(tile, lp);
        return value;
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private Button flatButton(String label, int color) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setTextColor(color);
        b.setBackgroundColor(Color.TRANSPARENT);
        return b;
    }

    private Button pillButton(String label, int textColor, int bg, int border) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setTextColor(textColor);
        b.setStateListAnimator(null);
        b.setBackground(round(bg, 14, border));
        return b;
    }

    private GradientDrawable round(int color, int radiusDp, int stroke) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        if (stroke != 0) d.setStroke(dp(1), stroke);
        return d;
    }

    private GradientDrawable glowCircle(int c1, int c2) {
        GradientDrawable d = new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{c1, c2});
        d.setShape(GradientDrawable.OVAL);
        d.setStroke(dp(8), (c1 & 0x00FFFFFF) | 0x33000000);
        return d;
    }

    private void space(ViewGroup parent, int h) {
        parent.addView(new View(this), new LinearLayout.LayoutParams(1, dp(h)));
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
