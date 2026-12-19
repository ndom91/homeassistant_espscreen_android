package dev.tessera.screen;

import android.annotation.SuppressLint;
import android.content.Context;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.util.Log;
import android.util.Range;
import android.util.Size;
import android.view.Surface;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Camera2 writes directly to the AVC encoder's input surface. No preview window or microphone is needed. */
final class FrontCamera implements RtspServer.Source {
    private static final String TAG = "tessera";
    private static final int FPS = 10;
    private final CameraManager cameras;

    FrontCamera(Context context) {
        cameras = (CameraManager) context.getSystemService(Context.CAMERA_SERVICE);
    }

    @Override public void capture(RtspServer.Feed feed) throws Exception {
        try {
            for (String id : cameras.getCameraIdList()) {
                CameraCharacteristics info = cameras.getCameraCharacteristics(id);
                if (!Integer.valueOf(CameraCharacteristics.LENS_FACING_FRONT)
                        .equals(info.get(CameraCharacteristics.LENS_FACING))) continue;
                StreamConfigurationMap map = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
                List<Size> sizes = new ArrayList<>();
                if (map != null && map.getOutputSizes(MediaCodec.class) != null) {
                    for (Size size : map.getOutputSizes(MediaCodec.class)) {
                        if (size.getWidth() <= 1280 && size.getHeight() <= 720) sizes.add(size);
                    }
                }
                Collections.sort(sizes, (a, b) -> b.getWidth() * b.getHeight() - a.getWidth() * a.getHeight());
                for (Size size : sizes) {
                    if (!feed.wanted()) return;
                    Session session = new Session();
                    try {
                        session.record(cameras, id, size, fpsRange(info), feed);
                        return;
                    } catch (Exception failed) {
                        if (session.streaming || failed instanceof SecurityException) throw failed;
                        Log.w(TAG, "Front camera unavailable at " + size, failed);
                    } finally {
                        session.close();
                    }
                }
                throw new IOException("No compatible front camera recording size");
            }
            throw new IOException("No front camera");
        } catch (Exception failed) {
            Log.w(TAG, "Front camera stopped", failed);
            throw failed;
        }
    }

