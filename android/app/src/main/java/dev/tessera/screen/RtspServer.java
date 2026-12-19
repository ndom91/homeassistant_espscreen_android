package dev.tessera.screen;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.Closeable;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static java.nio.charset.StandardCharsets.US_ASCII;

/** Tessera Video's single H.264 track. RTSP and interleaved RTP share one authenticated TCP connection per viewer. */
final class RtspServer implements Closeable {
    interface Source {
        void capture(Feed feed) throws Exception;
    }

    interface Feed {
        boolean wanted();
        void format(String parameterSets);
        void frame(long ptsUs, List<byte[]> units, boolean key);
    }

    private static final String REALM = "Tessera";
    private static final Pattern FIELD = Pattern.compile("(\\w+)=\"([^\"]*)\"");
    private static final Pattern CHANNEL = Pattern.compile("interleaved=(\\d+)-(\\d+)", Pattern.CASE_INSENSITIVE);
    private final String ha1;
    private final Source source;
    private final Set<Client> clients = new HashSet<>();
    private final ExecutorService camera = Executors.newSingleThreadExecutor();
    private ServerSocket listener;
    private Stream stream;
    private boolean closed;

    RtspServer(String password, Source source) {
        if (password.isEmpty()) throw new IllegalArgumentException("Unpaired");
        this.ha1 = md5("tessera:" + REALM + ":" + password);
        this.source = source;
    }

    void serve(InetSocketAddress address) throws IOException {
        try (ServerSocket server = new ServerSocket()) {
            synchronized (this) {
                if (closed) return;
                listener = server;
                server.setReuseAddress(true);
                server.bind(address);
            }
            for (;;) {
                Socket socket = server.accept();
                synchronized (this) {
                    if (closed || clients.size() >= 5) {
                        socket.close();
                        continue;
                    }
                    Client client = new Client(socket);
                    clients.add(client);
                    new Thread(client, "Video RTSP").start();
                }
            }
        } catch (IOException error) {
            synchronized (this) {
                if (!closed) throw error;
            }
        } finally {
            close();
        }
    }

    @Override public synchronized void close() {
        closed = true;
        closeQuietly(listener);
        for (Client client : clients) closeQuietly(client.socket);
        stream = null;
        camera.shutdown();
        notifyAll();
    }

