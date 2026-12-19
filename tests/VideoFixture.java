package dev.tessera.screen;

import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;

/** A loopback-only server for the real RTSP clients, fed by an Annex B test pattern with AUDs instead of a camera. */
public final class VideoFixture {
    public static void main(String[] args) throws Exception {
        List<List<byte[]>> frames = new ArrayList<>();
        String sps = null, pps = null;
        for (byte[] unit : H264.split(Files.readAllBytes(Paths.get(args[0])))) {
            int type = unit[0] & 31;
            if (type == 9) frames.add(new ArrayList<>());
            if (type == 7) sps = Base64.getEncoder().encodeToString(unit);
            if (type == 8) pps = Base64.getEncoder().encodeToString(unit);
            // Exercise the same SDP-only codec configuration as Android's separate csd-0 and csd-1 buffers.
            if (type != 7 && type != 8) frames.get(frames.size() - 1).add(unit);
        }
        if (sps == null || pps == null) throw new AssertionError();
        String params = sps + "," + pps;
        RtspServer server = new RtspServer("fixture", feed -> {
            System.out.println("open");
            feed.format(params);
            for (int i = 0; feed.wanted(); i++) {
                List<byte[]> units = frames.get(i % frames.size());
                feed.frame(100000L * i, units, units.stream().anyMatch(unit -> (unit[0] & 31) == 5));
                Thread.sleep(100);
            }
            System.out.println("close");
        });
        server.serve(new InetSocketAddress("127.0.0.1", Integer.parseInt(args[1])));
    }
}
