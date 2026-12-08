package dev.tessera.screen;

import android.app.admin.DeviceAdminReceiver;

/**
 * The kiosk lock's device admin. It does nothing by itself: made device owner once over adb
 * (`adb shell dpm set-device-owner dev.tessera.screen/.KioskAdmin`), it lets the app pin itself without asking and
 * keep the lock screen and the status bar away (ScreenActivity.applyKioskLock).
 */
public class KioskAdmin extends DeviceAdminReceiver {
}