    private static Range<Integer> fpsRange(CameraCharacteristics info) {
        Range<Integer>[] ranges = info.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES);
        Range<Integer> best = null;
        if (ranges != null) {
            for (Range<Integer> range : ranges) {
                if (range.getUpper() < FPS) continue;
                if (best == null || range.getUpper() < best.getUpper()
                        || (range.getUpper().equals(best.getUpper()) && range.getLower() < best.getLower())) best = range;
            }
        }
        return best;
    }

    // Only the camera worker waits. Android may finish opening after a viewer left, even after a timeout.
    private static final class Session extends CameraDevice.StateCallback {
        private final CountDownLatch opened = new CountDownLatch(1);
        private final CountDownLatch configured = new CountDownLatch(1);
        private final Handler callbacks = new Handler(Looper.getMainLooper());
        private volatile boolean failed;
        private boolean closed;
        private CameraDevice device;
        private CameraCaptureSession capture;
        private MediaCodec encoder;
        private Surface surface;
        private boolean streaming;

        @Override public synchronized void onOpened(CameraDevice camera) {
            if (closed) camera.close();
            else device = camera;
            opened.countDown();
        }

        @Override public void onDisconnected(CameraDevice camera) {
            failed = true;
            camera.close();
            opened.countDown();
            configured.countDown();
        }

        @Override public void onError(CameraDevice camera, int error) {
            Log.w(TAG, "Front camera error " + error);
            onDisconnected(camera);
        }

        private final CameraCaptureSession.StateCallback state = new CameraCaptureSession.StateCallback() {
            @Override public void onConfigured(CameraCaptureSession session) {
                synchronized (Session.this) {
                    if (closed) session.close();
                    else capture = session;
                    configured.countDown();
                }
            }

            @Override public void onConfigureFailed(CameraCaptureSession session) {
                failed = true;
                configured.countDown();
            }
        };

        @SuppressLint("MissingPermission") // ScreenActivity checks before opening the listener.
        @SuppressWarnings("deprecation") // The surface-list overload also runs on Android 5.
        void record(CameraManager manager, String id, Size size, Range<Integer> fps, RtspServer.Feed feed)
                throws Exception {
            MediaFormat format = MediaFormat.createVideoFormat("video/avc", size.getWidth(), size.getHeight());
            format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
            format.setInteger(MediaFormat.KEY_BIT_RATE, size.getWidth() >= 960 ? 1500000 : 700000);
            format.setInteger(MediaFormat.KEY_FRAME_RATE, FPS);
            format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
            if (Build.VERSION.SDK_INT >= 29) format.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER, FPS);
            encoder = MediaCodec.createEncoderByType("video/avc");
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            surface = encoder.createInputSurface();
            encoder.start();
            if (!feed.wanted()) return;
            manager.openCamera(id, this, callbacks);
            if (!await(opened, feed)) return;
            device.createCaptureSession(Collections.singletonList(surface), state, callbacks);
            if (!await(configured, feed)) return;
            CaptureRequest.Builder request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);
            request.addTarget(surface);
            if (fps != null) request.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, fps);
            capture.setRepeatingRequest(request.build(), null, callbacks);
            Log.i(TAG, "Streaming front camera at " + size);
            drain(feed);
        }

        private boolean await(CountDownLatch latch, RtspServer.Feed feed) throws Exception {
            for (int attempt = 0; attempt < 30; attempt++) {
                if (!feed.wanted()) return false;
                if (latch.await(100, TimeUnit.MILLISECONDS)) {
                    if (failed) throw new IOException("Camera configuration failed");
                    return feed.wanted();
                }
            }
            throw new IOException("Camera timed out");
        }

        private static byte[] bytes(ByteBuffer buffer) {
            byte[] data = new byte[buffer.remaining()];
            buffer.get(data);
            return data;
        }

        private void drain(RtspServer.Feed feed) throws IOException {
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            byte[] sps = null, pps = null;
            long last = System.nanoTime();
            while (feed.wanted() && !failed) {
                if (System.nanoTime() - last > TimeUnit.SECONDS.toNanos(4)) throw new IOException("No camera frames");
                int index = encoder.dequeueOutputBuffer(info, 100000);
                List<byte[]> units = new ArrayList<>();
                boolean key = false;
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat format = encoder.getOutputFormat();
                    for (String name : new String[]{"csd-0", "csd-1"}) {
                        ByteBuffer data = format.getByteBuffer(name);
                        if (data != null) units.addAll(H264.split(bytes(data)));
                    }
                } else if (index >= 0) {
                    try {
                        if (info.size > 0) {
                            units = H264.split(bytes(encoder.getOutputBuffer(index)));
                            key = (info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0;
                        }
                    } finally {
                        encoder.releaseOutputBuffer(index, false);
                    }
                } else continue;

                boolean video = false;
                for (byte[] nal : units) {
                    int type = nal[0] & 31;
                    if (type == 7) sps = nal;
                    if (type == 8) pps = nal;
                    if (type == 5) key = true;
                    if (type == 1 || type == 5) video = true;
                }
                if (!video || sps == null || pps == null) continue;
                if (!streaming) {
                    feed.format(Base64.encodeToString(sps, Base64.NO_WRAP) + "," + Base64.encodeToString(pps, Base64.NO_WRAP));
                    streaming = true;
                }
                last = System.nanoTime();
                feed.frame(info.presentationTimeUs, units, key);
            }
        }

        void close() {
            synchronized (this) { closed = true; }
            if (capture != null) capture.close();
            if (device != null) device.close();
            if (surface != null) surface.release();
            if (encoder != null) encoder.release();
        }
    }
}
