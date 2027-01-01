package dev.tessera.screen;

import android.content.Context;
import android.util.DisplayMetrics;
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
    private int panelWidth;
    private int panelHeight;

    /** @param panel "auto" for the window's shape, or a fixed size such as "1280x800" */
    ScreenSurface(Context context, String panel) {
        super(context);
        if (!panel.equals("auto")) {
            String[] size = panel.split("x");
            panelWidth = Integer.parseInt(size[0]);
            panelHeight = Integer.parseInt(size[1]);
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
        if (panelHeight > 0) {
            if (width * panelHeight > height * panelWidth) {
                width = height * panelWidth / panelHeight;
            } else {
                height = width * panelHeight / panelWidth;
            }
        }
        setMeasuredDimension((int) width, (int) height);
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        int viewWidth = panelHeight > 0 ? panelWidth : getWidth();
        int viewHeight = panelHeight > 0 ? panelHeight : getHeight();
        // SDL can start the firmware during surfaceChanged. Give it the viewport before that happens.
        setSurface(holder.getSurface(), viewWidth, viewHeight, displayDpi());
        super.surfaceChanged(holder, format, width, height);
        // SDL can skip an intermediate size while Android turns the activity to landscape.
        if (panelHeight == 0 && mIsSurfaceReady && viewWidth > 0 && viewHeight > 0) {
            panelWidth = viewWidth;
            panelHeight = viewHeight;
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
