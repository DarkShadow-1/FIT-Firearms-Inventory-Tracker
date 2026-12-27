package com.darkshadow1.fit;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import android.util.Log;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.File;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/**
 * What fit_android.py asks of Android: Save and Folder dialogs (the system file picker), opening
 * the chosen files, printing, making PDFs, the Keystore. Dialog methods block the calling (Python)
 * thread until the user has chosen – they are never called on the main thread.
 */
public class Host {
    private static final String TAG = "FIT";
    private final MainActivity act;
    private final AtomicInteger nextRequest = new AtomicInteger(9100);
    private final Map<Integer, CompletableFuture<Intent>> waiting = new HashMap<>();
    private final List<WebView> printing = new ArrayList<>();   // kept alive while Android prints

    Host(MainActivity act) {
        this.act = act;
    }

    // ---- dialogs ------------------------------------------------------------------------------
    private Intent ask(Intent intent) throws Exception {
        int req = nextRequest.incrementAndGet();
        CompletableFuture<Intent> f = new CompletableFuture<>();
        synchronized (waiting) { waiting.put(req, f); }
        act.runOnUiThread(() -> {
            try {
                act.startActivityForResult(intent, req);
            } catch (ActivityNotFoundException e) {
                f.completeExceptionally(new RuntimeException("No app on this tablet can do that"));
            }
        });
        return f.get();                 // null when the user cancels
    }

    void onResult(int request, int result, Intent data) {
        CompletableFuture<Intent> f;
        synchronized (waiting) { f = waiting.remove(request); }
        if (f != null) f.complete(result == android.app.Activity.RESULT_OK ? (data == null ? new Intent() : data) : null);
    }

    void cancelAll() {
        synchronized (waiting) {
            for (CompletableFuture<Intent> f : waiting.values()) f.complete(null);
            waiting.clear();
        }
    }

    /** Save dialog: returns the chosen file's content:// URI, or null if cancelled. */
    public String pickSave(String filename, String mime) throws Exception {
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType(mime);
        i.putExtra(Intent.EXTRA_TITLE, filename);
        Intent r = ask(i);
        return r == null || r.getData() == null ? null : r.getData().toString();
    }

    /** Folder dialog: returns the chosen folder (a document tree URI), or null. */
    public String pickTree() throws Exception {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        Intent r = ask(i);
        return r == null || r.getData() == null ? null : r.getData().toString();
    }

    /** A new file in a chosen folder; returns its URI. */
    public String createInTree(String tree, String name, String mime) throws Exception {
        Uri t = Uri.parse(tree);
        Uri dir = DocumentsContract.buildDocumentUriUsingTree(t, DocumentsContract.getTreeDocumentId(t));
        Uri doc = DocumentsContract.createDocument(act.getContentResolver(), dir, mime, name);
        if (doc == null) throw new RuntimeException("Could not create " + name);
        return doc.toString();
    }

    /** An open file descriptor for a chosen file ("w": write, "r": read); Python closes it. */
    public int openFd(String uri, String mode) throws Exception {
        ParcelFileDescriptor pfd = act.getContentResolver().openFileDescriptor(Uri.parse(uri),
                "w".equals(mode) ? "wt" : mode);
        if (pfd == null) throw new RuntimeException("Could not open the file");
        return pfd.detachFd();
    }

    public String displayName(String uri) {
        try (Cursor c = act.getContentResolver().query(Uri.parse(uri),
                new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) return c.getString(0);
        } catch (Exception ignored) {
        }
        String p = Uri.parse(uri).getLastPathSegment();
        return p == null ? uri : p;
    }

    /** A folder's name for messages, e.g. "Documents/FIT Datasheets". */
    public String treeLabel(String tree) {
        String id = DocumentsContract.getTreeDocumentId(Uri.parse(tree));
        int colon = id.indexOf(':');
        return colon >= 0 ? id.substring(colon + 1) : id;
    }

