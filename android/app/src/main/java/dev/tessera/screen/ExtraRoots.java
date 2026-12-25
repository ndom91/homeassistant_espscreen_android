package dev.tessera.screen;

import java.io.InputStream;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;

import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * The system's certificate authorities and a few more. A tablet without system updates keeps the authorities of the year
 * it was made, and GitHub's certificates now end in younger ones, so the app could never update itself there. A chain is
 * accepted when either set accepts it, with every check Android itself makes; host names are checked as always.
 */
final class ExtraRoots {
    private ExtraRoots() {}

    /** @param pem the extra authorities, one certificate after the other */
    static SSLSocketFactory socketFactory(InputStream pem) throws Exception {
        KeyStore extra = KeyStore.getInstance(KeyStore.getDefaultType());
        extra.load(null, null);
        int n = 0;
        for (Certificate root : CertificateFactory.getInstance("X.509").generateCertificates(pem)) {
            extra.setCertificateEntry("root" + n++, root);
        }
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, new TrustManager[] {new Either(manager(null), manager(extra))}, null);
        return context.getSocketFactory();
    }

    /** The platform's own checks against the authorities in `roots`, or against the system's for null. */
    private static X509TrustManager manager(KeyStore roots) throws GeneralSecurityException {
        TrustManagerFactory factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        factory.init(roots);
        for (TrustManager manager : factory.getTrustManagers()) {
            if (manager instanceof X509TrustManager) {
                return (X509TrustManager) manager;
            }
        }
        throw new GeneralSecurityException("no X.509 trust manager");
    }

    private static final class Either implements X509TrustManager {
        private final X509TrustManager system;
        private final X509TrustManager extra;

        Either(X509TrustManager system, X509TrustManager extra) {
            this.system = system;
            this.extra = extra;
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            try {
                system.checkServerTrusted(chain, authType);
            } catch (CertificateException unknown) {
                extra.checkServerTrusted(chain, authType);
            }
        }

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            system.checkClientTrusted(chain, authType);
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return system.getAcceptedIssuers();
        }
    }
}