    private static void closeQuietly(Closeable socket) {
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) { }
    }

    // One encoder for all viewers. A stalled socket must never block the encoder or another viewer.
    private final class Stream implements Feed, Runnable {
        final Set<Client> viewers = new HashSet<>();
        String params;

        @Override public boolean wanted() {
            synchronized (RtspServer.this) {
                return stream == this;
            }
        }

        @Override public void format(String parameterSets) {
            synchronized (RtspServer.this) {
                params = parameterSets;
                RtspServer.this.notifyAll();
            }
        }

        @Override public void frame(long ptsUs, List<byte[]> units, boolean key) {
            synchronized (RtspServer.this) {
                if (stream != this) return;
                for (Client viewer : viewers) {
                    if (!viewer.playing || (!viewer.started && !key)) continue;
                    viewer.started = true;
                    if (!viewer.frames.offer(new Frame(ptsUs, units))) closeQuietly(viewer.socket);
                }
            }
        }

        @Override public void run() {
            try {
                if (wanted()) source.capture(this);
            } catch (Exception failed) {
                // The device reports the camera error. Disconnect so Home Assistant can retry.
            } finally {
                synchronized (RtspServer.this) {
                    if (stream == this) stream = null;
                    for (Client viewer : viewers) closeQuietly(viewer.socket);
                    RtspServer.this.notifyAll();
                }
            }
        }
    }

    private static final class Frame {
        final long ptsUs;
        final List<byte[]> units;

        Frame(long ptsUs, List<byte[]> units) {
            this.ptsUs = ptsUs;
            this.units = units;
        }
    }

    private final class Client implements Runnable {
        final Socket socket;
        final String nonce = UUID.randomUUID().toString();
        final String session = UUID.randomUUID().toString().replace("-", "");
        final ArrayBlockingQueue<Frame> frames = new ArrayBlockingQueue<>(8);
        Stream subscribed;
        OutputStream out;
        int channel = -1;
        volatile boolean playing;
        boolean started;
        int cseq;

        Client(Socket socket) {
            this.socket = socket;
        }

        @Override public void run() {
            try {
                socket.setSoTimeout(10000);
                socket.setTcpNoDelay(true);
                DataInputStream in = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
                out = new BufferedOutputStream(socket.getOutputStream(), 32768);
                while (request(in)) { /* keepalives and TEARDOWN, also during PLAY */ }
            } catch (IOException | InterruptedException | NumberFormatException disconnected) {
                // A closed player, timeout or malformed request ends just this session.
            } finally {
                closeQuietly(socket);
                synchronized (RtspServer.this) {
                    clients.remove(this);
                    if (subscribed != null) {
                        subscribed.viewers.remove(this);
                        if (stream == subscribed && subscribed.viewers.isEmpty()) stream = null;
                    }
                }
            }
        }

        private boolean request(DataInputStream in) throws IOException, InterruptedException {
            int first = in.readUnsignedByte();
            if (first == '$') {
                in.readUnsignedByte();
                skip(in, in.readUnsignedShort()); // Interleaved RTCP
                return true;
            }
            String[] request = ((char) first + line(in)).split(" ", 3);
            if (request.length != 3 || !request[2].equals("RTSP/1.0")) return false;
            Map<String, String> headers = new HashMap<>();
            for (int count = 0; ; count++) {
                String line = line(in);
                if (line.isEmpty()) break;
                int colon = line.indexOf(':');
                if (count >= 32 || colon < 1) return false;
                headers.put(line.substring(0, colon).toLowerCase(Locale.US), line.substring(colon + 1).trim());
            }
            if (headers.containsKey("content-length")) skip(in, Integer.parseInt(headers.get("content-length")));
            cseq = Integer.parseInt(headers.get("cseq"));
            String method = request[0];
            if (method.equals("OPTIONS")) {
                return reply("200 OK", "Public: OPTIONS, DESCRIBE, SETUP, PLAY, GET_PARAMETER, TEARDOWN\r\n", "");
            }
            if (!authorized(headers.get("authorization"), method, request[1])) {
                return reply("401 Unauthorized", "WWW-Authenticate: Digest realm=\"" + REALM
                        + "\", nonce=\"" + nonce + "\"\r\n", "");
            }
            String sessionHeader = "Session: " + session + ";timeout=60\r\n";
            switch (method) {
                case "DESCRIBE":
                    String params = subscribe();
                    if (params == null) {
                        reply("503 Service Unavailable", "", "");
                        return false;
                    }
                    return reply("200 OK", "Content-Type: application/sdp\r\n",
                            "v=0\r\no=- 0 0 IN IP4 0.0.0.0\r\ns=Tessera\r\nt=0 0\r\na=control:*\r\n"
                            + "m=video 0 RTP/AVP 96\r\nc=IN IP4 0.0.0.0\r\na=rtpmap:96 H264/90000\r\n"
                            + "a=fmtp:96 packetization-mode=1;sprop-parameter-sets=" + params
                            + "\r\na=control:trackID=0\r\n");
                case "SETUP":
                    if (subscribed == null || playing) return reply("455 Method Not Valid in This State", "", "");
                    String transport = headers.get("transport");
                    if (transport == null || !transport.toUpperCase(Locale.US).startsWith("RTP/AVP/TCP"))
                        return reply("461 Unsupported Transport", "", "");
                    Matcher match = CHANNEL.matcher(transport);
                    if (!match.find() || Integer.parseInt(match.group(1)) > 254)
                        return reply("461 Unsupported Transport", "", "");
                    channel = Integer.parseInt(match.group(1));
                    return reply("200 OK", sessionHeader + "Transport: RTP/AVP/TCP;unicast;interleaved="
                            + channel + "-" + (channel + 1) + "\r\n", "");
                case "PLAY":
                    if (channel < 0 || playing) return reply("455 Method Not Valid in This State", "", "");
                    socket.setSoTimeout(75000);
                    reply("200 OK", sessionHeader, "");
                    playing = true;
                    new Thread(this::send, "Video RTP").start();
                    return true;
                case "GET_PARAMETER":
                    return reply("200 OK", sessionHeader, "");
                case "TEARDOWN":
                    reply("200 OK", sessionHeader, "");
                    return false;
                default:
                    return reply("405 Method Not Allowed", "", "");
            }
        }

        private String subscribe() throws InterruptedException {
            synchronized (RtspServer.this) {
                if (closed) return null;
                if (stream == null) {
                    stream = new Stream();
                    camera.execute(stream);
                }
                subscribed = stream;
                subscribed.viewers.add(this);
                long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(9);
                while (stream == subscribed && subscribed.params == null) {
                    long left = end - System.nanoTime();
                    if (left <= 0) break;
                    TimeUnit.NANOSECONDS.timedWait(RtspServer.this, left);
                }
                return subscribed.params;
            }
        }

        private boolean authorized(String header, String method, String uri) {
            if (header == null || !header.startsWith("Digest ")) return false;
            Matcher match = FIELD.matcher(header);
            Map<String, String> fields = new HashMap<>();
            while (match.find()) fields.put(match.group(1), match.group(2));
            if (!"tessera".equals(fields.get("username")) || !REALM.equals(fields.get("realm"))
                    || !nonce.equals(fields.get("nonce")) || !uri.equals(fields.get("uri"))) return false;
            String response = fields.get("response");
            String expected = md5(ha1 + ":" + nonce + ":" + md5(method + ":" + uri));
            return response != null && MessageDigest.isEqual(expected.getBytes(US_ASCII), response.getBytes(US_ASCII));
        }

        private synchronized boolean reply(String status, String headers, String body) throws IOException {
            out.write(("RTSP/1.0 " + status + "\r\nCSeq: " + cseq + "\r\n" + headers
                    + "Content-Length: " + body.length() + "\r\n\r\n" + body).getBytes(US_ASCII));
            out.flush();
            return true;
        }

        private void send() {
            H264 packetizer = new H264(channel);
            try {
                while (!socket.isClosed()) {
                    Frame frame = frames.poll(5, TimeUnit.SECONDS);
                    if (frame == null) break;
                    synchronized (this) {
                        packetizer.write(out, frame.ptsUs, frame.units);
                        out.flush();
                    }
                }
            } catch (IOException | InterruptedException disconnected) {
                // Closing the socket also ends the control reader.
            } finally {
                closeQuietly(socket);
            }
        }
    }

    private static String line(DataInputStream in) throws IOException {
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < 4096; i++) {
            int ch = in.readUnsignedByte();
            if (ch == '\n') return text.toString();
            if (ch != '\r') text.append((char) ch);
        }
        throw new IOException("Header too long");
    }

    private static void skip(DataInputStream in, int bytes) throws IOException {
        if (bytes < 0 || bytes > 65535 || in.skipBytes(bytes) != bytes) throw new EOFException();
    }

    // RTSP Digest as used by go2rtc and FFmpeg.
    private static String md5(String value) {
        try {
            byte[] hash = MessageDigest.getInstance("MD5").digest(value.getBytes(US_ASCII));
            StringBuilder result = new StringBuilder(32);
            for (byte b : hash) result.append(Integer.toHexString((b & 255) | 256).substring(1));
            return result.toString();
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }
}
