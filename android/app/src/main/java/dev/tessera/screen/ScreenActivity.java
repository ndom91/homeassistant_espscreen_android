package dev.tessera.screen;

import android.content.ComponentName;
import android.content.Intent;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Process;
import android.text.TextUtils;
import android.util.Log;
import android.view.View;
import android.view.WindowManager;

import org.libsdl.app.SDLActivity;

/**
 * The screen: SDL's activity, whose native side (libmain.so) is the screen firmware. Kept on and full screen, as a
 * screen on a wall is. The firmware calls the static methods below from its own thread (android_main.cpp) for what the
 * ESPHome host platform cannot do on a tablet: announce itself over mDNS, set the screen's brightness, and restart.
 * Wi-Fi stays out of power saving while the app runs, as on Tessera's ESP32 screens, so Home Assistant's messages and
 * a finger's actions do not wait for the access point's next beacon.
 */
public class ScreenActivity extends SDLActivity {
    private static final String TAG = "tessera";

    private NsdManager.RegistrationListener registration;
    private String announced;
    private float brightness = -1f;
    private WifiManager.WifiLock wifiLock;
    private boolean resumed;
    private boolean restartPending;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            getWindow().getAttributes().layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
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

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        if (restartPending) {
            relaunch();
        }
    }

    @Override
    protected void onPause() {
        resumed = false;
        super.onPause();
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
