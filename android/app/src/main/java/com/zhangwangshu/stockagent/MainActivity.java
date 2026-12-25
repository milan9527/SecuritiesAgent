package com.zhangwangshu.stockagent;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONObject;

import java.io.OutputStream;
import java.util.Set;

/** 线上网站的 WebView 外壳: 功能随网站更新; 原生部分只负责文件选择/保存、外链和断网重试。 */
public class MainActivity extends Activity {
    static final String HOST = "stockagent.zhangwangshu.com";
    static final String ORIGIN = "https://" + HOST;
    private static final int PICK_FILES = 1;
    private static final int SAVE_FILE = 2;

    WebView web;
    private View error;
    private boolean loadFailed;
    private ValueCallback<Uri[]> fileCallback;
    private byte[] pendingSave;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.main);
        error = findViewById(R.id.error);
        web = findViewById(R.id.web);
        findViewById(R.id.retry).setOnClickListener(v -> web.reload());
        applyInsets(findViewById(R.id.root));

        web.setBackgroundColor(Color.TRANSPARENT);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setUserAgentString(s.getUserAgentString() + " StockAgentApp/" + BuildConfig.VERSION_NAME);
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        // 网页下载的是 blob:, WebView 无法直接保存; 只允许本站主页面通过此通道交给系统保存
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "StockAgentNative", Set.of(ORIGIN),
                    (view, message, origin, mainFrame, reply) -> {
                        if (mainFrame) requestSave(message.getData());
                    });
        }
        if (state == null || web.restoreState(state) == null) web.loadUrl(ORIGIN + "/");
    }

    /** Android 15 起强制全面屏: 为状态栏/导航栏/刘海/键盘留出空间。 */
    private void applyInsets(View root) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return; // 旧版由 adjustResize 处理
        getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars()
                    | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsets.CONSUMED;
        });
    }

    static boolean isInternal(Uri uri) {
        return "https".equals(uri.getScheme()) && HOST.equals(uri.getHost())
                && (uri.getPath() == null || !uri.getPath().endsWith(".apk"));
    }

    private void openExternal(Uri uri) {
        String scheme = uri.getScheme();
        if (!"https".equals(scheme) && !"http".equals(scheme) && !"mailto".equals(scheme)) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException e) {
            toast(R.string.no_app);
        }
    }

    private void requestSave(String json) {
        try {
            JSONObject o = new JSONObject(json);
            pendingSave = Base64.decode(o.getString("base64"), Base64.DEFAULT);
            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/octet-stream")
                    .putExtra(Intent.EXTRA_TITLE, o.getString("name")), SAVE_FILE);
        } catch (Exception e) {
            pendingSave = null;
            toast(R.string.save_failed);
        }
    }

    private void writeSave(Uri target) {
        byte[] data = pendingSave;
        pendingSave = null;
        if (data == null) {
            toast(R.string.save_failed);
            return;
        }
        new Thread(() -> {
            int result = R.string.saved;
            try (OutputStream out = getContentResolver().openOutputStream(target)) {
                out.write(data);
            } catch (Exception e) {
                result = R.string.save_failed;
            }
            int text = result;
            runOnUiThread(() -> toast(text));
        }).start();
    }

    private void toast(int text) {
        Toast.makeText(this, text, Toast.LENGTH_SHORT).show();
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK_FILES && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCallback = null;
        } else if (request == SAVE_FILE) {
            if (result == RESULT_OK && data != null && data.getData() != null) writeSave(data.getData());
            else pendingSave = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (error.getVisibility() != View.VISIBLE && web.canGoBack()) web.goBack();
        else moveTaskToBack(true);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (!request.isForMainFrame() || isInternal(request.getUrl())) return false;
            openExternal(request.getUrl());
            return true;
        }

        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
            loadFailed = false;
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError e) {
            if (!request.isForMainFrame()) return;
            loadFailed = true;
            error.setVisibility(View.VISIBLE);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (!loadFailed) error.setVisibility(View.GONE);
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            recreate(); // 系统回收网页进程时重建页面, 避免应用崩溃
            return true;
        }
    }

    private class Chrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = callback;
            // 网页的 accept 多为扩展名 (.md/.zip), 系统选择器不识别, 统一允许全部类型
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
            try {
                startActivityForResult(intent, PICK_FILES);
                return true;
            } catch (ActivityNotFoundException e) {
                fileCallback = null;
                return false;
            }
        }
    }
}
