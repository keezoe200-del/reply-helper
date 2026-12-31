package app.replyhelper;

import android.accessibilityservice.AccessibilityService;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.view.Display;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** Floating button: one tap = one screenshot. Nothing is captured otherwise, and nothing is ever sent for you. */
public class ReplyService extends AccessibilityService {
    private static final String[] STYLES = {"Sweet", "Flirty", "Playful", "Confident", "Casual"};
    private static ReplyService running;
    private static final String FACE = "\uD83D\uDCAC"; // speech balloon emoji
    private final Handler main = new Handler(Looper.getMainLooper());
    private WindowManager windows;
    private Button bubble;
    private View panel;
    private byte[] shot;
    private boolean busy;

    @Override
    protected void onServiceConnected() {
        windows = getSystemService(WindowManager.class);
        bubble = new Button(this);
        bubble.setText(FACE);
        bubble.setTextSize(26);
        WindowManager.LayoutParams place = params(WindowManager.LayoutParams.WRAP_CONTENT, false);
        place.gravity = Gravity.TOP | Gravity.START;
        place.y = 400;
        bubble.setOnTouchListener(new View.OnTouchListener() {
            float downX, downY;
            int startX, startY;
            boolean moved;

            @Override
            public boolean onTouch(View v, MotionEvent e) {
                if (e.getAction() == MotionEvent.ACTION_DOWN) {
                    downX = e.getRawX();
                    downY = e.getRawY();
                    startX = place.x;
                    startY = place.y;
                    moved = false;
                } else if (e.getAction() == MotionEvent.ACTION_MOVE) {
                    float dx = e.getRawX() - downX, dy = e.getRawY() - downY;
                    if (moved || Math.abs(dx) > 20 || Math.abs(dy) > 20) {
                        moved = true;
                        place.x = startX + (int) dx;
                        place.y = startY + (int) dy;
                        windows.updateViewLayout(bubble, place);
                    }
                } else if (e.getAction() == MotionEvent.ACTION_UP && !moved) {
                    if (e.getEventTime() - e.getDownTime() >= ViewConfiguration.getLongPressTimeout()) {
                        hideMenu();
                    } else if (panel != null) {
                        closePanel();
                    } else {
                        capture();
                    }
                }
                return true;
            }
        });
        windows.addView(bubble, place);
        running = this;
    }

    /** Brings a hidden button back. Called when the app is opened. */
    static void showAgain() {
        if (running != null && running.bubble != null) running.bubble.setVisibility(View.VISIBLE);
    }

    private void hideMenu() {
        LinearLayout box = box();
        text(box, "Hide the button? Open the Reply Button app to bring it back.");
        button(box, "Hide button", () -> {
            closePanel();
            bubble.setVisibility(View.GONE);
        });
        button(box, "Cancel", this::closePanel);
        open(box, false);
    }

    private WindowManager.LayoutParams params(int width, boolean typing) {
        return new WindowManager.LayoutParams(width, WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                typing ? WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL : WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT);
    }

    private void capture() {
        if (busy) {
            fail("Still working on the last one. Wait a moment.");
            return;
        }
        busy = true;
        closePanel();
        bubble.setVisibility(View.INVISIBLE); // keep our own button out of the picture
        main.postDelayed(() -> {
            try {
                takeScreenshot(Display.DEFAULT_DISPLAY, getMainExecutor(), new TakeScreenshotCallback() {
            @Override
            public void onSuccess(ScreenshotResult result) {
                bubble.setVisibility(View.VISIBLE);
                try {
                    Bitmap hardware = Bitmap.wrapHardwareBuffer(result.getHardwareBuffer(), result.getColorSpace());
                    Bitmap copy = hardware.copy(Bitmap.Config.ARGB_8888, false);
                    result.getHardwareBuffer().close();
                    ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
                    copy.compress(Bitmap.CompressFormat.JPEG, 85, jpeg);
                    shot = jpeg.toByteArray();
                    send("", false);
                } catch (Exception e) {
                    done();
                    fail("Screenshot problem: " + e);
                }
            }

            @Override
            public void onFailure(int code) {
                bubble.setVisibility(View.VISIBLE);
                busy = false;
                fail("Couldn't capture this screen (code " + code + "). Some apps block screenshots.");
            }
        });
            } catch (Exception e) {
                bubble.setVisibility(View.VISIBLE);
                busy = false;
                fail("Screenshot problem: " + e);
            }
        }, 500);
    }

    private void send(String name, boolean confirmNew) {
        busy = true;
        closePanel();
        bubble.setText("\u23F3"); // hourglass
        SharedPreferences prefs = getSharedPreferences("settings", MODE_PRIVATE);
        String style = prefs.getString("style", STYLES[0]);
        byte[] picture = shot;
        new Thread(() -> {
            try {
                JSONObject answer = post(prefs, picture, style, name, confirmNew);
                main.post(() -> show(answer));
            } catch (Exception e) {
                main.post(() -> {
                    done();
                    fail(e.getMessage() == null ? "Something went wrong." : e.getMessage());
                });
            }
        }).start();
    }

