package com.example.store;

import java.util.HashMap;
import java.util.Map;

/** In-memory key/value cache backed by a FileStore. Mixes private state with
 *  public API, and delegates to FileStore (cross-class call graph). */
public class CacheManager {
    private final Map<String, String> entries = new HashMap<>();   // private
    private final FileStore store;                                  // private
    private int writeCount = 0;                                     // private

    public CacheManager(FileStore store) {
        this.store = store;
    }

    public void put(String key, String value) {   // public
        this.entries.put(key, value);
        this.writeCount++;
    }

    public String get(String key) {               // public
        return this.entries.get(key);
    }

    public void flushToDisk() throws Exception {   // public
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, String> e : this.entries.entrySet()) {
            sb.append(e.getKey()).append('=').append(e.getValue()).append('\n');
        }
        this.store.writeAll(sb.toString());
    }
}
