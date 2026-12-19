package com.brokkr.watchtower;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.UUID;
import org.json.JSONException;
import org.json.JSONObject;

final class ShareExport {
    private static final int LIMIT = 16 * 1024 * 1024;
    private final Activity activity;
    private FileOutputStream output;
    private File file;
    private int remaining;

    ShareExport(Activity activity) {
        this.activity = activity;
        File root = new File(activity.getCacheDir(), "exports");
        File[] folders = root.listFiles();
        if (folders != null) for (File folder : folders) {
            if (System.currentTimeMillis() - folder.lastModified() < 86400000) continue;
            File[] entries = folder.listFiles();
            if (entries != null) for (File entry : entries) entry.delete();
            folder.delete();
        }
    }

    void receive(String message) {
        if (message == null || message.length() > 50000) {
            cancel();
            return;
        }
        try {
            JSONObject data = new JSONObject(message);
            if (data.has("start")) start(data.getString("start"), data.getInt("size"));
            else if (data.has("chunk") && output != null) append(data.getString("chunk"));
            else if (data.optBoolean("done") && output != null && remaining == 0) share();
            else if (data.has("state")) {
                String status = data.getString("state");
                if (status.length() <= 110) Toast.makeText(activity, status, Toast.LENGTH_SHORT).show();
            } else cancel();
        } catch (IOException | JSONException | IllegalArgumentException error) {
            cancel();
            Toast.makeText(activity, "Could not prepare the export.", Toast.LENGTH_SHORT).show();
        }
    }

    private void start(String name, int size) throws IOException {
        cancel();
        if (!ExportProvider.allowed(name) || size <= 0 || size > LIMIT) throw new IOException();
        File directory = new File(new File(activity.getCacheDir(), "exports"), UUID.randomUUID().toString());
        if (!directory.mkdirs()) throw new IOException();
        file = new File(directory, name);
        output = new FileOutputStream(file);
        remaining = size;
    }

    private void append(String part) throws IOException {
        byte[] bytes = Base64.decode(part, Base64.NO_WRAP);
        if (bytes.length == 0 || bytes.length > 32768 || bytes.length > remaining) throw new IOException();
        output.write(bytes);
        remaining -= bytes.length;
    }

    private void share() throws IOException {
        output.close();
        output = null;
        Uri content = new Uri.Builder().scheme("content").authority(ExportProvider.AUTHORITY)
                .appendPath(file.getParentFile().getName()).appendPath(file.getName()).build();
        Intent intent = new Intent(Intent.ACTION_SEND)
                .setType(file.getName().endsWith(".csv") ? "text/csv" : "application/x-ndjson")
                .putExtra(Intent.EXTRA_STREAM, content).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        intent.setClipData(ClipData.newUri(activity.getContentResolver(), file.getName(), content));
        file = null;
        activity.startActivity(Intent.createChooser(intent, "Share WATCHTOWER export"));
    }

    void cancel() {
        if (output != null) try { output.close(); } catch (IOException ignored) { }
        output = null;
        if (file != null) {
            file.delete();
            file.getParentFile().delete();
            file = null;
        }
        remaining = 0;
    }
}
