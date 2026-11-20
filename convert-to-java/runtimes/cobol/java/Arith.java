package @PKG@.runtime.cobol;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;

/** Storing an arithmetic result (COMPUTE, ADD, ... [ROUNDED] [ON SIZE ERROR]) as GnuCOBOL -std=ibm does. */
public final class Arith {
    private Arith() {}

    /** The value the target holds after the statement, and whether the result did not fit (a size error).
     *  ROUNDED rounds half away from zero; otherwise the excess fraction is dropped. */
    public record Result(BigDecimal value, boolean sizeError) {}

    public static Result fit(BigDecimal v, Pic p, boolean rounded) {
        BigDecimal s = v.setScale(p.scale, rounded ? RoundingMode.HALF_UP : RoundingMode.DOWN);
        BigInteger u = s.unscaledValue();
        if (!p.signed) u = u.abs();
        boolean size = !Num.fits(p, u);
        Area tmp = Area.of(p.length);
        Num.set(tmp, p, new BigDecimal(u, p.scale));
        return new Result(Num.get(tmp, p), size);
    }

    /** Statement without ON SIZE ERROR: the target gets the truncated value; returns the size error. */
    public static boolean store(Area a, Pic p, BigDecimal v, boolean rounded) {
        Result r = fit(v, p, rounded);
        Num.set(a, p, r.value());
        return r.sizeError();
    }

    /** Statement with ON SIZE ERROR: on a size error the target keeps its value; returns the size error. */
    public static boolean storeOnSizeError(Area a, Pic p, BigDecimal v, boolean rounded) {
        Result r = fit(v, p, rounded);
        if (!r.sizeError()) Num.set(a, p, r.value());
        return r.sizeError();
    }
}
