package com.example.app;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** HTTP client. The java.net / javax anchors (HttpURLConnection,
 *  setRequestProperty("Authorization", ...)) are references R8 cannot rename, so
 *  they are exactly the semantic hints the Phase 2 model keys off. */
public class NetworkManager {
    private final URL endpoint;          // private -> scoped rename
    private int timeoutMillis = 15000;   // private -> scoped rename

    public NetworkManager(URL endpoint) {
        this.endpoint = endpoint;
    }

    public void setTimeout(int millis) { this.timeoutMillis = millis; }

    // public -> global rename; called cross-class from Main
    public int sendAuthRequest(String authToken, String signature) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) endpoint.openConnection();
        conn.setConnectTimeout(timeoutMillis);
        conn.setRequestMethod("POST");
        conn.setRequestProperty("Authorization", "Bearer " + authToken);
        conn.setRequestProperty("X-Signature", signature);
        conn.setDoOutput(true);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(buildBody(authToken).getBytes(StandardCharsets.UTF_8));
        }
        return conn.getResponseCode();
    }

    // private helper -> scoped rename
    private String buildBody(String token) {
        return "{\"token\":\"" + token + "\"}";
    }
}
