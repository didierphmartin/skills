package @PKG@.runtime.cobol;

import java.math.BigDecimal;
import java.math.BigInteger;

/** MOVE between elementary items, by the categories of source and target (group moves: Area.moveFrom). */
public final class Move {
    private Move() {}

    public static void move(Area src, Pic sp, Area dst, Pic dp) {
        switch (dp.category) {
            case ALPHANUMERIC -> Text.set(dst, dp, asText(src, sp));
            case NUMERIC -> Num.set(dst, dp, asNumber(src, sp));
            case EDITED -> Text.set(dst, Edited.format(dp, asNumber(src, sp)));
        }
    }

    /** MOVE of a numeric value (a literal or an expression's result) to an item of any category. */
    public static void move(BigDecimal v, Area dst, Pic dp) {
        switch (dp.category) {
            case ALPHANUMERIC -> Text.set(dst, dp, v.abs().toBigInteger().toString());
            case NUMERIC -> Num.set(dst, dp, v);
            case EDITED -> Text.set(dst, Edited.format(dp, v));
        }
    }

    /** MOVE of a text literal. */
    public static void move(String s, Area dst, Pic dp) {
        if (dp.category == Pic.Category.ALPHANUMERIC) Text.set(dst, dp, s);
        else move(Area.text(s), Pic.of("PIC X(" + Math.max(1, s.length()) + ")"), dst, dp);
    }

    static String asText(Area src, Pic sp) {
        if (sp.category != Pic.Category.NUMERIC) return src.string();
        BigInteger u = Num.get(src, sp).unscaledValue().abs();
        String d = u.toString();
        return "0".repeat(Math.max(0, sp.digits - d.length())) + d;
    }

    /** An alphanumeric item read as a number, as GnuCOBOL moves it: a '+' or '-' first (after spaces) is the
     *  sign, every digit counts wherever it stands, the first '.' starts the fraction, anything else is skipped. */
    static BigDecimal textNumber(String s) {
        StringBuilder digits = new StringBuilder();
        int scale = 0;
        boolean neg = false, frac = false, first = true;
        for (char c : s.toCharArray()) {
            if (first && c == ' ') continue;
            if (first && (c == '-' || c == '+')) { neg = c == '-'; first = false; continue; }
            first = false;
            if (c >= '0' && c <= '9') { digits.append(c); if (frac) scale++; }
            else if (c == '.' && !frac) frac = true;
        }
        BigInteger u = digits.length() == 0 ? BigInteger.ZERO : new BigInteger(digits.toString());
        return new BigDecimal(neg ? u.negate() : u, scale);
    }

    static BigDecimal asNumber(Area src, Pic sp) {
        return switch (sp.category) {
            case NUMERIC -> Num.get(src, sp);
            case EDITED -> Edited.value(sp, src.string());
            case ALPHANUMERIC -> textNumber(src.string());
        };
    }
}
