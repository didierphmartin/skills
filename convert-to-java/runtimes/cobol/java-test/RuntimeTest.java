package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.io.ByteArrayOutputStream;
import java.math.BigDecimal;
import java.nio.ByteBuffer;
import java.sql.Connection;
import java.sql.DriverManager;
import java.util.HexFormat;
import java.util.Map;
import org.junit.jupiter.api.Test;

class RuntimeTest {
    static final HexFormat HEX = HexFormat.of().withUpperCase();

    static String[] runCapturing(Runnable body, int[] rc) {
        ByteArrayOutputStream out = new ByteArrayOutputStream(), err = new ByteArrayOutputStream();
        Console.streams(out, err);
        try {
            rc[0] = Program.run(body);
        } finally {
            Console.reset();
        }
        return new String[] {out.toString(), err.toString()};
    }

    @Test
    void cee3abdMatchesTheOracleDouble() {
        int[] rc = new int[1];
        String[] o = runCapturing(() -> {
            Console.display("before");
            Platform.CEE3ABD(999, 0);
            Console.display("never");
        }, rc);
        assertEquals("before\n", o[0]);
        assertEquals("CEE3ABD ABCODE=999 TIMING=0\n", o[1]);
        assertEquals(999, rc[0]);
        assertEquals(231, Program.exitStatus(rc[0]));
        o = runCapturing(Platform::CEE3ABD, rc);
        assertEquals("CEE3ABD (no arguments)\n", o[1]);
        assertEquals(231, Program.exitStatus(rc[0]));
    }

    @Test
    void cee3abdReadsBinaryArguments() {
        Area code = Area.wrap(ByteBuffer.allocate(4).putInt(4).array());
        Area timing = Area.wrap(ByteBuffer.allocate(4).putInt(1).array());
        int[] rc = new int[1];
        String[] o = runCapturing(() -> Platform.CEE3ABD(code, timing), rc);
        assertEquals("CEE3ABD ABCODE=4 TIMING=1\n", o[1]);
        assertEquals(4, rc[0]);
    }

    @Test
    void programReturnsReturnCodeAndClosesFiles() {
        int[] rc = new int[1];
        runCapturing(() -> { ReturnCode.set(4); }, rc);
        assertEquals(4, rc[0]);
        runCapturing(() -> { ReturnCode.set(8); throw new StopRun(); }, rc);
        assertEquals(8, rc[0]);
    }

    static Area vstring(String s) {
        Area a = Area.of(2 + s.length());
        a.put(0, (byte) 0);
        a.put(1, (byte) s.length());
        Text.set(a.slice(2, s.length()), s);
        return a;
    }

    @Test
    void ceedaysGivesLilianDaysAndFeedback() {
        Area lil = Area.of(4), fc = Area.of(12);
        Platform.CEEDAYS(vstring("2022-07-18"), vstring("YYYY-MM-DD"), lil, fc);
        assertEquals(160619, ByteBuffer.wrap(lil.bytes()).getInt());
        assertEquals("000000000000000000000000", HEX.formatHex(fc.bytes()));
        Platform.CEEDAYS(vstring("2022-02-30"), vstring("YYYY-MM-DD"), lil, fc);
        assertEquals(0, ByteBuffer.wrap(lil.bytes()).getInt());
        assertEquals("000309CC59C3C5C5", HEX.formatHex(fc.bytes()).substring(0, 16));
        Platform.CEEDAYS(vstring("2022-13-01"), vstring("YYYY-MM-DD"), lil, fc);
        assertEquals("000309D559C3C5C5", HEX.formatHex(fc.bytes()).substring(0, 16));
        Platform.CEEDAYS(vstring("20AB0101"), vstring("YYYYMMDD"), lil, fc);
        assertEquals("000309D859C3C5C5", HEX.formatHex(fc.bytes()).substring(0, 16));
        Platform.CEEDAYS(vstring("1582-10-15"), vstring("YYYY-MM-DD"), lil, fc);
        assertEquals(1, ByteBuffer.wrap(lil.bytes()).getInt());
    }

    @Test
    void ceelocAndCurrentDateReadTheFrozenClock() {
        Env.clear();
        Env.override(Map.of("RUNTIME_CLOCK", "2022/07/18 21:00:00"));
        try {
            Area lil = Area.of(4), secs = Area.of(8), greg = Area.of(17), fc = Area.of(12);
            Platform.CEELOCT(lil, secs, greg, fc);
            assertEquals(160619, ByteBuffer.wrap(lil.bytes()).getInt());
            assertEquals("20220718210000000", greg.string());
        } finally {
            Env.clear();
        }
    }

