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

/**
 * Lets the camera app write a photo straight into FIT's private cache (not the Gallery), so a
 * photo taken from FIT's "Add photos" never lands in the tablet's photo library or cloud backup.
 * FIT encrypts it when it is saved; the cache copy is deleted after an hour.
 */
public class CaptureProvider extends ContentProvider {

    static File dir(Context c) {
        File d = new File(c.getCacheDir(), "camera");
        d.mkdirs();
        return d;
    }

    static Uri newCapture(Context c) {
        String name = "FIT-photo-" + System.currentTimeMillis() + ".jpg";
        return Uri.parse("content://" + c.getPackageName() + ".capture/" + name);
    }

    static boolean hasPhoto(Context c, Uri u) {
        File f = file(c, u);
        return f != null && f.length() > 0;
    }

    static void clean(Context c, boolean all) {
        File[] files = dir(c).listFiles();
        if (files == null) return;
        long old = System.currentTimeMillis() - 3600_000L;
        for (File f : files) if (all || f.lastModified() < old) f.delete();
    }

    private static File file(Context c, Uri u) {
        String name = u.getLastPathSegment();
        if (name == null || !name.matches("FIT-photo-\\d+\\.jpg")) return null;
        return new File(dir(c), name);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File f = file(getContext(), uri);
        if (f == null) throw new FileNotFoundException(String.valueOf(uri));
        int m = mode.contains("w") ? ParcelFileDescriptor.MODE_WRITE_ONLY | ParcelFileDescriptor.MODE_CREATE
                | ParcelFileDescriptor.MODE_TRUNCATE : ParcelFileDescriptor.MODE_READ_ONLY;
        return ParcelFileDescriptor.open(f, m);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String sel, String[] args, String sort) {
        File f = file(getContext(), uri);
        if (f == null) return null;
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override
    public String getType(Uri uri) {
        return "image/jpeg";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String sel, String[] args) {
        File f = file(getContext(), uri);
        return f != null && f.delete() ? 1 : 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String sel, String[] args) {
        return 0;
    }
}
