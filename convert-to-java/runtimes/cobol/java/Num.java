package @PKG@.runtime.cobol;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;

/** Numeric items: read and write a value in its storage (display with an EBCDIC overpunch sign, packed,
 *  binary big-endian, native little-endian). Writing truncates as MOVE does: the fraction past the scale, the
 *  high-order digits past the PICTURE (binary: past its bytes, as GnuCOBOL -std=ibm does). */
public final class Num {
    private Num() {}

    private static final String POS = "{ABCDEFGHI";
    private static final String NEG = "}JKLMNOPQR";

    public static BigDecimal get(Area a, Pic p) {
        BigInteger u = switch (p.storage) {
            case DISPLAY -> zonedGet(a, p);
            case PACKED -> packedGet(a);
            case BINARY -> binaryGet(a, p, false);
            case NATIVE -> binaryGet(a, p, true);
        };
        return new BigDecimal(u, p.scale);
    }

    public static void set(Area a, Pic p, BigDecimal v) {
        BigInteger u = v.setScale(p.scale, RoundingMode.DOWN).unscaledValue();
        if (!p.signed) u = u.abs();
        switch (p.storage) {
            case DISPLAY -> zonedSet(a, p, u);
            case PACKED -> packedSet(a, p, u);
            case BINARY -> binarySet(a, u, false);
            case NATIVE -> binarySet(a, u, true);
        }
    }

    public static void set(Area a, Pic p, long v) { set(a, p, BigDecimal.valueOf(v)); }

    /** What DISPLAY prints for a numeric item, as GnuCOBOL does: display storage shows its digits with a trailing
     *  sign when signed; packed shows a leading sign when signed; binary shows the digits a value of its byte size
     *  can have (5, 10 or 20) with a leading sign when signed. No decimal point is shown. */
    public static String display(Area a, Pic p) {
        BigInteger u = get(a, p).unscaledValue();
        String d = u.abs().toString();
        switch (p.storage) {
            case DISPLAY -> {
                d = "0".repeat(Math.max(0, p.digits - d.length())) + d;
                return p.signed ? d + (u.signum() < 0 ? "-" : "+") : d;
            }
            case PACKED -> {
                d = "0".repeat(Math.max(0, p.digits - d.length())) + d;
                return p.signed ? (u.signum() < 0 ? "-" : "+") + d : d;
            }
            default -> {
                int w = p.length == 2 ? 5 : p.length == 4 ? 10 : 20;
                d = "0".repeat(Math.max(0, w - d.length())) + d;
                return p.signed ? (u.signum() < 0 ? "-" : "+") + d : d;
            }
        }
    }

    static BigInteger zonedGet(Area a, Pic p) {
        BigInteger u = BigInteger.ZERO;
        boolean neg = false;
        for (int i = 0; i < a.length(); i++) {
            int b = a.get(i) & 0xFF;
            int d = b & 0x0F;
            if (i == a.length() - 1 && p.signed) {
                int k;
                if ((k = POS.indexOf(b)) >= 0) d = k;
                else if ((k = NEG.indexOf(b)) >= 0) { d = k; neg = true; }
                else if (b >= 0x70 && b <= 0x79) { d = b - 0x70; neg = true; }
            }
            u = u.multiply(BigInteger.TEN).add(BigInteger.valueOf(d > 9 ? 0 : d));
        }
        return neg ? u.negate() : u;
    }

    static void zonedSet(Area a, Pic p, BigInteger u) {
        boolean neg = u.signum() < 0;
        String digits = u.abs().mod(BigInteger.TEN.pow(p.digits)).toString();
        digits = "0".repeat(p.digits - digits.length()) + digits;
        for (int i = 0; i < p.digits; i++) a.put(i, (byte) digits.charAt(i));
        if (p.signed) {
            int d = digits.charAt(p.digits - 1) - '0';
            boolean zero = digits.chars().allMatch(c -> c == '0');
            a.put(p.digits - 1, (byte) (neg && !zero ? NEG : POS).charAt(d));
        }
    }

    static BigInteger packedGet(Area a) {
        BigInteger u = BigInteger.ZERO;
        int n = a.length();
        for (int i = 0; i < n; i++) {
            int b = a.get(i) & 0xFF;
            u = u.multiply(BigInteger.TEN).add(BigInteger.valueOf(Math.min(b >> 4, 9)));
            if (i < n - 1) u = u.multiply(BigInteger.TEN).add(BigInteger.valueOf(Math.min(b & 0x0F, 9)));
        }
        int sign = a.get(n - 1) & 0x0F;
        return sign == 0x0D || sign == 0x0B ? u.negate() : u;
    }

    static void packedSet(Area a, Pic p, BigInteger u) {
        int n = a.length();
        String digits = u.abs().mod(BigInteger.TEN.pow(p.digits)).toString();
        digits = "0".repeat(2 * n - 1 - digits.length()) + digits;
        boolean zero = u.mod(BigInteger.TEN.pow(p.digits)).signum() == 0;
        int sign = !p.signed ? 0x0F : (u.signum() < 0 && !zero) ? 0x0D : 0x0C;
        for (int i = 0; i < n; i++) {
            int hi = digits.charAt(2 * i) - '0';
            int lo = i < n - 1 ? digits.charAt(2 * i + 1) - '0' : sign;
            a.put(i, (byte) (hi << 4 | lo));
        }
    }

    static BigInteger binaryGet(Area a, Pic p, boolean little) {
        byte[] b = a.bytes();
        if (little) reverse(b);
        return p.signed ? new BigInteger(b) : new BigInteger(1, b);
    }

    static void binarySet(Area a, BigInteger u, boolean little) {
        int n = a.length();
        BigInteger m = u.mod(BigInteger.ONE.shiftLeft(8 * n));
        byte[] raw = m.toByteArray();
        byte[] b = new byte[n];
        int k = Math.min(raw.length, n);
        System.arraycopy(raw, raw.length - k, b, n - k, k);
        if (little) reverse(b);
        a.bytes(b);
    }

    static boolean fits(Pic p, BigInteger u) {
        if (p.storage == Pic.Storage.BINARY || p.storage == Pic.Storage.NATIVE) {
            int bits = 8 * p.length;
            BigInteger lo = p.signed ? BigInteger.ONE.shiftLeft(bits - 1).negate() : BigInteger.ZERO;
            BigInteger hi = p.signed ? BigInteger.ONE.shiftLeft(bits - 1).subtract(BigInteger.ONE)
                    : BigInteger.ONE.shiftLeft(bits).subtract(BigInteger.ONE);
            return u.compareTo(lo) >= 0 && u.compareTo(hi) <= 0;
        }
        return u.abs().compareTo(BigInteger.TEN.pow(p.digits)) < 0;
    }

    private static void reverse(byte[] b) {
        for (int i = 0, j = b.length - 1; i < j; i++, j--) { byte t = b[i]; b[i] = b[j]; b[j] = t; }
    }
}
