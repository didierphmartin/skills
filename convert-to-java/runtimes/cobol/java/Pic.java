package @PKG@.runtime.cobol;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** A COBOL elementary item's description, parsed from its source text ("PIC S9(9)V99 COMP-3"). */
public final class Pic {
    public enum Category { ALPHANUMERIC, NUMERIC, EDITED }
    public enum Storage { DISPLAY, PACKED, BINARY, NATIVE }

    public final String source;
    public final String picture;      // expanded: S9(3)V99 -> S999V99
    public final Category category;
    public final Storage storage;
    public final int digits;
    public final int scale;
    public final boolean signed;
    public final boolean justified;
    public final int length;          // bytes

    private static final Pattern USAGE = Pattern.compile(
            "\\b(COMP-3|PACKED-DECIMAL|COMP-4|COMP-5|COMPUTATIONAL-3|COMPUTATIONAL-5|COMPUTATIONAL|COMP|BINARY|DISPLAY)\\b");

    private Pic(String source) {
        this.source = source;
        String s = source.toUpperCase(Locale.ROOT).trim();
        s = s.replaceFirst("^(PICTURE|PIC)\\s+(IS\\s+)?", "");
        Storage st = Storage.DISPLAY;
        Matcher u = USAGE.matcher(s);
        if (u.find()) {
            String w = u.group(1);
            if (w.equals("COMP-3") || w.equals("PACKED-DECIMAL") || w.equals("COMPUTATIONAL-3")) st = Storage.PACKED;
            else if (w.equals("COMP-5") || w.equals("COMPUTATIONAL-5")) st = Storage.NATIVE;
            else if (!w.equals("DISPLAY")) st = Storage.BINARY;
        }
        this.justified = s.matches(".*\\bJUST(IFIED)?(\\s+RIGHT)?\\b.*");
        String body = s.split("\\s+")[0];
        if (body.endsWith(".")) body = body.substring(0, body.length() - 1);
        this.picture = expand(body);
        String p = picture;
        boolean onlyNumeric = p.matches("S?[9VP]+");
        boolean alnum = p.matches("[XA9]+") && (p.indexOf('X') >= 0 || p.indexOf('A') >= 0);
        this.category = onlyNumeric ? Category.NUMERIC : alnum ? Category.ALPHANUMERIC : Category.EDITED;
        this.storage = category == Category.NUMERIC ? st : Storage.DISPLAY;
        this.signed = p.startsWith("S");
        int d = 0, sc = 0;
        boolean frac = false;
        if (category == Category.EDITED) {
            String q = p.replace("CR", "").replace("DB", "");
            for (int i = 0; i < q.length(); i++) {
                char c = q.charAt(i);
                if (c == '.' || c == 'V') frac = true;
                else if (c == '9' || c == 'Z' || c == '*') { d++; if (frac) sc++; }
            }
            d += floating(q);
            sc += fracFloating(q);
        } else if (category == Category.NUMERIC) {
            for (char c : p.toCharArray()) {
                if (c == 'V') frac = true;
                else if (c == '9') { d++; if (frac) sc++; }
            }
        }
        this.digits = d;
        this.scale = sc;
        this.length = switch (category) {
            case ALPHANUMERIC -> p.length();
            case EDITED -> p.replace("V", "").length();
            case NUMERIC -> switch (storage) {
                case DISPLAY -> d;
                case PACKED -> d / 2 + 1;
                default -> d <= 4 ? 2 : d <= 9 ? 4 : 8;
            };
        };
    }

    /** Digit positions a floating string ($$$, +++, ---) adds: every one but the first. */
    static int floating(String q) {
        for (char f : new char[] {'$', '+', '-'}) {
            int n = 0;
            for (char c : q.toCharArray()) if (c == f) n++;
            if (n >= 2) return n - 1;
        }
        return 0;
    }

    private static int fracFloating(String q) {
        int dot = q.indexOf('.');
        if (dot < 0) return 0;
        int n = 0;
        for (char f : new char[] {'$', '+', '-'}) {
            int all = 0, after = 0;
            for (int i = 0; i < q.length(); i++) if (q.charAt(i) == f) { all++; if (i > dot) after++; }
            if (all >= 2) n += after;
        }
        return n;
    }

    static String expand(String body) {
        StringBuilder b = new StringBuilder();
        Matcher m = Pattern.compile("(CR|DB|.)(\\((\\d+)\\))?").matcher(body);
        while (m.find()) {
            int n = m.group(3) == null ? 1 : Integer.parseInt(m.group(3));
            b.append(m.group(1).repeat(n));
        }
        return b.toString();
    }

    public static Pic of(String source) {
        return new Pic(source);
    }

    public boolean isNumeric() { return category == Category.NUMERIC; }

    @Override public String toString() { return source; }
}