    @Test
    void caseRoutinesWorkInPlaceForTheGivenLength() {
        Area a = Area.text("abcDef");
        Platform.CBL_TOUPPER(a, 4);
        assertEquals("ABCDef", a.string());
        Platform.CBL_TOLOWER(a, 6);
        assertEquals("abcdef", a.string());
    }

    @Test
    void constantsAreTheCopybookCharactersAndUnknownOnesFail() {
        assertEquals("'", Platform.constant("DFHAID", "DFHENTER"));
        assertEquals("3", Platform.constant("DFHAID", "DFHPF3"));
        assertEquals("2", Platform.constant("DFHBMSCA", "DFHRED"));
        assertThrows(UnsupportedOperationException.class, () -> Platform.constant("DFHBMSCA", "DFHBMDET"));
    }

    @Test
    void sqlHostVariablesIndicatorsAndCursors() throws Exception {
        try (Connection c = DriverManager.getConnection("jdbc:h2:mem:rt;MODE=DB2")) {
            Sql.connect(c);
            c.createStatement().execute("CREATE TABLE T (ID CHAR(3), AMT DECIMAL(7,2), NOTE VARCHAR(10))");
            Sql.Sqlca ca = Sql.Sqlca.create();
            Pic id = Pic.of("PIC X(3)"), amt = Pic.of("PIC S9(5)V99 COMP-3"), note = Pic.of("PIC X(10)");
            Area hid = Area.text("001"), hamt = Area.of(amt.length), hnote = Area.of(10), ind = Area.of(2);
            Num.set(hamt, amt, new BigDecimal("12.50"));
            Num.set(ind, Pic.of("PIC S9(4) COMP"), -1);
            assertEquals(0, Sql.execute(ca, "INSERT INTO T VALUES (?, ?, ?)", Sql.In.of(hid, id), Sql.In.of(hamt, amt),
                    Sql.In.of(hnote, note, ind)));
            assertEquals(1, ca.rows());
            Area oamt = Area.of(amt.length), onote = Area.text("xxxxxxxxxx"), oind = Area.of(2);
            assertEquals(0, Sql.selectInto(ca, "SELECT AMT, NOTE FROM T WHERE ID = ?", new Sql.In[] {Sql.In.of(hid, id)},
                    Sql.Out.of(oamt, amt), new Sql.Out(onote, note, oind)));
            assertEquals(new BigDecimal("12.50"), Num.get(oamt, amt));
            assertEquals(-1, Num.get(oind, Pic.of("PIC S9(4) COMP")).intValue());
            assertEquals("xxxxxxxxxx", onote.string());
            assertEquals(100, Sql.selectInto(ca, "SELECT AMT FROM T WHERE ID = ?", new Sql.In[] {new Sql.In("999")}, Sql.Out.of(oamt, amt)));
            assertEquals("02000", ca.state());
            assertEquals(100, Sql.execute(ca, "UPDATE T SET AMT = 0 WHERE ID = ?", new Sql.In("999")));
            Sql.Cursor cur = new Sql.Cursor("SELECT ID FROM T ORDER BY ID");
            Area oid = Area.of(3);
            assertEquals(0, cur.open(ca));
            assertEquals(0, cur.fetch(ca, Sql.Out.of(oid, id)));
            assertEquals("001", oid.string());
            assertEquals(100, cur.fetch(ca, Sql.Out.of(oid, id)));
            assertEquals(0, cur.close(ca));
            int code = Sql.execute(ca, "INSERT INTO NOPE VALUES (1)");
            assertEquals(true, code < 0);
        }
    }

    @Test
    void fieldsReadAndWriteTheirBytesAsMoveDoes() {
        Area rec = Area.of(20);
        Field id = Field.of("PIC 9(5)", 0, 5), bal = Field.of("PIC S9(3)V99 USAGE IS COMP-3", 5, 3),
                name = Field.of("PIC X(6)", 8, 6), bin = Field.of("PIC S9(4) COMP", 14, 2), ed = Field.of("PIC ZZ9.99", 14, 6);
        id.set(rec, 123456);
        assertEquals("23456", id.text(rec));
        bal.set(rec, new BigDecimal("-1.5"));
        assertEquals("00150D", HEX.formatHex(bal.in(rec).bytes()));
        assertEquals(new BigDecimal("-1.50"), bal.number(rec));
        name.set(rec, "AB");
        assertEquals("AB    ", name.text(rec));
        bin.set(rec, -2);
        assertEquals(-2, bin.intValue(rec));
        assertEquals("-00002", bin.display(rec));
        ed.set(rec, new BigDecimal("12.5"));
        assertEquals(" 12.50", ed.text(rec));
        assertEquals(new BigDecimal("12.50"), ed.number(rec));
        Field second = Field.of("PIC X(2)", 0, 2).at(2);
        assertEquals("45", second.text(rec));
    }
}
