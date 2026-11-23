package @PKG@.runtime.cobol;

import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.HashMap;
import java.util.Map;

/** The vendor run-time routines and system copybooks of the platform catalog (runtimes/<language>/platform.json
 *  lists what is implemented). Each routine follows the catalog entry's behaviour. */
public final class Platform {
    private Platform() {}

    private static final LocalDate LILIAN_ZERO = LocalDate.of(1582, 10, 14);

    // ------------------------------------------------------------------ CEE3ABD

    /** CEE3ABD abcode, timing: "CEE3ABD ABCODE=<n> TIMING=<t>" on stderr, RETURN-CODE = abcode, the run stops. */
    public static void CEE3ABD(int abcode, int timing) {
        Console.displayErr("CEE3ABD ABCODE=" + abcode + " TIMING=" + timing);
        throw new StopRun(abcode);
    }

    public static void CEE3ABD(Area abcode, Area timing) {
        CEE3ABD(ByteBuffer.wrap(abcode.bytes()).getInt(), ByteBuffer.wrap(timing.bytes()).getInt());
    }

    /** Called without arguments: "CEE3ABD (no arguments)" and code 999. */
    public static void CEE3ABD() {
        Console.displayErr("CEE3ABD (no arguments)");
        throw new StopRun(999);
    }

    // ------------------------------------------------------------------ dates

    /** The 12-byte feedback code: zeros on success; else severity 3, the message number, X'59', "CEE" in EBCDIC. */
    static byte[] feedback(int msgNo) {
        ByteBuffer b = ByteBuffer.allocate(12);
        if (msgNo != 0) {
            b.putShort((short) 3).putShort((short) msgNo).put((byte) 0x59).put((byte) 0xC3).put((byte) 0xC5).put((byte) 0xC5);
        }
        return b.array();
    }

    public static final int CEE2EB = 0x9CB, CEE2EC = 0x9CC, CEE2EH = 0x9D1, CEE2EL = 0x9D5, CEE2EM = 0x9D6, CEE2EO = 0x9D8;

    /** The text of a halfword-length-prefixed string (VSTRING). */
    static String vstring(Area a) {
        int n = ((a.get(0) & 0xFF) << 8) | (a.get(1) & 0xFF);
        return a.slice(2, Math.min(n, a.length() - 2)).string();
    }

    public record Days(int lilian, int msgNo) {}

    /** CEEDAYS for the text of a date and its picture (YYYY, YY, MM, DD, DDD; other characters are placeholders). */
    public static Days ceedays(String date, String picture) {
        String d = date.strip(), p = picture.strip().toUpperCase();
        if (p.isEmpty()) return new Days(0, CEE2EM);
        if (d.length() < p.length()) return new Days(0, CEE2EB);
        int y = -1, m = 1, day = 1, doy = -1;
        try {
            for (int i = 0; i < p.length(); ) {
                if (p.startsWith("YYYY", i)) { y = num(d, i, 4); i += 4; }
                else if (p.startsWith("YY", i)) { y = 1900 + num(d, i, 2); if (y < 1950) y += 100; i += 2; }
                else if (p.startsWith("MM", i)) { m = num(d, i, 2); i += 2; }
                else if (p.startsWith("DDD", i)) { doy = num(d, i, 3); i += 3; }
                else if (p.startsWith("DD", i)) { day = num(d, i, 2); i += 2; }
                else i++;
            }
        } catch (NumberFormatException e) {
            return new Days(0, CEE2EO);
        }
        if (y < 0) return new Days(0, CEE2EM);
        if (m < 1 || m > 12) return new Days(0, CEE2EL);
        try {
            LocalDate t = doy >= 0 ? LocalDate.ofYearDay(y, doy) : LocalDate.of(y, m, day);
            if (t.isBefore(LocalDate.of(1582, 10, 15)) || t.getYear() > 9999) return new Days(0, CEE2EH);
            return new Days((int) ChronoUnit.DAYS.between(LILIAN_ZERO, t), 0);
        } catch (DateTimeException e) {
            return new Days(0, CEE2EC);
        }
    }

    private static int num(String s, int at, int n) {
        String x = s.substring(at, at + n);
        if (!x.chars().allMatch(Character::isDigit)) throw new NumberFormatException(x);
        return Integer.parseInt(x);
    }

    /** CEEDAYS input_char_date, picture_string (VSTRINGs), output_Lilian_date (fullword), fc (12 bytes). */
    public static void CEEDAYS(Area date, Area picture, Area lilian, Area fc) {
        Days r = ceedays(vstring(date), vstring(picture));
        lilian.bytes(ByteBuffer.allocate(4).putInt(r.lilian()).array());
        fc.bytes(feedback(r.msgNo()));
    }

    /** CEELOCT output_Lilian (fullword), output_seconds (8-byte float), output_Gregorian (17 chars), fc. */
    public static void CEELOCT(Area lilian, Area seconds, Area gregorian, Area fc) {
        var now = Clock.now();
        int days = (int) ChronoUnit.DAYS.between(LILIAN_ZERO, now.toLocalDate());
        lilian.bytes(ByteBuffer.allocate(4).putInt(days).array());
        double secs = (double) ChronoUnit.SECONDS.between(LILIAN_ZERO.atStartOfDay(), now);
        seconds.bytes(ByteBuffer.allocate(8).putDouble(secs).array());
        Text.set(gregorian, Clock.currentDate().substring(0, 14) + String.format("%03d", now.getNano() / 1_000_000));
        fc.bytes(feedback(0));
    }

    // ------------------------------------------------------------------ Micro Focus library routines