    private JSONObject post(SharedPreferences prefs, byte[] picture, String style, String name, boolean confirmNew)
            throws Exception {
        String base = prefs.getString("url", "");
        if (base.isEmpty()) throw new IOException("Open Reply Button and save your server address first.");
        String boundary = "----reply" + System.nanoTime();
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        String[][] fields = {{"style", style.toLowerCase(java.util.Locale.ROOT)}, {"contact_name", name},
                {"confirm_new", String.valueOf(confirmNew)}};
        for (String[] f : fields) {
            write(body, "--" + boundary + "\r\nContent-Disposition: form-data; name=\"" + f[0] + "\"\r\n\r\n" + f[1] + "\r\n");
        }
        write(body, "--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"s.jpg\"\r\n"
                + "Content-Type: image/jpeg\r\n\r\n");
        body.write(picture);
        write(body, "\r\n--" + boundary + "--\r\n");

        HttpURLConnection connection = (HttpURLConnection) new URL(base + "/api/screen").openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(180000);
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
        String login = prefs.getString("user", "me") + ":" + prefs.getString("pass", "");
        connection.setRequestProperty("Authorization",
                "Basic " + Base64.encodeToString(login.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP));
        try (OutputStream out = connection.getOutputStream()) {
            body.writeTo(out);
        }
        int status = connection.getResponseCode();
        if (status == 401) throw new IOException("Wrong username or passcode.");
        InputStream stream = status < 400 ? connection.getInputStream() : connection.getErrorStream();
        String text = stream == null ? "" : new String(stream.readAllBytes(), StandardCharsets.UTF_8);
        if (status != 200) {
            String detail = "Server error (" + status + ").";
            try {
                detail = new JSONObject(text).optString("detail", detail);
            } catch (Exception ignored) {
                // not JSON: keep the generic message
            }
            throw new IOException(detail);
        }
        return new JSONObject(text);
    }

    private static void write(OutputStream out, String text) throws IOException {
        out.write(text.getBytes(StandardCharsets.UTF_8));
    }

    private void show(JSONObject answer) {
        done();
        String status = answer.optString("status");
        String name = answer.optString("contact");
        LinearLayout box = box();
        if (status.equals("ok")) {
            org.json.JSONArray options = answer.optJSONArray("options");
            if (options == null || options.length() == 0) {
                text(box, "The server sent no reply options. Try again.");
            } else {
                for (int i = 0; i < options.length(); i++) {
                    String reply = options.optString(i);
                    text(box, reply);
                    button(box, "Copy " + (i + 1), () -> {
                        getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("reply", reply));
                        closePanel();
                        toast("Copied");
                    });
                }
            }
            SharedPreferences prefs = getSharedPreferences("settings", MODE_PRIVATE);
            String style = prefs.getString("style", STYLES[0]);
            button(box, "Style: " + style + " (tap to change)", () -> {
                int next = (java.util.Arrays.asList(STYLES).indexOf(style) + 1) % STYLES.length;
                prefs.edit().putString("style", STYLES[next]).apply();
                show(answer);
            });
            button(box, "New options", () -> send(name, false));
            button(box, "Wrong name?", () -> askName());
        } else if (status.equals("confirm_contact")) {
            text(box, "New person: " + name + ". Start a memory for them?");
            button(box, "Yes", () -> send(name, true));
            button(box, "No, fix the name", () -> askName());
        } else {
            askName();
            return;
        }
        open(box, false);
    }

    private void askName() {
        LinearLayout box = box();
        text(box, "Who is this chat with?");
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setTextColor(0xFFFFFFFF);
        box.addView(input);
        button(box, "Continue", () -> {
            String name = input.getText().toString().replaceAll("[\\r\\n]", " ").trim();
            if (!name.isEmpty()) send(name, false);
        });
        open(box, true);
    }

    private LinearLayout box() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(0xF01A1C23);
        box.setPadding(32, 32, 32, 32);
        return box;
    }

    private void text(LinearLayout box, String value) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(17);
        view.setTextColor(0xFFECEEF4);
        view.setPadding(0, 0, 0, 24);
        box.addView(view);
    }

    private void button(LinearLayout box, String label, Runnable action) {
        Button view = new Button(this);
        view.setText(label);
        view.setOnClickListener(v -> action.run());
        box.addView(view);
    }

    private void open(LinearLayout box, boolean typing) {
        closePanel();
        Button close = new Button(this);
        close.setText("\u2715 Close");
        close.setOnClickListener(v -> closePanel());
        box.addView(close, 0);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(box);
        WindowManager.LayoutParams place = params(WindowManager.LayoutParams.MATCH_PARENT, typing);
        place.gravity = typing ? Gravity.TOP : Gravity.BOTTOM;
        panel = scroll;
        windows.addView(panel, place);
    }

    private void closePanel() {
        if (panel != null) {
            windows.removeView(panel);
            panel = null;
        }
    }

    private void done() {
        busy = false;
        bubble.setText(FACE);
    }

    /** Errors go in a floating box, because Android can hide pop-up messages from this app. */
    private void fail(String message) {
        LinearLayout box = box();
        text(box, message);
        open(box, false);
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Deliberately empty: we don't watch what happens on screen.
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public void onDestroy() {
        running = null;
        if (windows != null) {
            closePanel();
            if (bubble != null) windows.removeView(bubble);
        }
        super.onDestroy();
    }
}
