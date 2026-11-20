package @PKG@.runtime.cobol;

import java.nio.charset.StandardCharsets;
import java.util.List;

/** STRING, UNSTRING and INSPECT as GnuCOBOL runs them. Pointers are 1-based, as in COBOL. INSPECT takes one
 *  TALLYING or REPLACING clause per call: a statement with several clauses is several calls, in order. */
public final class Strings {
    private Strings() {}

    /** A sending item of STRING: its text, cut before the first `delimitedBy` (null = DELIMITED BY SIZE). */
    public record Part(String text, String delimitedBy) {
        public static Part size(String text) { return new Part(text, null); }
        public static Part size(Area a) { return new Part(a.string(), null); }
        public static Part by(String text, String delimiter) { return new Part(text, delimiter); }
        public static Part by(Area a, String delimiter) { return new Part(a.string(), delimiter); }
    }

    public record StringResult(int pointer, boolean overflow) {}

    public static StringResult string(Area into, int pointer, Part... parts) {
        int n = into.length();
        int p = pointer;
        if (p < 1 || p > n) return new StringResult(p, true);
        for (Part part : parts) {
            String t = part.text();
            if (part.delimitedBy() != null) {
                int k = t.indexOf(part.delimitedBy());
                if (k >= 0) t = t.substring(0, k);
            }
            byte[] b = t.getBytes(StandardCharsets.ISO_8859_1);
            for (byte x : b) {
                if (p > n) return new StringResult(p, true);
                into.put(p - 1, x);
                p++;
            }
        }
        return new StringResult(p, false);
    }

    public record Delim(String text, boolean all) {
        public static Delim of(String text) { return new Delim(text, false); }
        public static Delim all(String text) { return new Delim(text, true); }
    }

    /** A receiving item of UNSTRING; pic null = alphanumeric. */
    public record Target(Area area, Pic pic) {
        public static Target of(Area a) { return new Target(a, null); }
        public static Target of(Area a, Pic p) { return new Target(a, p); }
    }

    /** delimiters[i] / counts[i]: what DELIMITER IN and COUNT IN of target i receive (null: target not reached). */
    public record UnstringResult(String[] delimiters, int[] counts, int pointer, int tally, boolean overflow) {}

    public static UnstringResult unstring(Area src, int pointer, List<Delim> delims, Target... targets) {
        String s = src.string();
        int n = s.length();
        int p = pointer;
        String[] dl = new String[targets.length];
        int[] cnt = new int[targets.length];
        int tally = 0;
        if (p < 1 || p > n) return new UnstringResult(dl, cnt, p, 0, true);
        for (int i = 0; i < targets.length; i++) {
            if (p > n) break;
            int best = -1;
            Delim hit = null;
            for (Delim d : delims) {
                int k = s.indexOf(d.text(), p - 1);
                if (k >= 0 && (best < 0 || k < best)) { best = k; hit = d; }
            }
            String piece;
            if (hit == null) {
                piece = s.substring(p - 1);
                dl[i] = "";
                p = n + 1;
            } else {
                piece = s.substring(p - 1, best);
                dl[i] = hit.text();
                p = best + hit.text().length() + 1;
                if (hit.all()) while (s.startsWith(hit.text(), p - 1)) p += hit.text().length();
            }
            cnt[i] = piece.length();
            Target t = targets[i];
            if (t.pic() == null || t.pic().category == Pic.Category.ALPHANUMERIC) Text.set(t.area(), t.pic(), piece);
            else Move.move(Area.text(piece), Pic.of("PIC X(" + Math.max(1, piece.length()) + ")"), t.area(), t.pic());
            tally++;
        }
        return new UnstringResult(dl, cnt, p, tally, p <= n);
    }

    private static int[] region(String s, String before, String after) {
        int start = 0, end = s.length();
        if (after != null) {
            int k = s.indexOf(after);
            if (k < 0) return new int[] {0, 0};
            start = k + after.length();
        }
        if (before != null) {
            int k = s.indexOf(before, start);
            if (k >= 0) end = k;
        }
        return new int[] {start, end};
    }

    /** INSPECT TALLYING FOR ALL x | LEADING x | CHARACTERS [BEFORE/AFTER INITIAL ...] (null = no phrase). */
    public static int tally(Area a, String mode, String what, String before, String after) {
        String s = a.string();
        int[] r = region(s, before, after);
        switch (mode) {
            case "CHARACTERS" -> { return r[1] - r[0]; }
            case "ALL" -> {
                int c = 0;
                for (int i = r[0]; i + what.length() <= r[1]; ) {
                    if (s.startsWith(what, i)) { c++; i += what.length(); } else i++;
                }
                return c;
            }
            case "LEADING" -> {
                int c = 0;
                for (int i = r[0]; i + what.length() <= r[1] && s.startsWith(what, i); i += what.length()) c++;
                return c;
            }
            default -> throw new IllegalArgumentException("INSPECT TALLYING " + mode);
        }
    }

    /** INSPECT REPLACING ALL | LEADING | FIRST x BY y, or CHARACTERS BY y [BEFORE/AFTER INITIAL ...]. */
    public static void replace(Area a, String mode, String what, String by, String before, String after) {
        StringBuilder s = new StringBuilder(a.string());
        int[] r = region(s.toString(), before, after);
        if (mode.equals("CHARACTERS")) {
            for (int i = r[0]; i < r[1]; i++) s.setCharAt(i, by.charAt(0));
        } else {
            for (int i = r[0]; i + what.length() <= r[1]; ) {
                if (s.indexOf(what, i) == i) {
                    s.replace(i, i + what.length(), by);
                    i += what.length();
                    if (mode.equals("FIRST")) break;
                } else if (mode.equals("LEADING")) {
                    break;
                } else {
                    i++;
                }
            }
        }
        Text.set(a, s.toString());
    }

    /** INSPECT CONVERTING from TO to [BEFORE/AFTER INITIAL ...]. */
    public static void convert(Area a, String from, String to, String before, String after) {
        StringBuilder s = new StringBuilder(a.string());
        int[] r = region(s.toString(), before, after);
        for (int i = r[0]; i < r[1]; i++) {
            int k = from.indexOf(s.charAt(i));
            if (k >= 0) s.setCharAt(i, to.charAt(k));
        }
        Text.set(a, s.toString());
    }
}
