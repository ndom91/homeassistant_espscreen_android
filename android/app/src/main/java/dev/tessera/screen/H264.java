package dev.tessera.screen;

import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Random;

/** One MediaCodec access unit goes out as one RTP timestamp, with the marker on its last packet (RFC 6184). */
final class H264 {
    private static final int PAYLOAD = 1200;
    private final byte[] header = new byte[18];
    private int sequence;

    H264(int channel) {
        Random random = new Random();
        sequence = random.nextInt(65536);
        header[0] = '$';
        header[1] = (byte) channel;
        header[4] = (byte) 0x80;
        putInt(12, random.nextInt());
    }

    private void putInt(int offset, int value) {
        for (int i = 3; i >= 0; i--) {
            header[offset + i] = (byte) value;
            value >>>= 8;
        }
    }

    // Android AVC buffers use Annex B. Some encoders return a single raw NAL or four-byte length prefixes.
    static List<byte[]> split(byte[] data) {
        List<byte[]> units = new ArrayList<>();
        int pos = 0;
        while (pos + 4 < data.length) {
            int length = (data[pos] & 255) << 24 | (data[pos + 1] & 255) << 16
                    | (data[pos + 2] & 255) << 8 | (data[pos + 3] & 255);
            if (length <= 0 || length > data.length - pos - 4) break;
            pos += 4;
            units.add(Arrays.copyOfRange(data, pos, pos + length));
            pos += length;
        }
        if (pos == data.length) return units;
        units.clear();
        int start = -1;
        for (int i = 2; i < data.length; i++) {
            if (data[i] == 1 && data[i - 1] == 0 && data[i - 2] == 0) {
                int end = i - 2;
                if (end > 0 && data[end - 1] == 0) end--;
                if (start >= 0 && end > start) units.add(Arrays.copyOfRange(data, start, end));
                start = i + 1;
                i += 2;
            }
        }
        if (start >= 0) {
            if (start < data.length) units.add(Arrays.copyOfRange(data, start, data.length));
            return units;
        }
        units.add(data);
        return units;
    }

    void write(OutputStream out, long ptsUs, List<byte[]> units) throws IOException {
        putInt(8, (int) (ptsUs * 9 / 100));
        for (int i = 0; i < units.size(); i++) {
            byte[] nal = units.get(i);
            boolean fragment = nal.length > PAYLOAD;
            int offset = fragment ? 1 : 0;
            while (offset < nal.length) {
                int size = Math.min(nal.length - offset, PAYLOAD - (fragment ? 2 : 0));
                boolean last = offset + size == nal.length;
                int length = 12 + size + (fragment ? 2 : 0);
                header[2] = (byte) (length >> 8);
                header[3] = (byte) length;
                header[5] = (byte) (96 | (last && i == units.size() - 1 ? 128 : 0));
                header[6] = (byte) (sequence >> 8);
                header[7] = (byte) sequence++;
                if (fragment) {
                    header[16] = (byte) ((nal[0] & 0xe0) | 28);
                    header[17] = (byte) ((nal[0] & 31) | (offset == 1 ? 128 : 0) | (last ? 64 : 0));
                }
                out.write(header, 0, fragment ? 18 : 16);
                out.write(nal, offset, size);
                offset += size;
            }
        }
    }
}
