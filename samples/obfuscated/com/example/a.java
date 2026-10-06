package com.example;

import java.net.HttpURLConnection;
import java.net.URL;

/* Obfuscated sample mirroring the proposal deck's running example.
 * Ground truth: a = NetworkManager, b = sendAuthRequest, c = authToken, d = endpoint */
public class a {
    private String c;
    private URL d;

    public a(String c, URL d) {
        this.c = c;
        this.d = d;
    }

    public String b(String c) {
        try {
            HttpURLConnection conn = (HttpURLConnection) this.d.openConnection();
            conn.setRequestProperty("Authorization", c);
            conn.setRequestMethod("GET");
            int code = conn.getResponseCode();
            return "status:" + code;
        } catch (Exception e) {
            return null;
        }
    }
}
