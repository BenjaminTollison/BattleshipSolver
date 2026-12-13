package io.github.benjamintollison.battleshipsolver;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Insets;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.window.OnBackInvokedDispatcher;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Shows dashboard.html in a WebView and answers its API calls with the bundled Python solver. */
public class MainActivity extends Activity {
    /** Never fetched: it only gives the page a stable origin, so localStorage persists. */
    private static final String ORIGIN = "https://battleship-solver.invalid/";

    private final ExecutorService solver = Executors.newSingleThreadExecutor();
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.background));
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return true;   // the app is a single local page
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setMessage(message)
                        .setPositiveButton(android.R.string.ok, (d, w) -> result.confirm())
                        .setNegativeButton(android.R.string.cancel, (d, w) -> result.cancel())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "AndroidSolver");

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.background));
        root.addView(web);
        if (Build.VERSION.SDK_INT >= 30) {
            // Recent Android draws apps behind the system bars; keep clear of them.
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets i = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        setContentView(root);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        web.loadDataWithBaseURL(ORIGIN, readDashboard(), "text/html", "utf-8", null);
    }

    /** Android 12 and older; newer versions use the callback registered in onCreate. */
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        goBack();
    }

    /** Closes an open sidebar, or leaves the app when there is none. */
    private void goBack() {
        web.evaluateJavascript("closeDrawers()", closed -> {
            if (!"true".equals(closed)) moveTaskToBack(true);
        });
    }

    @Override
    protected void onDestroy() {
        solver.shutdownNow();
        ((FrameLayout) web.getParent()).removeView(web);
        web.destroy();
        web = null;
        super.onDestroy();
    }

    private String readDashboard() {
        try (InputStream in = getAssets().open("dashboard.html")) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            return out.toString("UTF-8");
        } catch (IOException e) {
            throw new IllegalStateException("dashboard.html is missing from the app", e);
        }
    }

    private String solve(String path, String body) {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(getApplicationContext()));
            Python.getInstance().getModule("bridge").callAttr("start", getFilesDir().getPath());
        }
        return Python.getInstance().getModule("bridge").callAttr("handle", path, body).toString();
    }

    private final class Bridge {
        /** Called from the page; the answer arrives later through window.solverReply(id, text). */
        @JavascriptInterface
        public void call(int id, String path, String body) {
            runOnUiThread(() -> {
                if (web == null) return;
                solver.execute(() -> {
                    String reply = solve(path, body);
                    runOnUiThread(() -> {
                        if (web != null) {
                            web.evaluateJavascript("window.solverReply(" + id + ","
                                    + JSONObject.quote(reply) + ")", null);
                        }
                    });
                });
            });
        }
    }
}
