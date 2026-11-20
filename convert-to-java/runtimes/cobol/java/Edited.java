package @PKG@.runtime.cobol;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;

/** Numeric-edited pictures: formatting a value (MOVE to an edited item) and reading one back (de-editing). */
public final class Edited {
    private Edited() {}

    public static String format(Pic p, BigDecimal v) {
        String pic = p.picture.replace("V", "");
        List<String> t = new ArrayList<>();
        for (int i = 0; i < pic.length(); i++) {
            if (pic.startsWith("CR", i) || pic.startsWith("DB", i)) { t.add(pic.substring(i, i + 2)); i++; }
            else t.add(String.valueOf(pic.charAt(i)));
        }
        char fl = 0;
        for (char f : new char[] {'$', '+', '-'}) {
            long n = t.stream().filter(x -> x.equals(String.valueOf(f))).count();
            if (n >= 2) fl = f;
        }
        boolean neg = v.signum() < 0;
        BigInteger u = v.abs().setScale(p.scale, RoundingMode.DOWN).unscaledValue().mod(BigInteger.TEN.pow(p.digits));
        String digits = u.toString();
        digits = "0".repeat(p.digits - digits.length()) + digits;
        boolean zero = u.signum() == 0;
        boolean star = t.contains("*");
        boolean anyNine = t.contains("9");
        boolean blankAll = zero && !anyNine;
        char fill = star ? '*' : ' ';
        StringBuilder out = new StringBuilder();
        List<Integer> floatSlots = new ArrayList<>();
        int di = 0, firstSig = -1;
        boolean started = false, firstFloat = true;
        for (String x : t) {
            int pos = out.length();
            switch (x) {
                case "9" -> { out.append(digits.charAt(di++)); started = true; if (firstSig < 0) firstSig = pos; }
                case "Z", "*" -> {
                    char d = digits.charAt(di++);
                    if (!started && d == '0') out.append(x.equals("*") ? '*' : ' ');
                    else { out.append(d); started = true; if (firstSig < 0) firstSig = pos; }
                }
                case ".", "," , "B", "0", "/" -> {
                    char lit = x.equals("B") ? ' ' : x.charAt(0);
                    if (x.equals(".")) {
                        if (!started && (fl != 0 || !anyNine) && !blankAll && di < p.digits) {
                            out.append('.'); started = true;
                        } else out.append(blankAll ? fill : '.');
                        if (!blankAll) started = true;
                    } else if (started) out.append(lit);
                    else { out.append(fill); if (fl != 0 && !floatSlots.isEmpty()) floatSlots.add(pos); }
                }
                case "CR", "DB" -> out.append(neg && !zero ? x : "  ");
                default -> {
                    char c = x.charAt(0);
                    if (c == fl) {
                        if (firstFloat) { out.append(' '); floatSlots.add(pos); firstFloat = false; }
                        else {
                            char d = digits.charAt(di++);
                            if (!started && d == '0') { out.append(' '); floatSlots.add(pos); }
                            else { out.append(d); started = true; if (firstSig < 0) firstSig = pos; }
                        }
                    } else if (c == '+') out.append(neg && !zero ? '-' : '+');
                    else if (c == '-') out.append(neg && !zero ? '-' : ' ');
                    else out.append(c);  // a fixed currency sign or another literal
                }
            }
        }
        if (fl != 0 && !floatSlots.isEmpty()) {
            char sym = fl == '$' ? '$' : fl == '+' ? (neg && !zero ? '-' : '+') : (neg && !zero ? '-' : ' ');
            int at = -1;
            for (int s : floatSlots) if (firstSig < 0 || s < firstSig) at = s;
            if (blankAll) at = -1;
            if (at >= 0) out.setCharAt(at, sym);
        }
        if (blankAll) {
            for (int i = 0; i < out.length(); i++) if (out.charAt(i) != '.' || !star) out.setCharAt(i, fill);
        }
        return out.toString();
    }

    /** De-editing: the digits of an edited item, negative when it shows -, CR or DB. */
    public static BigDecimal value(Pic p, String text) {
        StringBuilder d = new StringBuilder();
        for (char c : text.toCharArray()) if (c >= '0' && c <= '9') d.append(c);
        boolean neg = text.contains("-") || text.contains("CR") || text.contains("DB");
        BigInteger u = d.length() == 0 ? BigInteger.ZERO : new BigInteger(d.toString());
        return new BigDecimal(neg ? u.negate() : u, p.scale);
    }
}
