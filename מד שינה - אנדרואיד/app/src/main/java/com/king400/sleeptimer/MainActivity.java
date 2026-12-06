package com.king400.sleeptimer;

import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class MainActivity extends Activity {

    private static final String PREFS = "sleep";
    private static final String KEY_START = "start";
    private static final String KEY_HISTORY = "history"; // lines: start;end
    private static final int MAX_HISTORY = 30;

    private SharedPreferences prefs;
    private TextView status, timer, result, historyView;
    private Button mainButton;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final SimpleDateFormat timeFmt = new SimpleDateFormat("HH:mm", Locale.getDefault());
    private final SimpleDateFormat dayFmt = new SimpleDateFormat("dd/MM", Locale.getDefault());

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            long start = prefs.getLong(KEY_START, 0);
            if (start > 0) {
                timer.setText(formatDuration(System.currentTimeMillis() - start, true));
                handler.postDelayed(this, 1000);
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.parseColor("#0F1226"));
        setContentView(buildUi());
        refresh();
    }

    @Override protected void onResume() { super.onResume(); refresh(); }
    @Override protected void onPause() { super.onPause(); handler.removeCallbacks(tick); }

    private View buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0F1226"));
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER_HORIZONTAL);
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        int p = dp(24);
        root.setPadding(p, dp(48), p, p);
        scroll.addView(root);

        TextView title = text("מד שינה", 30, "#FFFFFF", true);
        root.addView(title);

        status = text("", 18, "#AEB4E8", false);
        status.setPadding(0, dp(24), 0, 0);
        root.addView(status);

        timer = text("", 44, "#FFFFFF", true);
        timer.setPadding(0, dp(8), 0, dp(8));
        timer.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        root.addView(timer);

        mainButton = new Button(this);
        mainButton.setTextSize(24);
        mainButton.setTextColor(Color.WHITE);
        mainButton.setAllCaps(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(240), dp(240));
        lp.topMargin = dp(16);
        lp.bottomMargin = dp(16);
        mainButton.setLayoutParams(lp);
        mainButton.setOnClickListener(v -> onMainPressed());
        root.addView(mainButton);

        Button cancel = new Button(this);
        cancel.setText("ביטול");
        cancel.setTextColor(Color.parseColor("#AEB4E8"));
        cancel.setBackgroundColor(Color.TRANSPARENT);
        cancel.setOnClickListener(v -> {
            prefs.edit().remove(KEY_START).apply();
            refresh();
        });
        cancel.setTag("cancel");
        root.addView(cancel);

        result = text("", 22, "#FFD479", true);
        result.setPadding(0, dp(8), 0, dp(24));
        root.addView(result);

        TextView histTitle = text("היסטוריה", 20, "#FFFFFF", true);
        root.addView(histTitle);

        historyView = text("", 16, "#D6D9F5", false);
        historyView.setPadding(0, dp(12), 0, 0);
        historyView.setLineSpacing(dp(6), 1f);
        root.addView(historyView);

        mainButton.setTag(cancel);
        return scroll;
    }

    private void onMainPressed() {
        long start = prefs.getLong(KEY_START, 0);
        long now = System.currentTimeMillis();
        if (start == 0) {
            prefs.edit().putLong(KEY_START, now).apply();
            result.setText("לילה טוב 🌙");
        } else {
            String hist = prefs.getString(KEY_HISTORY, "");
            String entry = start + ";" + now;
            String[] lines = hist.isEmpty() ? new String[0] : hist.split("\n");
            StringBuilder sb = new StringBuilder(entry);
            for (int i = 0; i < lines.length && i < MAX_HISTORY - 1; i++) sb.append("\n").append(lines[i]);
            prefs.edit().remove(KEY_START).putString(KEY_HISTORY, sb.toString()).apply();
            result.setText("ישנת " + formatDuration(now - start, false) + " ☀️");
        }
        refresh();
    }

    private void refresh() {
        handler.removeCallbacks(tick);
        long start = prefs.getLong(KEY_START, 0);
        Button cancel = (Button) mainButton.getTag();
        if (start > 0) {
            status.setText("נרדמת ב-" + timeFmt.format(new Date(start)));
            mainButton.setText("קמתי ☀️");
            mainButton.setBackground(circle("#E8A33D"));
            cancel.setVisibility(View.VISIBLE);
            handler.post(tick);
        } else {
            status.setText("לחץ לפני השינה");
            timer.setText("");
            mainButton.setText("הולך לישון 🌙");
            mainButton.setBackground(circle("#4C55C7"));
            cancel.setVisibility(View.GONE);
        }
        renderHistory();
    }

    private void renderHistory() {
        String hist = prefs.getString(KEY_HISTORY, "");
        if (hist.isEmpty()) {
            historyView.setText("עדיין אין נתונים");
            return;
        }
        StringBuilder sb = new StringBuilder();
        long total = 0;
        int n = 0;
        for (String line : hist.split("\n")) {
            String[] parts = line.split(";");
            if (parts.length != 2) continue;
            long s = Long.parseLong(parts[0]);
            long e = Long.parseLong(parts[1]);
            if (n < 7) total += e - s;
            n++;
            sb.append(dayFmt.format(new Date(e))).append("   ")
              .append(timeFmt.format(new Date(s))).append("–").append(timeFmt.format(new Date(e)))
              .append("   ").append(formatDuration(e - s, false)).append("\n");
        }
        int avgCount = Math.min(n, 7);
        String avg = avgCount > 0 ? "ממוצע (" + avgCount + " לילות אחרונים): " + formatDuration(total / avgCount, false) + "\n\n" : "";
        historyView.setText(avg + sb.toString().trim());
    }

    private static String formatDuration(long ms, boolean withSeconds) {
        long totalSec = Math.max(0, ms / 1000);
        long h = totalSec / 3600, m = (totalSec % 3600) / 60, s = totalSec % 60;
        if (withSeconds) return String.format(Locale.US, "%02d:%02d:%02d", h, m, s);
        return h + " שע׳ " + m + " דק׳";
    }

    private TextView text(String s, int sp, String color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(Color.parseColor(color));
        t.setGravity(Gravity.CENTER);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private GradientDrawable circle(String color) {
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.OVAL);
        d.setColor(Color.parseColor(color));
        return d;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
