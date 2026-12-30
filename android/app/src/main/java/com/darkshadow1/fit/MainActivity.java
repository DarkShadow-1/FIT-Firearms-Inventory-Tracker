package com.darkshadow1.fit;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.text.Html;
import android.util.Log;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * FIT on Android: starts FIT's own server (the same Python code as the desktop apps) on
 * 127.0.0.1 inside the app, and shows it full screen. The database is encrypted with SQLCipher.
 *
 * The pages get the same window.pywebview.api bridge as the desktop apps (Save, Export, Print,
 * folders), answered by fit_android.py with Android's own file and print dialogs (Host.java).
 */
public class MainActivity extends Activity {
    static final String TAG = "FIT";
    private static final int REQ_FILES = 9001;

    WebView web;
    android.widget.FrameLayout root;        // web on top; PDF pages are laid out behind it
    Host host;
    private volatile String pageUrl = "";
    private final ExecutorService bridgeThreads = Executors.newCachedThreadPool();
    private ValueCallback<Uri[]> fileCallback;
    private Uri captureUri;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        host = new Host(this);
        web = new WebView(this);
        root = new android.widget.FrameLayout(this);
        root.addView(web, new android.widget.FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        // Android 15+ draws apps under the status and navigation bars: keep FIT's pages clear of
        // them (and of the keyboard), or the menu bar sits where Android takes the taps.
        root.setBackgroundColor(0xFF3D5A3C);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                        | android.view.WindowInsets.Type.displayCutout() | android.view.WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
            } else {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return insets;
        });
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);          // photos chosen with the file picker or camera
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new JsBridge(), "FITAndroid");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (isFit(u.toString())) return false;                 // FIT itself
                try {                                                  // anything else: the browser
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (Exception e) {
                    Log.w(TAG, "No app for " + u);
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                pageUrl = url == null ? "" : url;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                pageUrl = url == null ? "" : url;
                if (isFit(pageUrl)) Log.i(TAG, "page: " + Uri.parse(pageUrl).getPath());
                if (isFit(pageUrl)) view.evaluateJavascript(BRIDGE_JS, null);
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                return chooseFiles(callback, params);
            }
        });
        web.setDownloadListener((url, ua, disposition, mime, length) -> {
            if (!isFit(url)) return;
            String name = URLUtil.guessFileName(url, disposition, mime);
            String path = Uri.parse(url).getEncodedPath();
            String q = Uri.parse(url).getEncodedQuery();
            if (q != null) path += "?" + q;
            final String p = path;
            bridgeThreads.submit(() -> {
                try {
                    // A firearm's document: show it in a viewer app. Anything else: Save screen.
                    boolean doc = p.matches("/firearms/\\d+/documents/\\d+.*");
                    String r = doc
                            ? callPython("open_document", new JSONArray().put(p).put(name).put(mime == null ? "" : mime).toString())
                            : callPython("save_url", new JSONArray().put(p).put(name).toString());
                    Object v = new JSONObject("{\"v\":" + r + "}").opt("v");
                    if (v instanceof String && !doc) host.toast("Saved " + v);
                } catch (Exception e) {
                    host.toast("Could not save: " + e.getMessage());
                }
            });
        });
        if (android.os.Build.VERSION.SDK_INT >= 33) {       // Back: the previous FIT page
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, () -> {
                        if (web.canGoBack()) web.goBack(); else moveTaskToBack(true);
                    });
        }
        showMessage("Starting FIT…", "Opening the encrypted database.");
        host.cleanCaptures(false);
        OpenProvider.clean(this, true);                 // documents opened last time

        final boolean selftest = debuggable() && getIntent().getBooleanExtra("selftest", false);
        new Thread(() -> {
            try {
                forgetSignIn();
                File src;
                // One start at a time: if Android recreates this screen while FIT is starting (e.g. the
                // tablet is rotated), the second start waits and then uses the code the first unpacked.
                synchronized (STARTUP) {
                    src = unpackSource();
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                }
                File docs = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS);
                PyObject link = Python.getInstance().getModule("fit_android").callAttr(
                        "start", src.getPath(), new File(getFilesDir(), "FIT").getPath(),
                        docs.getPath(), host, selftest);
                final String url = link.toString();
                runOnUiThread(() -> web.loadUrl(url));
            } catch (Throwable t) {
                Log.e(TAG, "FIT did not start", t);
                runOnUiThread(() -> showMessage("FIT could not start", String.valueOf(t)));
            }
        }, "fit-start").start();
    }

    boolean debuggable() {
        return (getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0;
    }

    // ------------------------------------------------------------------------------------------
    // UI test steps for the emulator test (test builds only):
    //   am start -n com.darkshadow1.fit/.MainActivity --es uitest <step>
    // ------------------------------------------------------------------------------------------
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        String step = intent.getStringExtra("uitest");
        if (step != null && debuggable()) uiTest(step);
    }

    private void uiTest(String step) {
        Log.i(TAG, "UITEST " + step);
        String base = pageUrl.startsWith("http://127.0.0.1:") ?
                pageUrl.substring(0, pageUrl.indexOf('/', "http://".length())) : "";
        if (step.startsWith("go:")) {
            web.loadUrl(base + step.substring(3));
        } else if (step.startsWith("rect:")) {            // where a link is on the screen
            String sel = step.substring(5);
            web.evaluateJavascript("(function(){var e=document.querySelector(" + JSONObject.quote(sel)
                    + ");if(!e)return '';var r=e.getBoundingClientRect();return (r.left+r.width/2)+','+(r.top+r.height/2);})()",
                    v -> {
                        try {
                            String[] xy = v.replace("\"", "").split(",");
                            int[] loc = new int[2];
                            web.getLocationOnScreen(loc);
                            float d = getResources().getDisplayMetrics().density;
                            Log.i(TAG, "UITEST tap " + Math.round(loc[0] + Float.parseFloat(xy[0]) * d)
                                    + " " + Math.round(loc[1] + Float.parseFloat(xy[1]) * d));
                        } catch (Exception e) {
                            Log.i(TAG, "UITEST tap none " + v);
                        }
                    });
        } else if (step.equals("setup")) {                // first start: no sign-in, as a new user might
            web.evaluateJavascript("(function(){var c=document.getElementById('require-signin');"
                    + "if(c)c.checked=false;var f=document.getElementById('setup-form');if(f)f.submit();})()", null);
        } else if (step.equals("signin-on")) {            // Admin → Turn sign-in on (creates the login)
            web.evaluateJavascript("(function(){var f=document.querySelector(\"form[action='/admin/settings/signin-on']\");"
                    + "if(!f)return;f.username.value='dave';f.password.value='test-password-123';"
                    + "if(f.confirm)f.confirm.value='test-password-123';f.submit();})()", null);
        } else if (step.equals("chooser")) {
            chooseFiles(uris -> Log.i(TAG, "UITEST chooser result " + (uris == null ? 0 : uris.length)),
                    new WebChromeClient.FileChooserParams() {
                        public int getMode() { return MODE_OPEN_MULTIPLE; }
                        public String[] getAcceptTypes() { return new String[]{"image/*,.heic,.heif"}; }
                        public boolean isCaptureEnabled() { return false; }
                        public CharSequence getTitle() { return null; }
                        public String getFilenameHint() { return null; }
                        public Intent createIntent() { return null; }
                    });
        } else {                                           // the pages' bridge: save / print / export
            final String method, args;
            switch (step) {
                case "save":   method = "save_url";        args = "[\"/export/fit-export.xlsx\",\"FIT test.xlsx\"]"; break;
                case "print":  method = "print_url";       args = "[\"/reports/print/summary\",\"FIT test\"]"; break;
                case "export": method = "export_transfer"; args = "[\"test-password-1\",\"FIT test.fit\"]"; break;
                case "opendoc": method = "open_document";  args = "[\"/reports/summary.pdf\",\"FIT test.pdf\",\"application/pdf\"]"; break;
                default: Log.i(TAG, "UITEST unknown step " + step); return;
            }
            bridgeThreads.submit(() -> {
                try {
                    Log.i(TAG, "UITEST " + step + " result " + callPython(method, args));
                } catch (Throwable t) {
                    Log.i(TAG, "UITEST " + step + " error " + t);
                }
            });
        }
    }

    /** Each start of the app begins signed out, as in the desktop apps: if sign-in is on, FIT asks
     *  for the password after Quit or after Android closed the app (switching apps doesn't). The
     *  web view would otherwise keep FIT's sign-in cookie on disk – even one ended by Sign out
     *  moments before the app was closed, as it saves cookies only now and then. */
    private void forgetSignIn() throws InterruptedException {
        java.util.concurrent.CountDownLatch done = new java.util.concurrent.CountDownLatch(1);
        runOnUiThread(() -> {
            CookieManager cm = CookieManager.getInstance();
            cm.removeAllCookies(ok -> {        // only FIT's own cookies exist in this app
                cm.flush();
                done.countDown();
            });
        });
        done.await(5, java.util.concurrent.TimeUnit.SECONDS);
        Log.i(TAG, "start: signed out (cookies cleared)");
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();   // Sign out (or sign in) is saved before Android may close FIT
    }

        static boolean isFit(String url) {
        return url != null && url.startsWith("http://127.0.0.1:");
    }

    private void showMessage(String title, String text) {
        String html = "<html><body style='font-family:sans-serif;padding:3em;color:#222'><h2>"
                + Html.escapeHtml(title) + "</h2><p>" + Html.escapeHtml(text) + "</p></body></html>";
        web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    // ------------------------------------------------------------------------------------------
    // The bridge: window.pywebview.api.<method>(...) → fit_android.bridge_call → a Promise
    // ------------------------------------------------------------------------------------------
    private static final String BRIDGE_JS =
            "(function(){if(window.pywebview)return;var p={},n=0;" +
            "window.__fitReply=function(id,ok,v){var c=p[id];delete p[id];if(c){ok?c[0](v):c[1](v);}};" +
            "function call(m,a){return new Promise(function(res,rej){var id=++n;p[id]=[res,rej];" +
            "FITAndroid.call(id,m,JSON.stringify(a));});}" +
            "var api={};['save_url','save_folder','export_transfer','print_url','choose_folder'," +
            "'open_folder','open_url','quit','bridge_ready'].forEach(function(m){api[m]=function(){" +
            "return call(m,Array.prototype.slice.call(arguments));};});" +
            "window.pywebview={api:api,android:true};" +
            "window.dispatchEvent(new Event('pywebviewready'));" +
            // the status bar strip takes the menu bar's colour, in light and dark mode
            "function bar(){var h=document.querySelector('header.top');" +
            "if(h)FITAndroid.barColor(getComputedStyle(h).backgroundColor);}" +
            "bar();new MutationObserver(bar).observe(document.documentElement," +
            "{attributes:true,attributeFilter:['data-theme']});})();";

    String callPython(String method, String argsJson) {
        return Python.getInstance().getModule("fit_android")
                .callAttr("bridge_call", method, argsJson).toString();
    }

    private class JsBridge {
        /** The status/navigation bar strip in the menu bar's colour ("rgb(r, g, b)"). */
        @JavascriptInterface
        public void barColor(String css) {
            if (!isFit(pageUrl) || css == null) return;
            java.util.regex.Matcher m = java.util.regex.Pattern
                    .compile("rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)").matcher(css);
            if (!m.find()) return;
            final int c = 0xFF000000 | (Integer.parseInt(m.group(1)) << 16)
                    | (Integer.parseInt(m.group(2)) << 8) | Integer.parseInt(m.group(3));
            runOnUiThread(() -> root.setBackgroundColor(c));
        }

        @JavascriptInterface
        public void call(final int id, final String method, final String argsJson) {
            if (!isFit(pageUrl)) return;              // only FIT's own pages
            bridgeThreads.submit(() -> {
                String js;
                try {
                    js = "__fitReply(" + id + ",true," + callPython(method, argsJson) + ")";
                } catch (Throwable t) {
                    String msg = t.getMessage() == null ? t.toString() : t.getMessage();
                    int cut = msg.lastIndexOf("Error: ");   // Python's message, not the Java wrapper
                    if (cut >= 0) msg = msg.substring(cut + 7);
                    js = "__fitReply(" + id + ",false," + JSONObject.quote(msg) + ")";
                }
                final String f = js;
                runOnUiThread(() -> web.evaluateJavascript(f, null));
            });
        }
    }

    // ------------------------------------------------------------------------------------------
    // Choosing files for the pages (photos, documents, import, restore, transfer)
    // ------------------------------------------------------------------------------------------
    private boolean chooseFiles(ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        fileCallback = callback;
        captureUri = null;
        boolean multiple = params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE;
        List<String> mimes = new ArrayList<>();
        boolean images = false;
        for (String a : params.getAcceptTypes()) {
            for (String t : a.split(",")) {
                t = t.trim();
                if (t.startsWith("image/")) images = true;
                if (t.contains("/")) mimes.add(t);
            }
        }
        Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        // ".fit", ".xlsx" and other extensions are not MIME types: then any file can be chosen
        boolean onlyMime = !mimes.isEmpty() && mimes.size() == countAccept(params);
        if (onlyMime && mimes.size() == 1) {
            pick.setType(mimes.get(0));
        } else if (onlyMime) {
            pick.setType("*/*");
            pick.putExtra(Intent.EXTRA_MIME_TYPES, mimes.toArray(new String[0]));
        } else {
            pick.setType("*/*");
        }
        if (multiple) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        Intent chooser = Intent.createChooser(pick, images ? "Add photos" : "Choose a file");
        if (images) {
            Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            if (camera.resolveActivity(getPackageManager()) != null) {
                host.cleanCaptures(false);
                captureUri = CaptureProvider.newCapture(this);
                camera.putExtra(MediaStore.EXTRA_OUTPUT, captureUri);
                camera.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                camera.setClipData(ClipData.newRawUri("", captureUri));
                chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
            }
        }
        try {
            startActivityForResult(chooser, REQ_FILES);
            return true;
        } catch (Exception e) {
            fileCallback = null;
            host.toast("No app can choose files");
            return false;
        }
    }

    private static int countAccept(WebChromeClient.FileChooserParams params) {
        int n = 0;
        for (String a : params.getAcceptTypes())
            for (String t : a.split(",")) if (!t.trim().isEmpty()) n++;
        return n;
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == REQ_FILES) {
            ValueCallback<Uri[]> cb = fileCallback;
            fileCallback = null;
            if (cb == null) return;
            Uri[] uris = null;
            if (result == RESULT_OK) {
                ClipData c = data == null ? null : data.getClipData();
                if (c != null && c.getItemCount() > 0) {
                    uris = new Uri[c.getItemCount()];
                    for (int i = 0; i < c.getItemCount(); i++) uris[i] = c.getItemAt(i).getUri();
                } else if (data != null && data.getData() != null) {
                    uris = new Uri[]{data.getData()};
                } else if (captureUri != null && CaptureProvider.hasPhoto(this, captureUri)) {
                    uris = new Uri[]{captureUri};          // a photo just taken with the camera
                }
            }
            cb.onReceiveValue(uris);
            return;
        }
        host.onResult(request, result, data);
    }

    // ------------------------------------------------------------------------------------------
    private static final Object STARTUP = new Object();

    /** FIT's code (assets/fit-src.zip) as real files, unpacked again whenever the app is updated.
     *  Called only while holding STARTUP (4.2.1: two starts at once used to undo each other's unpacking). */
    private File unpackSource() throws Exception {
        PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
        File base = new File(getFilesDir(), "fit-src");
        File dir = new File(base, pi.versionName + "-" + pi.lastUpdateTime);
        File done = new File(dir, ".unpacked");
        if (done.exists()) return dir;
        deleteTree(base);
        if (!dir.mkdirs() && !dir.isDirectory()) throw new IOException("Cannot create " + dir);
        String root = dir.getCanonicalPath() + File.separator;
        byte[] buf = new byte[65536];
        try (InputStream in = getAssets().open("fit-src.zip");
             ZipInputStream zip = new ZipInputStream(new BufferedInputStream(in))) {
            ZipEntry e;
            while ((e = zip.getNextEntry()) != null) {
                File f = new File(dir, e.getName());
                if (!f.getCanonicalPath().startsWith(root)) throw new IOException("Bad entry " + e.getName());
                if (e.isDirectory()) { f.mkdirs(); continue; }
                f.getParentFile().mkdirs();
                try (OutputStream out = new FileOutputStream(f)) {
                    int n;
                    while ((n = zip.read(buf)) > 0) out.write(buf, 0, n);
                }
            }
        }
        if (!done.createNewFile()) throw new IOException("Cannot write " + done);
        return dir;
    }

    static void deleteTree(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        f.delete();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        host.cancelAll();
        super.onDestroy();
    }
}
