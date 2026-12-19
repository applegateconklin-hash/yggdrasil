package com.brokkr.watchtower;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebMessage;
import android.webkit.WebMessagePort;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final int BG = Color.rgb(17, 23, 20);
    private static final int SURFACE = Color.rgb(25, 36, 28);
    private static final int GOLD = Color.rgb(221, 194, 135);
    private static final int TEXT = Color.rgb(238, 237, 224);
    private static final String[] TABS = {"world", "talk", "history", "controls", "manage"};
    private final Button[] nav = new Button[TABS.length];
    private final ScheduledExecutorService storageWorker = Executors.newSingleThreadScheduledExecutor();
    private ScheduledFuture<?> storageCheckpoint;
    private SharedPreferences preferences;
    private volatile ServerOrigin origin;
    private WebView web;
    private WebMessagePort exportPort;
    private ShareExport export;
    private ConnectivityManager connectivity;
    private ConnectivityManager.NetworkCallback monitor;
    private TextView status, detail;
    private LinearLayout notice;
    private Button retry;
    private String clientScript;
    private String section = "world";
    private boolean failed, visible, ready, explicitSection;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        preferences = getSharedPreferences("watchtower", MODE_PRIVATE);
        export = new ShareExport(this);
        clientScript = clientScript();
        makeScreen();
        String address = preferences.getString("server", "");
        if (address.isEmpty()) {
            showNotice("Set your server", "Enter the private HTTPS address used by WATCHTOWER.");
            retry.setText("Set server");
        } else {
            origin = ServerOrigin.parse(address);
            section = preferences.getString("section", "world");
            open(section, false);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0, this::handleBack);
        }
        connectivity = getSystemService(ConnectivityManager.class);
        monitor = new ConnectivityManager.NetworkCallback() {
            @Override public void onAvailable(Network network) { runOnUiThread(MainActivity.this::retryAfterNetwork); }
            @Override public void onLost(Network network) {
                runOnUiThread(() -> {
                    if (visible && connectivity.getActiveNetwork() == null) status.setText("Offline");
                });
            }
        };
        connectivity.registerDefaultNetworkCallback(monitor);
    }

    private String clientScript() {
        try (InputStream input = getAssets().open("watchtower-client.js")) {
            byte[] data = new byte[16384];
            int size = 0;
            for (int count; size < data.length && (count = input.read(data, size, data.length - size)) > 0;) size += count;
            if (size == data.length) throw new IOException("WATCHTOWER client script exceeds the bundled limit.");
            return new String(data, 0, size, StandardCharsets.UTF_8);
        } catch (IOException error) {
            throw new IllegalStateException("Could not load the bundled client.", error);
        }
    }

    private int dp(int value) { return Math.round(getResources().getDisplayMetrics().density * value); }

    private void makeScreen() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                int keyboard = insets.getInsets(WindowInsets.Type.ime()).bottom;
                view.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, keyboard));
            }
            return insets;
        });
        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(dp(12), 0, dp(6), 0);
        top.setBackgroundColor(SURFACE);
        LinearLayout words = new LinearLayout(this);
        words.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText("YGGDRASIL  ·  WATCHTOWER");
        title.setTextColor(GOLD);
        title.setTextSize(14);
        words.addView(title);
        status = new TextView(this);
        status.setTextColor(TEXT);
        status.setTextSize(12);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        words.addView(status);
        top.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        Button settings = button("Server");
        settings.setOnClickListener(view -> configure());
        top.addView(settings, new LinearLayout.LayoutParams(-2, dp(48)));
        root.addView(top);

        FrameLayout middle = new FrameLayout(this);
        web = new WebView(this);
        web.setBackgroundColor(BG);
        configureWeb();
        middle.addView(web, new FrameLayout.LayoutParams(-1, -1));
        notice = new LinearLayout(this);
        notice.setOrientation(LinearLayout.VERTICAL);
        notice.setGravity(Gravity.CENTER);
        notice.setBackgroundColor(BG);
        notice.setPadding(dp(22), dp(10), dp(22), dp(10));
        detail = new TextView(this);
        detail.setTextColor(TEXT);
        detail.setTextSize(16);
        detail.setGravity(Gravity.CENTER);
        detail.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        notice.addView(detail);
        retry = button("Reconnect");
        retry.setOnClickListener(view -> { if (origin == null) configure(); else open(section, true); });
        notice.addView(retry);
        middle.addView(notice, new FrameLayout.LayoutParams(-1, -1));
        root.addView(middle, new LinearLayout.LayoutParams(-1, 0, 1));

        LinearLayout bottom = new LinearLayout(this);
        bottom.setBackgroundColor(SURFACE);
        String[] labels = {"World", "Talk", "History", "Controls", "Manage"};
        for (int i = 0; i < TABS.length; i++) {
            final String tab = TABS[i];
            nav[i] = button(labels[i]);
            nav[i].setOnClickListener(view -> open(tab, true));
            bottom.addView(nav[i], new LinearLayout.LayoutParams(0, dp(52), 1));
        }
        root.addView(bottom);
        setContentView(root);
        root.requestApplyInsets();
    }

    private Button button(String label) {
        Button view = new Button(this, null, android.R.attr.borderlessButtonStyle);
        view.setText(label);
        view.setAllCaps(false);
        view.setTextColor(TEXT);
        view.setPadding(dp(3), 0, dp(3), 0);
        view.setMinWidth(0);
        view.setMinimumWidth(0);
        view.setMinimumHeight(dp(48));
        return view;
    }

    private void configure() {
        EditText field = new EditText(this);
        field.setSingleLine(true);
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        field.setHint("https://host.tailnet.ts.net:8443");
        if (origin != null) field.setText(origin.value);
        FrameLayout frame = new FrameLayout(this);
        frame.setPadding(dp(20), dp(4), dp(20), 0);
        frame.addView(field);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("WATCHTOWER server")
                .setView(frame).setNegativeButton("Cancel", null).setPositiveButton("Connect", null).create();
        dialog.setOnShowListener(view -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(button -> {
            try {
                ServerOrigin next = ServerOrigin.parse(field.getText().toString());
                if (origin != null && !origin.value.equals(next.value)) {
                    web.stopLoading();
                    disconnectExport();
                    web.clearHistory();
                }
                origin = next;
                preferences.edit().putString("server", origin.value).apply();
                ((InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE))
                        .hideSoftInputFromWindow(field.getWindowToken(), 0);
                dialog.dismiss();
                failed = true;
                open(section, true);
            } catch (IllegalArgumentException error) {
                field.setError(error.getMessage());
            }
        }));
        dialog.show();
    }

    private void open(String tab, boolean fromButton) {
        if (origin == null) { configure(); return; }
        if (web == null) return;
        section = tab;
        explicitSection = fromButton;
        preferences.edit().putString("section", tab).apply();
        for (int i = 0; i < TABS.length; i++) {
            boolean selected = tab.equals(TABS[i]);
            nav[i].setSelected(selected);
            nav[i].setTextColor(selected ? GOLD : TEXT);
        }
        String url = origin.value + (tab.equals("manage") ? "/watchtower/" : tab.equals("controls") ? "/world-controls/" : "/");
        if (ready && !failed && url.equals(web.getUrl())) jump();
        else {
            failed = false;
            ready = false;
            showNotice("Connecting", "Connecting over your private Tailscale link…");
            if (url.equals(web.getUrl())) web.reload();
            else web.loadUrl(url);
        }
    }

    private void showNotice(String label, String description) {
        status.setText(label);
        detail.setText(description);
        retry.setVisibility(label.equals("Connecting") ? View.GONE : View.VISIBLE);
        retry.setText(origin == null ? "Set server" : "Reconnect");
        notice.setVisibility(View.VISIBLE);
    }

    private void failure(String label, String description) {
        failed = true;
        ready = false;
        disconnectExport();
        showNotice(label, description);
    }

    private void retryAfterNetwork() {
        if (!visible || origin == null || notice.getVisibility() != View.VISIBLE) return;
        if (failed && !status.getText().toString().equals("Certificate rejected")) open(section, false);
    }

    private void configureWeb() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setSafeBrowsingEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onReceivedTitle(WebView view, String title) {
                if ("WATCHTOWER disconnected".equals(title)) showCachedOfflinePage();
            }


            @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture, Message message) {
                return false;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (origin != null && origin.allows(request.getUrl().toString())) return false;
                if (request.isForMainFrame())
                    Toast.makeText(MainActivity.this, "WATCHTOWER only opens the configured server.", Toast.LENGTH_SHORT).show();
                return true;
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                ServerOrigin allowed = origin;
                if (allowed != null && allowed.allows(request.getUrl().toString())) return null;
                return new WebResourceResponse("text/plain", "UTF-8", new ByteArrayInputStream(new byte[0]));
            }

            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                super.onPageStarted(view, url, icon);
                if (origin == null || !origin.allows(url)) { view.stopLoading(); return; }
                ready = false;
                failed = false;
                disconnectExport();
                section = Uri.parse(url).getPath().startsWith("/watchtower") ? "manage" :
                        Uri.parse(url).getPath().startsWith("/world-controls") ? "controls" :
                        (section.equals("controls") || section.equals("manage")) ? "world" : section;
                preferences.edit().putString("section", section).apply();
            }

            @Override public void onPageFinished(WebView view, String url) {
                if (origin == null || !origin.allows(url) || !url.equals(view.getUrl())) return;
                if ("WATCHTOWER disconnected".equals(view.getTitle())) {
                    showCachedOfflinePage();
                    return;
                }
                if (failed) return;
                ready = true;
                status.setText(section.equals("manage") ? "Management connected" : section.equals("controls") ? "Host controls connected" : "Private connection");
                notice.setVisibility(View.GONE);
                for (int i = 0; i < TABS.length; i++) {
                    nav[i].setSelected(section.equals(TABS[i]));
                    nav[i].setTextColor(section.equals(TABS[i]) ? GOLD : TEXT);
                }
                if (!section.equals("controls") && !section.equals("manage")) setupChannel(view, url);
            }

            @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError reason) {
                handler.cancel();
                failure("Certificate rejected", "WATCHTOWER requires a valid HTTPS certificate for this Tailscale address.");
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (!request.isForMainFrame()) return;
                if (!section.equals("controls") && !section.equals("manage") && (response.getStatusCode() == 502 || response.getStatusCode() == 503))
                    failure("World unavailable", "The simulation may be stopped. Open Controls to check the Windows host.");
                else failure("Server unavailable", "Check the Windows host, WATCHTOWER route and Tailscale connection.");
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (!request.isForMainFrame()) return;
                if (error.getErrorCode() == ERROR_FAILED_SSL_HANDSHAKE || status.getText().equals("Certificate rejected"))
                    failure("Certificate rejected", "Check that this is the current private HTTPS address.");
                else failure("Offline", "Connect Tailscale, then reconnect to WATCHTOWER.");
            }
        });
    }

    private void showCachedOfflinePage() {
        failure("Offline", "Reconnect Tailscale or check the Windows host, then tap Reconnect.");
    }

    private void setupChannel(WebView view, String url) {
        String nonce = "watchtower-export-v1:" + UUID.randomUUID();
        view.evaluateJavascript(clientScript + "(" + JSONObject.quote(nonce) + ")", result -> {
            if (!ready || !url.equals(view.getUrl()) || origin == null || !origin.allows(url)) return;
            disconnectExport();
            WebMessagePort[] ports = view.createWebMessageChannel();
            exportPort = ports[0];
            ports[0].setWebMessageCallback(new WebMessagePort.WebMessageCallback() {
                @Override public void onMessage(WebMessagePort port, WebMessage message) {
                    if (port == exportPort && ready && origin != null && origin.allows(web.getUrl()))
                        export.receive(message.getData());
                }
            });
            view.postWebMessage(new WebMessage(nonce, new WebMessagePort[]{ports[1]}),
                    Uri.parse(origin.value));
            if (explicitSection || !section.equals("world")) jump();
        });
    }

    private void jump() {
        if (section.equals("controls") || section.equals("manage")) return;
        web.evaluateJavascript("window.__watchtowerAndroid?.('" + section + "')", null);
    }

    private void disconnectExport() {
        if (exportPort != null) exportPort.close();
        exportPort = null;
        export.cancel();
    }

    private void handleBack() {
        if (origin == null || !ready) { if (section.equals("world")) finish(); else open("world", true); return; }
        web.evaluateJavascript("(() => {const d=document.querySelector('dialog#reader[open]'); if(!d)return false; d.close();return true;})()",
                result -> { if (!"true".equals(result)) { if (section.equals("world")) finish(); else open("world", true); } });
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { handleBack(); }

    @Override public void onResume() {
        super.onResume();
        visible = true;
        if (web != null) web.onResume();
        // Keep WebView's persistent store current without blocking Android's main thread.
        storageCheckpoint = storageWorker.scheduleWithFixedDelay(
                () -> CookieManager.getInstance().flush(), 0, 2, TimeUnit.SECONDS);
        retryAfterNetwork();
    }

    @Override public void onPause() {
        visible = false;
        if (web != null) web.onPause();
        if (storageCheckpoint != null) storageCheckpoint.cancel(false);
        storageWorker.execute(() -> CookieManager.getInstance().flush());
        super.onPause();
    }

    @Override public void onDestroy() {
        if (connectivity != null && monitor != null) connectivity.unregisterNetworkCallback(monitor);
        disconnectExport();
        storageWorker.shutdown();
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
