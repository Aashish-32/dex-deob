package com.example.app;

import java.net.URL;

/** Entry point — kept un-obfuscated by the R8 rules so there is a reachable
 *  root. Everything it transitively uses gets renamed, giving us a realistic
 *  obfuscated DEX plus a mapping.txt that names every identifier. */
public class Main {
    public static void main(String[] args) throws Exception {
        UserSession session = new UserSession("alice", "s3cr3t-token");
        NetworkManager network = new NetworkManager(new URL("https://api.example.com/v1"));
        CryptoUtil crypto = new CryptoUtil(session.getToken());

        String signed = crypto.sign(session.getUserName());
        int status = network.sendAuthRequest(session.getToken(), signed);
        System.out.println("status=" + status + " digest=" + crypto.digest(signed));
    }
}
