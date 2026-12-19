package com.brokkr.watchtower;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;
import java.util.List;

public final class ExportProvider extends ContentProvider {
    static final String AUTHORITY = "com.brokkr.watchtower.exports";
    static final String ACTIONS = "yggdrasil-actions.csv";
    static final String DIAGNOSTICS = "yggdrasil-decision-diagnostics.jsonl";

    static boolean allowed(String name) {
        return ACTIONS.equals(name) || DIAGNOSTICS.equals(name);
    }

    private File find(Uri uri) {
        List<String> parts = uri.getPathSegments();
        if (parts.size() != 2 || !parts.get(0).matches("[0-9a-f-]{36}") || !allowed(parts.get(1))) return null;
        File file = new File(new File(new File(getContext().getCacheDir(), "exports"), parts.get(0)), parts.get(1));
        return file.isFile() ? file : null;
    }

    @Override public boolean onCreate() { return true; }

    @Override public String getType(Uri uri) {
        File file = find(uri);
        return file == null ? null : file.getName().endsWith(".csv") ? "text/csv" : "application/x-ndjson";
    }

    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) {
        File file = find(uri);
        if (file == null) return null;
        String[] columns = projection == null ? new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE} : projection;
        MatrixCursor cursor = new MatrixCursor(columns);
        MatrixCursor.RowBuilder row = cursor.newRow();
        for (String column : columns) {
            row.add(column.equals(OpenableColumns.DISPLAY_NAME) ? file.getName() :
                    column.equals(OpenableColumns.SIZE) ? file.length() : null);
        }
        return cursor;
    }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File file = find(uri);
        if (!"r".equals(mode) || file == null) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] args) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String selection, String[] args) { throw new UnsupportedOperationException(); }
}
