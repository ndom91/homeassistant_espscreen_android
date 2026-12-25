package dev.tessera.screen;

import com.sun.net.httpserver.HttpsConfigurator;
import com.sun.net.httpserver.HttpsServer;

import java.io.FileInputStream;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URL;
import java.security.KeyStore;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;

/** Asks a server of its own (args: its PKCS12, then the PEM of extra authorities) and prints what came of it. */
public final class RootsFixture {
    public static void main(String[] args) throws Exception {
        KeyStore identity = KeyStore.getInstance("PKCS12");
        try (InputStream in = new FileInputStream(args[0])) {
            identity.load(in, "test".toCharArray());
        }
        KeyManagerFactory keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        keys.init(identity, "test".toCharArray());
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(keys.getKeyManagers(), null, null);
        HttpsServer server = HttpsServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.setHttpsConfigurator(new HttpsConfigurator(context));
        server.createContext("/", exchange -> {
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        server.start();
        try (InputStream roots = new FileInputStream(args[1])) {
            HttpsURLConnection connection = (HttpsURLConnection)
                    new URL("https://localhost:" + server.getAddress().getPort() + "/").openConnection();
            connection.setSSLSocketFactory(ExtraRoots.socketFactory(roots));
            System.out.println(connection.getResponseCode());
        } catch (javax.net.ssl.SSLException refused) {
            System.out.println("refused");
        } finally {
            server.stop(0);
        }
    }
}
