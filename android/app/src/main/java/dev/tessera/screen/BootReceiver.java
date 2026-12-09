package dev.tessera.screen;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Starts the screen when the tablet starts, as an ESP32 screen does when it gets power. Android 10 and later let an
 * app start an activity from here only when it is the home app (or a device owner), so making Tessera Screen the home
 * app stays the dependable way (README, "Make it a wall screen"); this covers the rest. The same after an update
 * replaced the app (ScreenUpdate), which ends it.
 */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            context.startActivity(new Intent(context, ScreenActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
    }
}
