package dev.tessera.screen;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;

/**
 * The app's own updates, for the Firmware update entity in Home Assistant (components/android_update). A check reads
 * the latest release of the repository the APK was built from (BuildConfig.UPDATE_REPO) and looks for the APK of this
 * panel size; an install streams that APK into a PackageInstaller session. Android installs it silently for a device
 * owner, and asks on the tablet otherwise; it takes only an APK signed with the app's own key. The firmware's thread
 * starts both and reads status(); the work runs on one thread of its own.
 */
final class ScreenUpdate {
    private static final String TAG = "tessera";
    private static final String ACTION_STATUS = "dev.tessera.screen.UPDATE_STATUS";

    // The same numbers as screen_host.h's UpdatePhase.
    static final int IDLE = 0, CHECKING = 1, UP_TO_DATE = 2, AVAILABLE = 3, DOWNLOADING = 4, INSTALLING = 5,
            FAILED = 6;

    private static final ExecutorService worker = Executors.newSingleThreadExecutor();
    private static volatile int phase = IDLE;
    private static volatile int progress = -1;
    private static volatile String latest = "";
    private static volatile String releaseUrl = "";
    private static volatile String summary = "";
    private static volatile String apkUrl;

    private ScreenUpdate() {}

    /**
     * The version Home Assistant compares: the release tag without its prefix, its run number after a dot
     * (android-v0.73.0-16 is 0.73.0.16). A dash would read as a pre-release, older than 0.73.0 itself.
     */
    static String version(String tag) {
        return tag.replaceFirst("^android-v", "").replace('-', '.');
    }

    /** This APK's version: "dev" for a build that is no release, which never offers an update. */
    static String current() {
        return BuildConfig.RELEASE_TAG.isEmpty() ? "dev" : version(BuildConfig.RELEASE_TAG);
    }

    /** phase, progress (0 to 100, or -1), current version, latest version, release URL and summary, one per line. */
    static String status() {
        return phase + "\n" + progress + "\n" + current() + "\n" + latest + "\n" + releaseUrl + "\n" + summary;
    }

    static void check(Context context) {
        if (busy()) {
            return;
        }
        phase = CHECKING;
        Context app = context.getApplicationContext();
        worker.execute(() -> lookUp(app));
    }

    static void install(Context context) {
        if (busy()) {
            return;
        }
        phase = DOWNLOADING;
        progress = 0;
        Context app = context.getApplicationContext();
        worker.execute(() -> {
            if (apkUrl == null) {
                lookUp(app);
                if (phase != AVAILABLE) {
                    return;
                }
                phase = DOWNLOADING;
            }
            download(app);
        });
    }

    private static boolean busy() {
        return phase == CHECKING || phase == DOWNLOADING || phase == INSTALLING;
    }

    private static void lookUp(Context context) {
        if (BuildConfig.RELEASE_TAG.isEmpty() || BuildConfig.UPDATE_REPO.isEmpty()) {
            latest = current();
            phase = UP_TO_DATE;
            return;
        }
        try {
            JSONObject release = new JSONObject(fetch(context,
                    "https://api.github.com/repos/" + BuildConfig.UPDATE_REPO + "/releases/latest"));
            String tag = release.getString("tag_name");
            String asset = "tessera-screen-" + BuildConfig.PANEL + ".apk";
            String found = null;
            JSONArray assets = release.getJSONArray("assets");
            for (int i = 0; i < assets.length(); i++) {
                JSONObject entry = assets.getJSONObject(i);
                if (asset.equals(entry.optString("name"))) {
                    found = entry.getString("browser_download_url");
                }
            }
            latest = version(tag);
            releaseUrl = release.optString("html_url");
            summary = firstParagraph(release.optString("body"));
            apkUrl = found;
            if (found == null) {
                fail("the latest release has no " + asset);
            } else {
                phase = tag.equals(BuildConfig.RELEASE_TAG) ? UP_TO_DATE : AVAILABLE;
            }
        } catch (Throwable e) {  // an Error too: a call this Android lacks must not end the screen
            fail("cannot check for an update: " + e);
        }
    }

    private static void download(Context context) {
        PackageInstaller installer = context.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(context.getPackageName());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        }
        int session = -1;
        try {
            session = installer.createSession(params);
            HttpURLConnection connection = open(context, apkUrl);
            long size = connection.getContentLength();  // the long one needs Android 7
            try (PackageInstaller.Session writing = installer.openSession(session)) {
                try (InputStream in = connection.getInputStream();
                     OutputStream out = writing.openWrite("app.apk", 0, size)) {
                    byte[] buffer = new byte[64 * 1024];
                    long done = 0;
                    int n;
                    while ((n = in.read(buffer)) > 0) {
                        out.write(buffer, 0, n);
                        done += n;
                        if (size > 0) {
                            progress = (int) (done * 100 / size);
                        }
                    }
                    writing.fsync(out);
                }
                progress = 100;
                phase = INSTALLING;
                int mutable = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ? PendingIntent.FLAG_MUTABLE : 0;
                Intent status = new Intent(context, Status.class).setAction(ACTION_STATUS);
                writing.commit(PendingIntent.getBroadcast(context, session, status,
                        PendingIntent.FLAG_UPDATE_CURRENT | mutable).getIntentSender());
            }
        } catch (Throwable e) {
            if (session >= 0) {
                installer.abandonSession(session);
            }
            fail("cannot install the update: " + e);
        }
    }

    private static void fail(String why) {
        Log.w(TAG, "update: " + why);
        summary = why;
        progress = -1;
        phase = FAILED;
    }

    private static HttpURLConnection open(Context context, String url) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        // GitHub's chains end in authorities Android has since 7.0 and 7.1.1 (USERTrust ECC, ISRG Root X1).
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O && connection instanceof HttpsURLConnection) {
            try (InputStream roots = context.getResources().openRawResource(R.raw.update_roots)) {
                ((HttpsURLConnection) connection).setSSLSocketFactory(ExtraRoots.socketFactory(roots));
            }
        }
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(30000);
        connection.setRequestProperty("Accept", "application/vnd.github+json");
        connection.setRequestProperty("User-Agent", "tessera-screen");
        if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
            throw new Exception("HTTP " + connection.getResponseCode() + " from " + url);
        }
        return connection;
    }

    private static String fetch(Context context, String url) throws Exception {
        HttpURLConnection connection = open(context, url);
        try (InputStream in = connection.getInputStream()) {
            ByteArrayOutputStream text = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int n;
            while ((n = in.read(buffer)) > 0) {
                text.write(buffer, 0, n);
            }
            return text.toString(StandardCharsets.UTF_8.name());
        }
    }

    /** The release notes' first paragraph, at most 250 characters: Home Assistant shows it under the entity. */
    private static String firstParagraph(String body) {
        String first = body.trim().split("\\r?\\n\\s*\\r?\\n", 2)[0].trim();
        return first.length() > 250 ? first.substring(0, 247) + "..." : first;
    }

    /**
     * What Android says about the install. Without device owner it first needs the person at the tablet: its
     * confirmation is shown over the app. Success ends this process; BootReceiver starts the new one.
     */
    public static class Status extends BroadcastReceiver {
        @Override
        public void onReceive(Context context, Intent intent) {
            int result = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (result == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (confirm != null) {
                    context.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                }
            } else if (result != PackageInstaller.STATUS_SUCCESS) {
                fail("Android did not install the update: "
                        + intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
            }
        }
    }
}
