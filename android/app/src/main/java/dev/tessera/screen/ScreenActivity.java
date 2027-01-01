package dev.tessera.screen;

import android.Manifest;
import android.app.ActivityManager;
import android.app.KeyguardManager;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Process;
import android.provider.Settings;
import android.text.TextUtils;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.RelativeLayout;
import android.widget.Toast;

import org.libsdl.app.SDLActivity;
import org.libsdl.app.SDLSurface;

import java.io.IOException;
import java.net.InetSocketAddress;

/**
 * The screen: SDL's activity, whose native side (libmain.so) is the screen firmware. Kept on, full screen and in front
 * of the lock screen, as a screen on a wall is: only the firmware's own standby dims it. The firmware calls the static
 * methods below from its own thread (android_main.cpp) for what the ESPHome host platform cannot do on a tablet:
 * announce itself over mDNS, set the screen's brightness, restart, lock the tablet to the app (its Kiosk lock switch),
 * read the battery, play Home Assistant's media, update the app and say its language. Wi-Fi stays out of power saving
 * while the app runs, as on Tessera's ESP32 screens, so Home Assistant's messages and a finger's actions do not wait for
 * the access point's next beacon.
 */
public class ScreenActivity extends SDLActivity {
    private static final String TAG = "tessera";

    private NsdManager.RegistrationListener registration;
    private String announced;
    private float brightness = -1f;
    private WifiManager.WifiLock wifiLock;
    private boolean resumed;
    private boolean restartPending;
    private static final int REQUEST_CAMERA = 8554;
    private volatile boolean shareCamera;
    private String videoPassword = "";
    private RtspServer video;
    // The languages the firmware chose from when it started; null until it has.
    private volatile String speaking;
    // What the firmware's Kiosk lock switch asks for; applied again whenever the app comes to the front, since Android
    // pins only an activity in front.
    private boolean kioskWanted;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // A manifest landscape lock can letterbox square displays before the surface is measured.
        DisplayMetrics display = new DisplayMetrics();
        getWindowManager().getDefaultDisplay().getRealMetrics(display);
        if (!BuildConfig.OWN_WINDOW || !BuildConfig.PANEL.equals("auto") || display.widthPixels != display.heightPixels) {
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        }
        shareCamera = getPreferences(MODE_PRIVATE).getBoolean("camera", false) && cameraPermission();
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            getWindow().getAttributes().layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
        if (BuildConfig.OWN_WINDOW) {
            ((RelativeLayout) mLayout).setGravity(Gravity.CENTER);
            mLayout.setBackgroundColor(Color.BLACK);
        }
        showOverLockScreen();
        hideSystemBars();
        WifiManager wifi = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
        if (wifi != null) {
            int mode = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                    ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
            wifiLock = wifi.createWifiLock(mode, TAG);
            wifiLock.setReferenceCounted(false);
            wifiLock.acquire();
        }
    }

    /** The firmware draws in the window itself, or through SDL and OpenGL (build.py --display). */
    @Override
    protected SDLSurface createSDLSurface(Context context) {
        return BuildConfig.OWN_WINDOW ? new ScreenSurface(context, BuildConfig.PANEL) : super.createSDLSurface(context);
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        if (restartPending) {
            relaunch();
            return;
        }
        applyKioskLock();
        refreshVideo();
        followLanguage();
    }

    @Override
    public void onConfigurationChanged(Configuration changed) {
        super.onConfigurationChanged(changed);
        followLanguage();
    }

    @Override
    protected void onPause() {
        resumed = false;
        stopVideo();
        super.onPause();
    }

    /**
     * Leaving the screen is the last word Android gives before it may end the app (an update, a swipe away, low
     * memory): the firmware saves its settings now instead of at its next interval.
     */
    @Override
    protected void onStop() {
        requestSave();
        super.onStop();
    }

    private static native void requestSave();
    private static native void cameraChanged();
    private static native void languageChanged();

    /** The languages the firmware picks its own from as it starts, the first it has: "it-IT,en-US". */
    public static String languages() {
        ScreenActivity activity = screen();
        if (activity == null) return "";
        activity.speaking = activity.wantedLanguages();
        return activity.speaking;
    }

    /** The code chosen with the firmware's Language select, empty while the app follows the tablet's language. */
    public static String language() {
        ScreenActivity activity = screen();
        return activity == null ? "" : activity.getPreferences(MODE_PRIVATE).getString("language", "");
    }

    public static void setLanguage(String code) {
        ScreenActivity activity = screen();
        if (activity == null) return;
        // Written before this returns: the restart that follows ends the process.
        activity.getPreferences(MODE_PRIVATE).edit().putString("language", code).commit();
        activity.runOnUiThread(activity::followLanguage);
    }

    /**
     * Another language wanted than the firmware speaks: it starts again, since a text once drawn stays as it is. Only in
     * front, where Android lets an app start itself; else onResume comes back to it.
     */
    private void followLanguage() {
        if (resumed && speaking != null && !speaking.equals(wantedLanguages())) {
            Log.i(TAG, "another language: " + wantedLanguages());
            languageChanged();
        }
    }

    @SuppressWarnings("deprecation")
    private String wantedLanguages() {
        String chosen = language();
        if (!chosen.isEmpty()) return chosen;
        Configuration now = getResources().getConfiguration();
        String tags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.N
                ? now.getLocales().toLanguageTags() : now.locale.toLanguageTag();
        // Without the regional preferences Android 14 adds to a tag ("en-GB-u-mu-celsius").
        return tags.replaceAll("-u-[^,]*", "");
    }

    // Only the local Extras switch can opt in. Android permission on its own never turns sharing on.
    public static boolean cameraEnabled() {
        ScreenActivity activity = screen();
        return activity != null && activity.shareCamera;
    }

    public static void enableCamera(boolean on) {
        ScreenActivity activity = screen();
        if (activity == null) return;
        activity.shareCamera = on; // The firmware redraws the toggle as soon as the tap returns.
        activity.runOnUiThread(() -> {
            if (on && Build.VERSION.SDK_INT >= 23 && !activity.cameraPermission()) {
                activity.requestPermissions(new String[]{Manifest.permission.CAMERA}, REQUEST_CAMERA);
            } else {
                activity.saveCamera(on);
            }
        });
    }

    private boolean cameraPermission() {
        return Build.VERSION.SDK_INT < 23 || checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        if (code != REQUEST_CAMERA) {
            super.onRequestPermissionsResult(code, permissions, results);
            return;
        }
        boolean granted = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        saveCamera(granted);
        if (!granted) Toast.makeText(this, R.string.camera_denied, Toast.LENGTH_LONG).show();
    }

    private void saveCamera(boolean on) {
        shareCamera = on;
        cameraChanged();
        getPreferences(MODE_PRIVATE).edit().putBoolean("camera", on).apply();
        refreshVideo();
    }

    public static void videoPassword(String password) {
        ScreenActivity activity = screen();
        if (activity != null) activity.runOnUiThread(() -> {
            activity.stopVideo();
            activity.videoPassword = password;
            activity.refreshVideo();
        });
    }

    private void refreshVideo() {
        if (!resumed || !shareCamera || !cameraPermission() || videoPassword.isEmpty()) {
            stopVideo();
            return;
        }
        if (video != null) return;
        RtspServer server = new RtspServer(videoPassword, new FrontCamera(getApplicationContext()));
        video = server;
        new Thread(() -> {
            try {
                server.serve(new InetSocketAddress(8554));
            } catch (IOException error) {
                Log.w(TAG, "Cannot start camera server", error);
                runOnUiThread(() -> {
                    if (video == server) {
                        saveCamera(false);
                        Toast.makeText(this, R.string.camera_port_busy, Toast.LENGTH_LONG).show();
                    }
                });
            }
        }, "Video listener").start();
    }

    private void stopVideo() {
        if (video != null) video.close();
        video = null;
    }

    @Override
    protected void onDestroy() {
        withdraw();
        if (wifiLock != null) {
            wifiLock.release();
        }
        super.onDestroy();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {
            hideSystemBars();
        }
    }

    /**
     * The system bars came back (a swipe from the edge): hidden again after a moment. SDL hides them again only for a
     * window of its own in full screen, which ESPHome's is not.
     */
    @Override
    public void onSystemUiVisibilityChange(int visibility) {
        super.onSystemUiVisibilityChange(visibility);
        if ((visibility & View.SYSTEM_UI_FLAG_FULLSCREEN) == 0) {
            getWindow().getDecorView().postDelayed(this::hideSystemBars, 2000);
        }
    }

    /**
     * In front of the lock screen, and the screen on when the app starts: the tablet shows the screen, not its lock. A
     * lock without a PIN goes away by itself; one with a PIN asks once, as Android requires, unless the kiosk lock runs
     * as device owner and turns the lock screen off.
     */
    @SuppressWarnings("deprecation")
    private void showOverLockScreen() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        } else {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                    | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
                    | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);
        }
        KeyguardManager keyguard = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        if (keyguard != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            keyguard.requestDismissKeyguard(this, null);
        }
    }

    // The media player (components/android_audio): ScreenMedia does it. Here because the firmware's thread finds the
    // activity's class only (android_main.cpp, with_activity).
    public static void mediaPlay(String url, boolean announcement) {
        ScreenMedia.play(url, announcement);
    }

    public static void mediaCommand(int command) {
        ScreenMedia.command(command);
    }

    public static void mediaVolume(float gain) {
        ScreenMedia.volume(gain);
    }

    public static int mediaState() {
        return ScreenMedia.state();
    }

    // The app's updates (components/android_update): ScreenUpdate does them.
    public static void updateCheck() {
        ScreenActivity screen = screen();
        if (screen != null) {
            ScreenUpdate.check(screen);
        }
    }

    public static void updateInstall() {
        ScreenActivity screen = screen();
        if (screen != null) {
            ScreenUpdate.install(screen);
        }
    }

    public static String updateStatus() {
        return ScreenUpdate.status();
    }

    private static ScreenActivity screen() {
        return (ScreenActivity) mSingleton;
    }

    /**
     * One mDNS service of the screen, as ESPHome compiled it (type "_esphomelib._tcp", TXT records "key=value"). The host
     * platform announces nothing, and Home Assistant finds an ESPHome device, and follows it to a new address, by this.
     */
    public static void announce(String name, String type, int port, String[] txt) {
        ScreenActivity screen = screen();
        if (screen != null) {
            screen.runOnUiThread(() -> screen.register(name, type, port, txt));
        }
    }

    private void register(String name, String type, int port, String[] txt) {
        String wanted = name + "|" + type + "|" + port + "|" + TextUtils.join(",", txt);
        if (wanted.equals(announced)) {
            return;
        }
        withdraw();
        NsdServiceInfo service = new NsdServiceInfo();
        service.setServiceName(name);
        service.setServiceType(type);
        service.setPort(port);
        for (String record : txt) {
            int equals = record.indexOf('=');
            if (equals > 0) {
                service.setAttribute(record.substring(0, equals), record.substring(equals + 1));
            }
        }
        registration = new NsdManager.RegistrationListener() {
            @Override
            public void onServiceRegistered(NsdServiceInfo info) {
                Log.i(TAG, "mDNS: announced " + info.getServiceName() + " " + type + " on port " + port);
            }

            @Override
            public void onRegistrationFailed(NsdServiceInfo info, int error) {
                Log.w(TAG, "mDNS: announcing " + name + " failed (" + error + ")");
                announced = null;
            }

            @Override
            public void onServiceUnregistered(NsdServiceInfo info) {
            }

            @Override
            public void onUnregistrationFailed(NsdServiceInfo info, int error) {
            }
        };
        nsd().registerService(service, NsdManager.PROTOCOL_DNS_SD, registration);
        announced = wanted;
    }

    private void withdraw() {
        if (registration != null) {
            try {
                nsd().unregisterService(registration);
            } catch (IllegalArgumentException alreadyGone) {
                // Never registered, or already withdrawn.
            }
            registration = null;
            announced = null;
        }
    }

    private NsdManager nsd() {
        return (NsdManager) getSystemService(NSD_SERVICE);
    }

    /**
     * The backlight's output, 0 to 1, as the window's brightness: the firmware's brightness setting and its standby
     * reach the tablet's own backlight. Standby at 0 is the dimmest the tablet allows; the screen stays on, so a touch
     * still wakes it.
     */
    public static void setBacklight(float level) {
        ScreenActivity screen = screen();
        if (screen != null) {
            screen.runOnUiThread(() -> screen.applyBrightness(Math.max(0f, Math.min(1f, level))));
        }
    }

    private void applyBrightness(float level) {
        if (level == brightness) {
            return;
        }
        brightness = level;
        WindowManager.LayoutParams attributes = getWindow().getAttributes();
        attributes.screenBrightness = level;
        getWindow().setAttributes(attributes);
    }

    /**
     * The firmware restarts (its Restart button, a factory reset, a setting that needs one): start the app again in a new
     * task and end this process, as a screen would reboot. Android starts no activity for an app in the background
     * (Android 10 and later), so a restart asked for then waits until the app is in front again.
     */
    public static void restart() {
        ScreenActivity screen = screen();
        if (screen == null) {
            Process.killProcess(Process.myPid());
            return;
        }
        screen.runOnUiThread(() -> {
            if (screen.resumed) {
                screen.relaunch();
            } else {
                Log.i(TAG, "restart waits until the app is in front");
                screen.restartPending = true;
            }
        });
    }

    private void relaunch() {
        Log.i(TAG, "restarting");
        withdraw();
        startActivity(Intent.makeRestartActivityTask(new ComponentName(this, ScreenActivity.class)));
        // Not Runtime.exit: that runs the native side's static destructors while the firmware's thread still runs.
        Process.killProcess(Process.myPid());
    }

    /**
     * The firmware's Kiosk lock switch: on pins the app to the screen (Android's lock task), so Home and Recents do not
     * leave it. Without device owner, Android asks once to pin it, and a held Back and Recents unpins it. As device
     * owner (KioskAdmin) it asks nothing, and the lock screen and the status bar stay away, and the screen stays on
     * while the tablet is plugged in. Off undoes all of it.
     */
    public static void setKioskLock(boolean on) {
        ScreenActivity screen = screen();
        if (screen != null) {
            screen.runOnUiThread(() -> {
                screen.kioskWanted = on;
                screen.applyKioskLock();
            });
        }
    }

    @SuppressWarnings("deprecation")
    private void applyKioskLock() {
        DevicePolicyManager policy = (DevicePolicyManager) getSystemService(DEVICE_POLICY_SERVICE);
        if (policy != null && policy.isDeviceOwnerApp(getPackageName())) {
            ComponentName admin = new ComponentName(this, KioskAdmin.class);
            // Allowed lock task for good, set once: taking it away again makes Android clear the app's task, which
            // closed the app at every start while the switch was off. Whether it is locked is startLockTask's alone.
            if (!policy.isLockTaskPermitted(getPackageName())) {
                policy.setLockTaskPackages(admin, new String[] {getPackageName()});
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                policy.setKeyguardDisabled(admin, kioskWanted);
                policy.setStatusBarDisabled(admin, kioskWanted);
            }
            int plugged = BatteryManager.BATTERY_PLUGGED_AC | BatteryManager.BATTERY_PLUGGED_USB
                    | BatteryManager.BATTERY_PLUGGED_WIRELESS;
            policy.setGlobalSetting(admin, Settings.Global.STAY_ON_WHILE_PLUGGED_IN,
                    kioskWanted ? Integer.toString(plugged) : "0");
        }
        ActivityManager activities = (ActivityManager) getSystemService(ACTIVITY_SERVICE);
        boolean pinned = activities != null && (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                ? activities.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE
                : activities.isInLockTaskMode());
        try {
            if (kioskWanted && !pinned && resumed) {
                startLockTask();
            } else if (!kioskWanted && pinned) {
                stopLockTask();
            }
        } catch (IllegalStateException | SecurityException refused) {
            Log.w(TAG, "kiosk lock: " + refused.getMessage());
        }
    }

    /** The battery's level in percent, or -1 when the tablet does not say: the firmware's Battery Level sensor. */
    public static int batteryLevel() {
        Intent battery = batteryStatus();
        if (battery == null) {
            return -1;
        }
        int level = battery.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
        int scale = battery.getIntExtra(BatteryManager.EXTRA_SCALE, -1);
        return level < 0 || scale <= 0 ? -1 : Math.round(level * 100f / scale);
    }

    /** Whether the battery charges (or is full on the charger): the firmware's Battery Charging sensor. */
    public static boolean batteryCharging() {
        Intent battery = batteryStatus();
        if (battery == null) {
            return false;
        }
        int status = battery.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
        return status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL;
    }

    private static Intent batteryStatus() {
        ScreenActivity screen = screen();
        // The battery's status is a sticky broadcast: registering for none returns the last one.
        return screen == null ? null : screen.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
    }

    @SuppressWarnings("deprecation")
    private void hideSystemBars() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
    }
}
