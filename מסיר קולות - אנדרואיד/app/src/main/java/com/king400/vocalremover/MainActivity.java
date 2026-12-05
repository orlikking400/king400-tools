package com.king400.vocalremover;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import org.json.JSONArray;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.net.URLDecoder;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

public class MainActivity extends Activity {
    static final int PORT = 8765;
    static final int PICK = 41;
    WebView web;
    ValueCallback<Uri[]> fileCb;
    SharedPreferences prefs;
    String server;
    boolean onServer = false;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("vr", MODE_PRIVATE);
        web = new WebView(this);
        web.setBackgroundColor(0xFF0f0d1a);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(true);
        s.setUserAgentString(s.getUserAgentString() + " King400App/1.0");
        web.addJavascriptInterface(new Bridge(), "Android");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame() && onServer) {
                    showConnect("לא הצלחתי להתחבר למחשב. ודא שהתוכנה פתוחה במחשב ושאתם באותה רשת.");
                }
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                if (url.startsWith("http")) {
                    v.evaluateJavascript("(function(){if(document.getElementById('k4app'))return;var b=document.createElement('button');b.id='k4app';b.textContent='⇄ מחשב';"
                            + "b.style.cssText='position:fixed;top:10px;left:10px;z-index:20;background:#272143;border:1px solid #332c55;color:#fff;border-radius:12px;padding:7px 12px;font-size:13px';"
                            + "b.onclick=function(){Android.disconnect()};document.body.appendChild(b)})()", null);
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"audio/*", "video/*"});
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
                try {
                    startActivityForResult(Intent.createChooser(i, "בחר שיר"), PICK);
                } catch (Exception e) {
                    fileCb = null;
                    return false;
                }
                return true;
            }
        });
        web.setDownloadListener((url, ua, cd, mime, len) -> download(url, mime));

        server = prefs.getString("server", null);
        if (server != null) {
            String saved = server;
            new Thread(() -> {
                boolean ok = check(saved);
                runOnUiThread(() -> {
                    if (ok) openServer(saved);
                    else showConnect(null);
                });
            }).start();
            web.loadUrl("file:///android_asset/connect.html#checking");
        } else {
            showConnect(null);
        }
    }

    void showConnect(String err) {
        onServer = false;
        String u = "file:///android_asset/connect.html";
        if (err != null) u += "#err=" + Uri.encode(err);
        web.loadUrl(u);
    }

    void openServer(String addr) {
        server = addr;
        prefs.edit().putString("server", addr).apply();
        onServer = true;
        web.loadUrl("http://" + addr + "/");
    }

    static boolean check(String addr) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL("http://" + addr + "/api/info").openConnection();
            c.setConnectTimeout(1500);
            c.setReadTimeout(2500);
            if (c.getResponseCode() != 200) return false;
            InputStream in = c.getInputStream();
            byte[] buf = new byte[4096];
            int n = in.read(buf);
            in.close();
            return n > 0 && new String(buf, 0, n, "UTF-8").contains("king400-vocal-remover");
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    List<String> localPrefixes() {
        Set<String> out = new LinkedHashSet<>();
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            for (Network n : cm.getAllNetworks()) {
                LinkProperties lp = cm.getLinkProperties(n);
                if (lp == null) continue;
                for (LinkAddress la : lp.getLinkAddresses()) {
                    if (la.getAddress() instanceof Inet4Address) {
                        String ip = la.getAddress().getHostAddress();
                        if (ip.startsWith("127.") || ip.startsWith("100.")) continue; // Tailscale גדול מדי לסריקה
                        out.add(ip.substring(0, ip.lastIndexOf('.') + 1));
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return new ArrayList<>(out);
    }

    void scan() {
        new Thread(() -> {
            List<String> found = Collections.synchronizedList(new ArrayList<>());
            ExecutorService ex = Executors.newFixedThreadPool(64);
            for (String pre : localPrefixes()) {
                for (int i = 1; i < 255; i++) {
                    String ip = pre + i;
                    ex.submit(() -> {
                        try (Socket so = new Socket()) {
                            so.connect(new InetSocketAddress(ip, PORT), 450);
                        } catch (Exception e) {
                            return;
                        }
                        if (check(ip + ":" + PORT)) found.add(ip + ":" + PORT);
                    });
                }
            }
            ex.shutdown();
            try {
                ex.awaitTermination(25, TimeUnit.SECONDS);
            } catch (InterruptedException ignored) {
            }
            JSONArray a = new JSONArray();
            for (String f : found) a.put(f);
            runOnUiThread(() -> web.evaluateJavascript("onScan(" + a + ")", null));
        }).start();
    }

    void download(String url, String mime) {
        try {
            Uri u = Uri.parse(url);
            String p = u.getQueryParameter("p");
            String name = p != null ? p.replace('\\', '/') : "song";
            name = name.substring(name.lastIndexOf('/') + 1);
            String dir = u.getQueryParameter("p") != null ? new java.io.File(p.replace('\\', '/')).getParentFile().getName() : "";
            String fname = (dir.isEmpty() ? "" : dir + " - ") + name;
            DownloadManager.Request r = new DownloadManager.Request(u);
            r.setTitle(fname);
            r.setDescription("מסיר קולות");
            if (mime != null) r.setMimeType(mime);
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            r.setDestinationInExternalPublicDir(Environment.DIRECTORY_MUSIC, "מסיר קולות/" + fname);
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(r);
            Toast.makeText(this, "נשמר בטלפון: Music/מסיר קולות", Toast.LENGTH_SHORT).show();
        } catch (Exception e) {
            Toast.makeText(this, "ההורדה נכשלה: " + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == PICK && fileCb != null) {
            Uri[] r = null;
            if (res == RESULT_OK && data != null) {
                ClipData cd = data.getClipData();
                if (cd != null) {
                    r = new Uri[cd.getItemCount()];
                    for (int i = 0; i < r.length; i++) r[i] = cd.getItemAt(i).getUri();
                } else if (data.getData() != null) {
                    r = new Uri[]{data.getData()};
                }
            }
            fileCb.onReceiveValue(r);
            fileCb = null;
            return;
        }
        super.onActivityResult(req, res, data);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    class Bridge {
        @JavascriptInterface
        public void scan() {
            MainActivity.this.scan();
        }

        @JavascriptInterface
        public void connect(String addr) {
            String a = addr.trim().replace("http://", "").replace("https://", "");
            if (a.endsWith("/")) a = a.substring(0, a.length() - 1);
            if (!a.contains(":")) a = a + ":" + PORT;
            String fa = a;
            new Thread(() -> {
                boolean ok = check(fa);
                runOnUiThread(() -> {
                    if (ok) openServer(fa);
                    else web.evaluateJavascript("onFail(" + org.json.JSONObject.quote(fa) + ")", null);
                });
            }).start();
        }

        @JavascriptInterface
        public String last() {
            return prefs.getString("server", "");
        }

        @JavascriptInterface
        public void disconnect() {
            runOnUiThread(() -> showConnect(null));
        }
    }
}
