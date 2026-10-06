package com.example.app;

import java.security.MessageDigest;
import java.util.Base64;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/** Signing + hashing helper. Crypto anchors (Mac, SecretKeySpec, MessageDigest,
 *  Base64, "HmacSHA256", "SHA-256") strongly imply this class's purpose even
 *  though every declared name is obfuscated. */
public class CryptoUtil {
    private final byte[] secretKey;      // private -> scoped rename

    public CryptoUtil(String key) {
        this.secretKey = key.getBytes();
    }

    // public -> global rename; called cross-class from Main
    public String sign(String message) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(secretKey, "HmacSHA256"));
        return Base64.getEncoder().encodeToString(mac.doFinal(message.getBytes()));
    }

    // public -> global rename
    public String digest(String input) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        return Base64.getEncoder().encodeToString(md.digest(input.getBytes()));
    }
}
