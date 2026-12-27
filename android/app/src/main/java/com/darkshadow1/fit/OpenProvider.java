package com.darkshadow1.fit;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;

/**
 * Lets a viewer app (PDF viewer, Excel…) read one document FIT opened for it, read-only. The
 * decrypted copy is in FIT's private cache and is deleted after an hour (or at the next start).
 */
public class OpenProvider extends ContentProvider {

    static File dir(Context c) {
        File d = new File(c.getCacheDir(), "open");
        d.mkdirs();
        return d;
    }

    static Uri uriFor(Context c, File f) throws IOException {
        String root = dir(c).getCanonicalPath() + File.separator;
        String p = f.getCanonicalPath();
        if (!p.startsWith(root)) throw new IOException("not an opened document: " + f);
        return new Uri.Builder().scheme("content").authority(c.getPackageName() + ".open")
                .path(p.substring(root.length())).build();
    }

    static void clean(Context c, boolean all) {
        long old = System.currentTimeMillis() - 3600_000L;
        File[] subs = dir(c).listFiles();
        if (subs == null) return;
        for (File s : subs) if (all || s.lastModified() < old) MainActivity.deleteTree(s);
    }

    private File file(Uri u) throws FileNotFoundException {
        try {
            File f = new File(dir(getContext()), u.getPath() == null ? "" : u.getPath());
            String root = dir(getContext()).getCanonicalPath() + File.separator;
            if (!f.getCanonicalPath().startsWith(root) || !f.isFile()) throw new FileNotFoundException(String.valueOf(u));
            return f;
        } catch (IOException e) {
            throw new FileNotFoundException(String.valueOf(u));
        }
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (mode.contains("w")) throw new FileNotFoundException("read only");
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String sel, String[] args, String sort) {
        File f;
        try {
            f = file(uri);
        } catch (FileNotFoundException e) {
            return null;
        }
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override
    public String getType(Uri uri) {
        String name = uri.getLastPathSegment();
        String ext = name == null || !name.contains(".") ? "" : name.substring(name.lastIndexOf('.') + 1).toLowerCase();
        String t = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        return t == null ? "application/octet-stream" : t;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String sel, String[] args) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String sel, String[] args) {
        return 0;
    }
}
