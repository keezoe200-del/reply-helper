package app.replyhelper;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

public class MainActivity extends Activity {
    @Override
    protected void onResume() {
        super.onResume();
        ReplyService.showAgain();
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        SharedPreferences prefs = getSharedPreferences("settings", MODE_PRIVATE);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(48, 96, 48, 48);
        page.setFitsSystemWindows(true);

        EditText url = field(page, "Server address (https://...)", prefs.getString("url", ""), InputType.TYPE_TEXT_VARIATION_URI);
        EditText user = field(page, "Username", prefs.getString("user", "me"), 0);
        EditText pass = field(page, "Passcode", prefs.getString("pass", ""), InputType.TYPE_TEXT_VARIATION_PASSWORD);

        button(page, "Save", () -> {
            String address = url.getText().toString().trim().replaceAll("/+$", "");
            if (!address.startsWith("https://")) {
                Toast.makeText(this, "The address must start with https://", Toast.LENGTH_LONG).show();
                return;
            }
            prefs.edit().putString("url", address)
                    .putString("user", user.getText().toString().trim())
                    .putString("pass", pass.getText().toString()).apply();
            Toast.makeText(this, "Saved", Toast.LENGTH_SHORT).show();
        });
        button(page, "Turn on floating button",
                () -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        button(page, "Update app", () -> startActivity(new Intent(Intent.ACTION_VIEW,
                android.net.Uri.parse("https://github.com/keezoe200-del/reply-helper/releases/latest/download/reply-button.apk"))));
        setContentView(page);
    }

    private EditText field(LinearLayout page, String hint, String value, int variation) {
        EditText view = new EditText(this);
        view.setHint(hint);
        view.setSingleLine(true);
        view.setInputType(InputType.TYPE_CLASS_TEXT | variation);
        view.setText(value);
        page.addView(view);
        return view;
    }

    private void button(LinearLayout page, String label, Runnable action) {
        Button view = new Button(this);
        view.setText(label);
        view.setOnClickListener(v -> action.run());
        page.addView(view);
    }
}
