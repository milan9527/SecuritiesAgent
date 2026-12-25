package com.zhangwangshu.stockagent;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.view.View;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.After;
import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;

/** 在真机上打开线上登录页验证 (不登录, 不写入业务数据)。 */
@RunWith(AndroidJUnit4.class)
public class MainActivityTest {
    private final Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
    private MainActivity activity;

    @Before
    public void launch() throws Exception {
        Context context = instrumentation.getTargetContext();
        activity = (MainActivity) instrumentation.startActivitySync(
                new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        waitFor("!!document.querySelector('input[type=password]')");
    }

    @After
    public void finish() {
        if (activity != null) instrumentation.runOnMainSync(activity::finish);
    }

    private String js(String code) throws Exception {
        BlockingQueue<String> result = new ArrayBlockingQueue<>(1);
        instrumentation.runOnMainSync(() -> activity.web.evaluateJavascript(code, result::add));
        return result.poll(15, TimeUnit.SECONDS);
    }

    private void waitFor(String condition) throws Exception {
        long end = SystemClock.uptimeMillis() + 45_000;
        String last = null;
        while (SystemClock.uptimeMillis() < end) {
            last = js(condition);
            if ("true".equals(last)) return;
            SystemClock.sleep(500);
        }
        throw new AssertionError(condition + " -> " + last + " @ " + js("location.href"));
    }

    @Test
    public void loginPageLoads() throws Exception {
        assertEquals("true", js("navigator.userAgent.includes('StockAgentApp/')"));
        assertEquals("true", js("document.documentElement.scrollWidth <= innerWidth + 1"));
        assertEquals("\"object\"", js("typeof StockAgentNative"));
        instrumentation.runOnMainSync(() ->
                assertEquals(View.GONE, activity.findViewById(R.id.error).getVisibility()));
        // 页面确实绘制出内容 (不是空白屏)
        SystemClock.sleep(1500);
        Bitmap shot = instrumentation.getUiAutomation().takeScreenshot();
        Set<Integer> colors = new HashSet<>();
        for (int y = 0; y < shot.getHeight(); y += 20)
            for (int x = 0; x < shot.getWidth(); x += 20) colors.add(shot.getPixel(x, y));
        assertTrue("colors: " + colors.size(), colors.size() > 5);
    }

    @Test
    public void savesFileThroughSystemPicker() throws Exception {
        Assume.assumeTrue(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q);
        ContentValues values = new ContentValues();
        values.put(MediaStore.Downloads.DISPLAY_NAME, "stockagent-test-" + System.nanoTime() + ".txt");
        Uri target = activity.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
        String[] title = new String[1];
        Instrumentation.ActivityMonitor picker = new Instrumentation.ActivityMonitor() {
            @Override
            public Instrumentation.ActivityResult onStartActivity(Intent intent) {
                if (!Intent.ACTION_CREATE_DOCUMENT.equals(intent.getAction())) return null;
                title[0] = intent.getStringExtra(Intent.EXTRA_TITLE);
                return new Instrumentation.ActivityResult(Activity.RESULT_OK, new Intent().setData(target));
            }
        };
        instrumentation.addMonitor(picker);
        try {
            js("StockAgentNative.postMessage(JSON.stringify({name:'报告.md',base64:btoa('hello')}))");
            String content = "";
            for (int i = 0; i < 40 && !"hello".equals(content); i++) {
                SystemClock.sleep(250);
                try (InputStream in = activity.getContentResolver().openInputStream(target)) {
                    ByteArrayOutputStream out = new ByteArrayOutputStream();
                    byte[] buffer = new byte[1024];
                    for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
                    content = out.toString("UTF-8");
                } catch (IOException ignored) {
                    // 文件尚未写入
                }
            }
            assertEquals("报告.md", title[0]);
            assertEquals("hello", content);
        } finally {
            instrumentation.removeMonitor(picker);
            activity.getContentResolver().delete(target, null, null);
        }
    }

    @Test
    public void externalLinksLeaveTheApp() throws Exception {
        BlockingQueue<Uri> opened = new ArrayBlockingQueue<>(1);
        Instrumentation.ActivityMonitor browser = new Instrumentation.ActivityMonitor() {
            @Override
            public Instrumentation.ActivityResult onStartActivity(Intent intent) {
                if (!Intent.ACTION_VIEW.equals(intent.getAction())) return null;
                opened.add(intent.getData());
                return new Instrumentation.ActivityResult(Activity.RESULT_OK, null);
            }
        };
        instrumentation.addMonitor(browser);
        try {
            js("location.href = 'https://gu.qq.com/sh600519/gp'");
            assertEquals(Uri.parse("https://gu.qq.com/sh600519/gp"), opened.poll(10, TimeUnit.SECONDS));
            assertEquals("\"" + MainActivity.HOST + "\"", js("location.host"));
        } finally {
            instrumentation.removeMonitor(browser);
        }
    }

    @Test
    public void onlyOwnHttpsOriginIsInternal() {
        assertTrue(MainActivity.isInternal(Uri.parse(MainActivity.ORIGIN + "/chat")));
        assertFalse(MainActivity.isInternal(Uri.parse("http://" + MainActivity.HOST + "/")));
        assertFalse(MainActivity.isInternal(Uri.parse("https://" + MainActivity.HOST + ".evil.com/")));
        assertFalse(MainActivity.isInternal(Uri.parse(MainActivity.ORIGIN + "/android/stockagent.apk")));
    }
}
