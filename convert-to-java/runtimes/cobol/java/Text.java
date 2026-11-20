package @PKG@.runtime.cobol;

import java.nio.charset.StandardCharsets;

/** Alphanumeric items: one byte per character, padded with spaces or cut, on the right (left when JUSTIFIED). */
public final class Text {
    private Text() {}

    public static String get(Area a) { return a.string(); }

    public static void set(Area a, Pic p, String s) { set(a, s, p != null && p.justified); }

    public static void set(Area a, String s) { set(a, s, false); }

    static void set(Area a, String s, boolean right) {
        byte[] src = s.getBytes(StandardCharsets.ISO_8859_1);
        int n = a.length();
        byte[] b = new byte[n];
        java.util.Arrays.fill(b, (byte) ' ');
        if (right) {
            int k = Math.min(n, src.length);
            System.arraycopy(src, src.length - k, b, n - k, k);
        } else {
            System.arraycopy(src, 0, b, 0, Math.min(n, src.length));
        }
        a.bytes(b);
    }
}
