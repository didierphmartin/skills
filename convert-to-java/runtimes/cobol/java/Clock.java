package @PKG@.runtime.cobol;

import java.time.LocalDateTime;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;

/** The one clock FUNCTION CURRENT-DATE, ACCEPT FROM DATE/DAY/TIME/DAY-OF-WEEK and CEELOCT read. Frozen by
 *  RUNTIME_CLOCK (or COB_CURRENT_DATE, as the oracle sets it) = "YYYY/MM/DD HH:MM:SS": hundredths 00, offset +0000. */
public final class Clock {
    private Clock() {}

    static String frozen() {
        String v = Env.get("RUNTIME_CLOCK");
        if (v == null || v.isEmpty()) v = Env.get("COB_CURRENT_DATE");
        return v == null || v.isEmpty() ? null : v.substring(0, Math.min(19, v.length()));
    }

    public static LocalDateTime now() {
        String f = frozen();
        return f != null ? LocalDateTime.parse(f, DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm:ss")) : LocalDateTime.now();
    }

    /** FUNCTION CURRENT-DATE: YYYYMMDDHHMMSShh+hhmm (21 characters). */
    public static String currentDate() {
        if (frozen() != null) return now().format(DateTimeFormatter.ofPattern("yyyyMMddHHmmss")) + "00+0000";
        ZonedDateTime z = ZonedDateTime.now();
        return z.format(DateTimeFormatter.ofPattern("yyyyMMddHHmmss")) + String.format("%02d", z.getNano() / 10_000_000)
                + z.format(DateTimeFormatter.ofPattern("xx"));
    }

    public static String date() { return now().format(DateTimeFormatter.ofPattern("yyMMdd")); }

    public static String date8() { return now().format(DateTimeFormatter.ofPattern("yyyyMMdd")); }

    public static String day() { return now().format(DateTimeFormatter.ofPattern("yyDDD")); }

    public static String day8() { return now().format(DateTimeFormatter.ofPattern("yyyyDDD")); }

    /** ACCEPT FROM TIME: HHMMSShh. */
    public static String time() {
        LocalDateTime t = now();
        int hh = frozen() != null ? 0 : t.getNano() / 10_000_000;
        return t.format(DateTimeFormatter.ofPattern("HHmmss")) + String.format("%02d", hh);
    }

    /** ACCEPT FROM DAY-OF-WEEK: 1 = Monday ... 7 = Sunday. */
    public static String dayOfWeek() { return String.valueOf(now().getDayOfWeek().getValue()); }
}
