package @PKG@.support;

/** Fixed-length text as the model states it (type text fixed, behavior.padding). */
public final class FixedText {
    private FixedText() {}

    /** Fit a value to a fixed length. padding: space-right (default), zero-left, none. */
    public static String fit(String v, int length, String padding) {
        String s = v == null ? "" : v;
        switch (padding == null ? "space-right" : padding) {
            case "zero-left":
                if (s.length() > length) return s.substring(s.length() - length);
                return "0".repeat(length - s.length()) + s;
            case "none":
                return s.length() > length ? s.substring(0, length) : s;
            default:
                if (s.length() > length) return s.substring(0, length);
                return s + " ".repeat(length - s.length());
        }
    }

    public static String spaces(int length) { return " ".repeat(length); }
}
