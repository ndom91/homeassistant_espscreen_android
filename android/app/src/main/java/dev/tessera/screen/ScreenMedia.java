package dev.tessera.screen;

import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.util.concurrent.atomic.AtomicInteger;

/**
 * The screen's media player for Home Assistant (components/android_audio): text-to-speech, announcements, music and
 * radio from Home Assistant's URLs, played by Android's MediaPlayer, which decodes and streams them. Two players: the
 * music, and an announcement, which pauses the music while it speaks. Everything runs on the main thread, where the
 * players' callbacks arrive too; the firmware's thread only posts there, and reads the state, which is BUSY until
 * what it posted has run (so a poll right after a request never reads the state from before it).
 */
final class ScreenMedia {
    private static final String TAG = "tessera";

    // The same numbers as screen_host.h's MediaState and MediaCommand.
    static final int BUSY = -1, IDLE = 0, PLAYING = 1, PAUSED = 2, ANNOUNCING = 3;
    static final int RESUME = 1, PAUSE = 2, STOP_ANNOUNCEMENT = 3, STOP = 4;

    private static final Handler main = new Handler(Looper.getMainLooper());
    private static final AtomicInteger pending = new AtomicInteger();
    private static MediaPlayer music;
    private static MediaPlayer announcement;
    private static boolean musicReady;
    // Paused by Home Assistant (or a finger), not by an announcement: stays paused after one.
    private static boolean musicPaused;
    private static float gain = 1f;
    private static volatile int state = IDLE;

    private ScreenMedia() {}

    static void play(String url, boolean announce) {
        later(() -> {
            if (announce) {
                release(announcement);
                announcement = open(url, true);
            } else {
                release(music);
                musicReady = false;
                musicPaused = false;
                music = open(url, false);
            }
            settle();
        });
    }

    static void command(int command) {
        later(() -> {
            switch (command) {
                case RESUME:
                    musicPaused = false;
                    break;
                case PAUSE:
                    musicPaused = music != null;
                    break;
                case STOP_ANNOUNCEMENT:
                    release(announcement);
                    announcement = null;
                    break;
                case STOP:
                    release(announcement);
                    announcement = null;
                    release(music);
                    music = null;
                    break;
                default:
                    return;
            }
            settle();
        });
    }

    static void volume(float level) {
        later(() -> {
            gain = level;
            for (MediaPlayer player : new MediaPlayer[] {music, announcement}) {
                if (player != null) {
                    player.setVolume(gain, gain);
                }
            }
        });
    }

    static int state() {
        return pending.get() > 0 ? BUSY : state;
    }

    private static void later(Runnable work) {
        pending.incrementAndGet();
        main.post(() -> {
            try {
                work.run();
            } finally {
                pending.decrementAndGet();
            }
        });
    }

    private static MediaPlayer open(String url, boolean announce) {
        MediaPlayer player = new MediaPlayer();
        player.setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(announce ? AudioAttributes.CONTENT_TYPE_SPEECH : AudioAttributes.CONTENT_TYPE_MUSIC)
                .build());
        player.setVolume(gain, gain);
        player.setOnPreparedListener(prepared -> {
            if (prepared == announcement) {
                prepared.start();
            } else if (prepared == music) {
                musicReady = true;
            }
            settle();
        });
        player.setOnCompletionListener(ScreenMedia::ended);
        player.setOnErrorListener((failed, what, extra) -> {
            Log.w(TAG, "media player: cannot play " + (failed == announcement ? "the announcement" : "the media")
                    + " (" + what + ", " + extra + ")");
            ended(failed);
            return true;
        });
        try {
            player.setDataSource(url);
            player.prepareAsync();
            return player;
        } catch (Exception e) {
            Log.w(TAG, "media player: cannot open " + url + ": " + e);
            player.release();
            return null;
        }
    }

    private static void ended(MediaPlayer player) {
        if (player == announcement) {
            announcement = null;
        } else if (player == music) {
            music = null;
        }
        player.release();
        settle();
    }

    private static void release(MediaPlayer player) {
        if (player != null) {
            player.release();
        }
    }

    /**
     * The music plays when it is ready, not paused, and no announcement speaks; and the state says what is going on. A
     * player that is still preparing counts as playing: Home Assistant asked for it, and it starts as soon as it can.
     */
    private static void settle() {
        if (music == null) {
            musicReady = false;
            musicPaused = false;
        } else if (musicReady) {
            boolean wanted = !musicPaused && announcement == null;
            if (wanted && !music.isPlaying()) {
                music.start();
            } else if (!wanted && music.isPlaying()) {
                music.pause();
            }
        }
        if (announcement != null) {
            state = ANNOUNCING;
        } else if (music != null) {
            state = musicPaused ? PAUSED : PLAYING;
        } else {
            state = IDLE;
        }
    }
}
