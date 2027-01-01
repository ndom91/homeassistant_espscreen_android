package dev.tessera.screen;

import android.app.Activity;
import android.graphics.Rect;
import android.os.Build;
import android.util.DisplayMetrics;
import android.util.Size;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.View;

import org.libsdl.app.SDLSurface;

/**
 * The view the screen is shown in, when the firmware draws in the window itself (components/android_display): in the
 * shape chosen at startup, with Android scaling the canvas to it. The window and the finger go straight
 * to the firmware; SDL's own part stays for the app's life cycle and keys.
 */
final class ScreenSurface extends SDLSurface {
    private final Activity activity;
    private Size panelSize;

    /** @param panel "auto" for the window's shape, or a fixed size such as "1280x800" */
    ScreenSurface(Activity activity, String panel) {
        super(activity);
        this.activity = activity;
        if (!panel.equals("auto")) {
            String[] size = panel.split("x");
            panelSize = new Size(Integer.parseInt(size[0]), Integer.parseInt(size[1]));
        }
    }

    private static native void setSurface(Surface surface, int width, int height, int dpi);
    private static native void touch(boolean down, float x, float y);

    private int displayDpi() {
        DisplayMetrics metrics = getResources().getDisplayMetrics();
        float low = Math.min(metrics.xdpi, metrics.ydpi);
        float high = Math.max(metrics.xdpi, metrics.ydpi);
        return low >= 70 && high <= 800 && high <= low * 1.25f
                ? Math.round((low + high) / 2) : metrics.densityDpi;
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        long width = MeasureSpec.getSize(widthSpec);
        long height = MeasureSpec.getSize(heightSpec);
        if (panelSize != null) {
            int panelWidth = panelSize.getWidth();
            int panelHeight = panelSize.getHeight();
            if (width * panelHeight > height * panelWidth) {
                width = height * panelWidth / panelHeight;
            } else {
                height = width * panelHeight / panelWidth;
            }
        }
        setMeasuredDimension((int) width, (int) height);
    }

    // The first layout can still exclude the navigation bar. The firmware keeps this
    // aspect ratio for its lifetime, so include the space immersive mode will reclaim.
    private Size startupSize() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N && activity.isInMultiWindowMode()) {
            return new Size(getWidth(), getHeight());
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Rect bounds = activity.getWindowManager().getCurrentWindowMetrics().getBounds();
            return new Size(bounds.width(), bounds.height());
        }
        DisplayMetrics display = new DisplayMetrics();
        getDisplay().getRealMetrics(display);
        return new Size(display.widthPixels, display.heightPixels);
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        Size size = panelSize != null ? panelSize : startupSize();
        // SDL can start the firmware during surfaceChanged. Give it the viewport before that happens.
        setSurface(holder.getSurface(), size.getWidth(), size.getHeight(), displayDpi());
        super.surfaceChanged(holder, format, width, height);
        // SDL can skip an intermediate size while Android turns the activity to landscape.
        if (mIsSurfaceReady && size.getWidth() > 0 && size.getHeight() > 0) {
            panelSize = size;
        }
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        setSurface(null, 0, 0, 0);
        super.surfaceDestroyed(holder);
    }

    /** The first finger only, which is all the firmware takes. */
    @Override
    public boolean onTouch(View view, MotionEvent event) {
        if (getWidth() == 0 || getHeight() == 0) {
            return true;
        }
        int action = event.getActionMasked();
        boolean up = action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL
                || (action == MotionEvent.ACTION_POINTER_UP && event.getActionIndex() == 0);
        if (up || action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_MOVE) {
            touch(!up, event.getX() / getWidth(), event.getY() / getHeight());
        }
        return true;
    }
}
