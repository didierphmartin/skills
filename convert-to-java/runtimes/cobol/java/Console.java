package @PKG@.runtime.cobol;

import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;

/** DISPLAY: each item's bytes in order, then a line end, on stdout (or stderr: UPON SYSERR). Items are Strings
 *  (literals, already-formatted text) or Areas (their bytes as stored); use Num.display for numeric items. */
public final class Console {
    private Console() {}

    private static OutputStream out = System.out;
    private static OutputStream err = System.err;

    public static synchronized void streams(OutputStream o, OutputStream e) { out = o; err = e; }

    public static synchronized void reset() { out = System.out; err = System.err; }

    public static void display(Object... items) { write(out, items); }

    public static void displayErr(Object... items) { write(err, items); }

    private static synchronized void write(OutputStream s, Object... items) {
        try {
            for (Object x : items) {
                s.write(x instanceof Area a ? a.bytes() : String.valueOf(x).getBytes(StandardCharsets.ISO_8859_1));
            }
            s.write('\n');
            s.flush();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
