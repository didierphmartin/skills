package @PKG@.support;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;

/** Fixed-precision decimal arithmetic as the model states it (behavior.rounding, behavior.overflow). */
public final class Decimals {
    private Decimals() {}

    /** The result of fitting a value into precision/scale: either the value or a size error. */
    public record Fit(BigDecimal value, boolean sizeError) {
        public boolean ok() { return !sizeError; }
    }

    /** RoundingMode for the model's rounding names: half-up, half-even, truncate, none. */
    public static RoundingMode rounding(String modelName) {
        return switch (modelName) {
            case "half-up" -> RoundingMode.HALF_UP;
            case "half-even" -> RoundingMode.HALF_EVEN;
            case "truncate" -> RoundingMode.DOWN;
            case "none" -> RoundingMode.UNNECESSARY;
            default -> throw new IllegalArgumentException("unknown rounding: " + modelName);
        };
    }

    private static BigDecimal limit(int precision, int scale) {
        return BigDecimal.TEN.pow(precision - scale);
    }

    /** overflow: error-branch. Rounds to scale; a value with more integer digits than precision-scale is a size
     *  error and the caller keeps the target unchanged. */
    public static Fit fit(BigDecimal v, int precision, int scale, RoundingMode mode) {
        BigDecimal s = v.setScale(scale, mode);
        if (s.abs().compareTo(limit(precision, scale)) >= 0) return new Fit(null, true);
        return new Fit(s, false);
    }

    /** overflow: truncate-high. Rounds to scale, then drops the high-order digits that do not fit. */
    public static BigDecimal truncateHigh(BigDecimal v, int precision, int scale, RoundingMode mode) {
        BigDecimal s = v.setScale(scale, mode);
        BigInteger unscaled = s.unscaledValue();
        BigInteger mod = BigInteger.TEN.pow(precision);
        BigInteger kept = unscaled.abs().mod(mod);
        return new BigDecimal(unscaled.signum() < 0 ? kept.negate() : kept, scale);
    }

    /** overflow: exception. Rounds to scale; throws ArithmeticException when the value does not fit. */
    public static BigDecimal exact(BigDecimal v, int precision, int scale, RoundingMode mode) {
        Fit f = fit(v, precision, scale, mode);
        if (f.sizeError()) throw new ArithmeticException("value " + v + " exceeds precision " + precision + "," + scale);
        return f.value();
    }

    /** An unsigned field keeps the absolute value. */
    public static BigDecimal unsigned(BigDecimal v) { return v.abs(); }
}
