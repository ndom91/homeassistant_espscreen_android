package dev.tessera.screen;

import android.content.Context;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.View;

import org.libsdl.app.SDLSurface;

/**
 * The view the screen is shown in, when the firmware draws in the window itself (components/android_display): in the
 * panel's shape, as large as fits, with Android scaling the panel's pixels to it. The window and the finger go straight
 * to the firmware; SDL's own part stays for the app's life cycle and keys.
 */
final class ScreenSurface extends SDLSurface {
    private final int panelWidth;
    private final int panelHeight;

    /** @param panel the size the firmware draws, "1280x800" */
    ScreenSurface(Context context, String panel) {
        super(context);
        String[] size = panel.split("x");
        panelWidth = Integer.parseInt(size[0]);
        panelHeight = Integer.parseInt(size[1]);
    }

    private static native void setSurface(Surface surface);
    private static native void touch(boolean down, float x, float y);

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        long width = MeasureSpec.getSize(widthSpec);
        long height = MeasureSpec.getSize(heightSpec);
        if (width * panelHeight > height * panelWidth) {
            width = height * panelWidth / panelHeight;
        } else {
            height = width * panelHeight / panelWidth;
        }
        setMeasuredDimension((int) width, (int) height);
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        super.surfaceChanged(holder, format, width, height);
        setSurface(holder.getSurface());
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        setSurface(null);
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
