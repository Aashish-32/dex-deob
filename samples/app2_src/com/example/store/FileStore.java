package com.example.store;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;

/** File-backed persistence. Strong java.io anchors (File, FileWriter,
 *  BufferedReader) make this class recoverable from its body alone. */
public class FileStore {
    private final File target;    // private

    public FileStore(File target) {
        this.target = target;
    }

    public void writeAll(String contents) throws Exception {   // public
        try (FileWriter writer = new FileWriter(this.target)) {
            writer.write(contents);
        }
    }

    public String readLine() throws Exception {                // public
        try (BufferedReader reader = new BufferedReader(new FileReader(this.target))) {
            return reader.readLine();
        }
    }
}
