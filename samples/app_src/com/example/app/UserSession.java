package com.example.app;

/** Simple data holder. Fewer SDK anchors here, so it is the hardest class for
 *  the model — a good test of whether call-graph context (used by Main, passes
 *  its token to NetworkManager/CryptoUtil) is enough to recover names. */
public class UserSession {
    private final String userName;   // private -> scoped rename
    private final String token;      // private -> scoped rename

    public UserSession(String userName, String token) {
        this.userName = userName;
        this.token = token;
    }

    public String getUserName() { return userName; }   // public -> global rename
    public String getToken() { return token; }         // public -> global rename
}