    /** A chosen folder as a real path FIT can write to: only inside Documents or Download on
     *  the tablet's own storage (where Android lets apps write files directly). */
    public String treeToPath(String tree) {
        Uri t = Uri.parse(tree);
        if (!"com.android.externalstorage.documents".equals(t.getAuthority())) return null;
        String id = DocumentsContract.getTreeDocumentId(t);
        if (!id.startsWith("primary:")) return null;
        String rel = id.substring("primary:".length());
        String top = rel.split("/")[0];
        if (!top.equals(Environment.DIRECTORY_DOCUMENTS) && !top.equals(Environment.DIRECTORY_DOWNLOADS)) return null;
        return new File(Environment.getExternalStorageDirectory(), rel).getPath();
    }

    /** Show a folder on the tablet's storage in the Files app. */
    public boolean openFolder(String path) {
        String root = Environment.getExternalStorageDirectory().getPath() + "/";
        if (!path.startsWith(root)) return false;
        Uri u = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents",
                "primary:" + path.substring(root.length()));
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(u, DocumentsContract.Document.MIME_TYPE_DIR);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            act.startActivity(i);
            return true;
        } catch (ActivityNotFoundException e) {
            toast("Open the Files app and look in " + path.substring(root.length()));
            return false;
        }
    }

    /** Tell Android's media index about new (or removed) files in shared storage, so they show up
     *  in every Files app and on a computer connected by USB. */
    public void scanFiles(String[] paths) {
        android.media.MediaScannerConnection.scanFile(act, paths, null, null);
    }

    /** Show a document in a viewer app. False if no app on the tablet can open this kind of file. */
    public boolean openFile(String path, String mime) {
        try {
            Uri u = OpenProvider.uriFor(act, new File(path));
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(u, mime == null || mime.isEmpty() ? "application/octet-stream" : mime);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            if (i.resolveActivity(act.getPackageManager()) == null) return false;
            act.startActivity(i);
            return true;
        } catch (Exception e) {
            Log.w(TAG, "open " + path + ": " + e);
            return false;
        }
    }

    /** Admin → Updates → Install now: open Android's own install screen for the downloaded update (the
     *  .apk is in FIT's private cache, shared through OpenProvider). Android asks the first time whether FIT
     *  may install apps, then shows "Update". */
    public boolean installApk(String path) {
        try {
            Uri u = OpenProvider.uriFor(act, new File(path));
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(u, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(i);
            return true;
        } catch (Exception e) {
            Log.w(TAG, "install " + path + ": " + e);
            return false;
        }
    }

    /** Open a web link (the update's .apk on GitHub) in the web browser, which downloads it. */
    public boolean openUrl(String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addCategory(Intent.CATEGORY_BROWSABLE);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(i);
            return true;
        } catch (Exception e) {
            Log.w(TAG, "open url " + url + ": " + e);
            return false;
        }
    }

    public String openDir() {
        OpenProvider.clean(act, false);
        return OpenProvider.dir(act).getPath();
    }

    public void toast(String text) {
        act.runOnUiThread(() -> Toast.makeText(act, text, Toast.LENGTH_LONG).show());
    }

    public void quit() {
        act.runOnUiThread(act::finishAndRemoveTask);
    }

    // ---- printing -----------------------------------------------------------------------------
    /** Android's print dialog for one of FIT's print pages (any printer, or Save as PDF).
     *  The page is laid out behind FIT's screen (a view outside the window never finishes). */
    public void printUrl(String url, String jobName) {
        act.runOnUiThread(() -> {
            WebView w = new WebView(act);
            w.getSettings().setJavaScriptEnabled(true);
            w.setWebViewClient(new WebViewClient() {
                boolean done;

                @Override
                public void onPageFinished(WebView view, String u) {
                    if (done) return;
                    done = true;
                    Log.i(TAG, "print: page loaded");
                    view.postDelayed(() -> {
                        try {
                            PrintManager pm = (PrintManager) act.getSystemService(android.content.Context.PRINT_SERVICE);
                            String name = jobName == null || jobName.isEmpty() ? "FIT" : jobName.replaceAll("\\.pdf$", "");
                            PrintDocumentAdapter a = view.createPrintDocumentAdapter(name);
                            pm.print(name, a, new PrintAttributes.Builder()
                                    .setMediaSize(PrintAttributes.MediaSize.NA_LETTER).build());
                            Log.i(TAG, "print: dialog opened");
                        } catch (Throwable t) {
                            Log.e(TAG, "print failed", t);
                            toast("Could not print: " + t.getMessage());
                        }
                    }, 400);       // let the photos finish drawing
                }
            });
            synchronized (printing) {
                printing.add(w);
                while (printing.size() > 2) {
                    WebView old = printing.remove(0);
                    act.root.removeView(old);
                    old.destroy();
                }
            }
            act.root.addView(w, 0, new android.widget.FrameLayout.LayoutParams(816, 1056));
            w.loadUrl(url);
        });
    }

    /** FIT's PDF engine on Android: print an HTML file to a PDF file (blocks until done).
     *  The page is laid out in a web view behind FIT's own screen (a view outside the window
     *  never finishes laying out). */
    public void makePdf(String htmlPath, String pdfPath, boolean landscape) throws Exception {
        CountDownLatch done = new CountDownLatch(1);
        AtomicReference<String> error = new AtomicReference<>();
        AtomicReference<WebView> view = new AtomicReference<>();
        final long t0 = System.currentTimeMillis();
        act.runOnUiThread(() -> {
            try {
                WebView w = new WebView(act);
                view.set(w);
                w.getSettings().setAllowFileAccess(true);       // the page and its photos (temporary files)
                w.getSettings().setJavaScriptEnabled(false);
                w.setWebViewClient(new WebViewClient() {
                    boolean started;

                    @Override
                    public void onPageFinished(WebView v, String u) {
                        if (started) return;
                        started = true;
                        Log.i(TAG, "PDF: page loaded in " + (System.currentTimeMillis() - t0) + " ms");
                        v.postDelayed(() -> {
                            try {
                                PrintAttributes.MediaSize size = PrintAttributes.MediaSize.NA_LETTER;
                                PrintAttributes attrs = new PrintAttributes.Builder()
                                        .setMediaSize(landscape ? size.asLandscape() : size.asPortrait())
                                        .setResolution(new PrintAttributes.Resolution("pdf", "pdf", 600, 600))
                                        .setMinMargins(PrintAttributes.Margins.NO_MARGINS)
                                        .setColorMode(PrintAttributes.COLOR_MODE_COLOR)
                                        .build();
                                android.print.FitPdfWriter.write(v.createPrintDocumentAdapter("FIT"), attrs,
                                        new File(pdfPath), (err) -> {
                                            Log.i(TAG, "PDF: " + (err == null ? "written" : err) + " after "
                                                    + (System.currentTimeMillis() - t0) + " ms");
                                            if (err != null) error.set(err);
                                            done.countDown();
                                        });
                            } catch (Throwable t) {
                                Log.e(TAG, "PDF failed", t);
                                error.set(String.valueOf(t));
                                done.countDown();
                            }
                        }, 300);
                    }
                });
                int wpx = landscape ? 1056 : 816, hpx = landscape ? 816 : 1056;   // the page at 96 dpi
                act.root.addView(w, 0, new android.widget.FrameLayout.LayoutParams(wpx, hpx));
                w.loadUrl(Uri.fromFile(new File(htmlPath)).toString());
            } catch (Throwable t) {
                Log.e(TAG, "PDF failed", t);
                error.set(String.valueOf(t));
                done.countDown();
            }
        });
        boolean finished = done.await(90, TimeUnit.SECONDS);
        act.runOnUiThread(() -> {
            WebView w = view.get();
            if (w != null) { act.root.removeView(w); w.destroy(); }
        });
        if (!finished) throw new RuntimeException("Making the PDF took too long");
        if (error.get() != null) throw new RuntimeException("Making the PDF failed: " + error.get());
    }

    // ---- Keystore -----------------------------------------------------------------------------
    public String seal(String text) throws Exception {
        return SecretBox.seal(text);
    }

    public String open(String sealed) throws Exception {
        return SecretBox.open(sealed);
    }

    // ---- camera photos ------------------------------------------------------------------------
    void cleanCaptures(boolean all) {
        CaptureProvider.clean(act, all);
    }

    public String cacheDir() {
        return act.getCacheDir().getPath();
    }
}
