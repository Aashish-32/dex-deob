package com.example.store;

import java.io.File;

/** Entry point for the storage sample. Kept un-obfuscated by the R8 rules. */
public class Main {
    public static void main(String[] args) throws Exception {
        FileStore store = new FileStore(new File("cache.db"));
        CacheManager cache = new CacheManager(store);
        cache.put("session", "abc-123");
        cache.flushToDisk();
        System.out.println("loaded=" + cache.get("session"));
    }
}