    public static int CBL_TOUPPER(Area s, int length) {
        for (int i = 0; i < Math.min(length, s.length()); i++) {
            int b = s.get(i) & 0xFF;
            if (b >= 'a' && b <= 'z') s.put(i, (byte) (b - 32));
        }
        return 0;
    }

    public static int CBL_TOLOWER(Area s, int length) {
        for (int i = 0; i < Math.min(length, s.length()); i++) {
            int b = s.get(i) & 0xFF;
            if (b >= 'A' && b <= 'Z') s.put(i, (byte) (b + 32));
        }
        return 0;
    }

    /** CBL_DELETE_FILE: 0 when deleted; 35 (file not found) otherwise, also put in RETURN-CODE. */
    public static int CBL_DELETE_FILE(Area name) {
        try {
            if (Files.deleteIfExists(Paths.get(name.string().strip()))) return 0;
        } catch (Exception e) {
            // reported as not found
        }
        ReturnCode.set(35);
        return 35;
    }

    // ------------------------------------------------------------------ Db2

    /** DSNTIAC: the SQLCA formatted as text lines of lrecl characters into message (a halfword length, then the
     *  text). The wording is this runtime's, not Db2's message catalog: SQLCODE, SQLSTATE and SQLERRM. */
    public static int DSNTIAC(Area eib, Area commarea, Area sqlca, Area message, Area lrecl) {
        Sql.Sqlca ca = new Sql.Sqlca(sqlca);
        int width = ByteBuffer.wrap(lrecl.bytes()).getInt();
        String text = String.format("SQLCODE = %d, SQLSTATE = %s, %s", ca.code(), ca.state(), ca.message().strip());
        int room = message.length() - 2;
        StringBuilder lines = new StringBuilder();
        for (int i = 0; i < text.length() && lines.length() + width <= room; i += width) {
            String l = text.substring(i, Math.min(text.length(), i + width));
            lines.append(l).append(" ".repeat(width - l.length()));
        }
        Text.set(message.slice(2, room), lines.toString());
        message.put(0, (byte) (room >> 8));
        message.put(1, (byte) room);
        return 0;
    }

    // ------------------------------------------------------------------ CICS copybooks and areas

    private static final Map<String, String> CONSTANTS = new HashMap<>();

    static {
        String[][] aid = {{"DFHENTER", "'"}, {"DFHCLEAR", "_"}, {"DFHPA1", "%"}, {"DFHPA2", ">"}, {"DFHPA3", ","},
            {"DFHPF1", "1"}, {"DFHPF2", "2"}, {"DFHPF3", "3"}, {"DFHPF4", "4"}, {"DFHPF5", "5"}, {"DFHPF6", "6"},
            {"DFHPF7", "7"}, {"DFHPF8", "8"}, {"DFHPF9", "9"}, {"DFHPF10", ":"}, {"DFHPF11", "#"}, {"DFHPF12", "@"},
            {"DFHPF13", "A"}, {"DFHPF14", "B"}, {"DFHPF15", "C"}, {"DFHPF16", "D"}, {"DFHPF17", "E"},
            {"DFHPF18", "F"}, {"DFHPF19", "G"}, {"DFHPF20", "H"}, {"DFHPF21", "I"}, {"DFHPF22", "\u00a2"},
            {"DFHPF23", "."}, {"DFHPF24", "<"}, {"DFHOPID", "W"}, {"DFHMSRE", "X"}, {"DFHTRIG", "\""}, {"DFHPEN", "="},
            {"DFHCLRP", "\u00a6"}, {"DFHSTRF", "h"}};
        String[][] bms = {{"DFHBMASK", "0"}, {"DFHBMUNP", " "}, {"DFHBMUNN", "&"}, {"DFHBMPRO", "-"}, {"DFHBMBRY", "H"},
            {"DFHBMDAR", "<"}, {"DFHBMFSE", "A"}, {"DFHBMPRF", "/"}, {"DFHBMASF", "1"}, {"DFHBMASB", "8"},
            {"DFHBMPSO", "\u000e"}, {"DFHBMPSI", "\u000f"}, {"DFHDFCOL", "\u0000"}, {"DFHBLUE", "1"}, {"DFHRED", "2"},
            {"DFHPINK", "3"}, {"DFHGREEN", "4"}, {"DFHTURQ", "5"}, {"DFHYELLO", "6"}, {"DFHNEUTR", "7"},
            {"DFHBLINK", "1"}, {"DFHREVRS", "2"}, {"DFHUNDLN", "4"}, {"DFHUNNOD", "("}, {"DFHUNIMD", "I"},
            {"DFHUNNUM", "J"}, {"DFHUNNUB", "Q"}, {"DFHUNINT", "R"}, {"DFHUNNON", ")"}, {"DFHPROTI", "Y"},
            {"DFHPROTN", "%"}};
        for (String[] x : aid) CONSTANTS.put("DFHAID#" + x[0], x[1]);
        for (String[] x : bms) CONSTANTS.put("DFHBMSCA#" + x[0], x[1]);
    }

    /** A constant of a platform copybook, read as platform:<COPYBOOK>#<NAME>: the character the copybook declares.
     *  A name with no known value fails loudly (report it; never guess a byte). */
    public static String constant(String copybook, String name) {
        String v = CONSTANTS.get(copybook + "#" + name);
        if (v == null) throw new UnsupportedOperationException("platform:" + copybook + "#" + name + ": no value in this runtime");
        return v;
    }

    /** DFHEIBLK: the EXEC interface block the CICS translator passes implicitly (fields zero). */
    public static Area dfheiblk() { return Area.of(85); }


}
