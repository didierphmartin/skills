package @PKG@.runtime.cobol;

import java.math.BigDecimal;
import java.nio.ByteBuffer;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;

/** EXEC SQL over JDBC: host variables in (values, with an optional null indicator) and out (an Area and its Pic,
 *  with an optional indicator set to -1 for NULL), the result in the program's SQLCA (SQLCODE, SQLSTATE, SQLERRM,
 *  SQLERRD(3) = rows). Statements use ? markers in host-variable order. */
public final class Sql {
    private Sql() {}

    private static Connection connection;

    public static void connect(Connection c) { connection = c; }

    /** An input host variable: its value (null when its indicator is negative). */
    public record In(Object value) {
        public static In of(Area a, Pic p) {
            return new In(p.category == Pic.Category.NUMERIC ? Num.get(a, p) : a.string());
        }
        public static In of(Area a, Pic p, Area indicator) {
            return Num.get(indicator, Pic.of("PIC S9(4) COMP")).signum() < 0 ? new In(null) : of(a, p);
        }
    }

    /** An output host variable: where the column goes, and its indicator (may be null). */
    public record Out(Area area, Pic pic, Area indicator) {
        public static Out of(Area a, Pic p) { return new Out(a, p, null); }
    }

    /** The SQLCA (136 bytes): SQLCAID, SQLCABC, SQLCODE, SQLERRM, SQLERRP, SQLERRD(6), SQLWARN, SQLSTATE. */
    public static final class Sqlca {
        public static final int LENGTH = 136;
        private final Area a;

        public Sqlca(Area a) { this.a = a; }

        public static Sqlca create() {
            Sqlca c = new Sqlca(Area.of(LENGTH));
            Text.set(c.a.slice(0, 8), "SQLCA");
            c.a.slice(8, 4).bytes(ByteBuffer.allocate(4).putInt(LENGTH).array());
            return c;
        }

        public Area area() { return a; }

        public int code() { return ByteBuffer.wrap(a.slice(12, 4).bytes()).getInt(); }

        public String state() { return a.slice(131, 5).string(); }

        public String message() { return a.slice(18, 70).string(); }

        public int rows() { return ByteBuffer.wrap(a.slice(104, 4).bytes()).getInt(); }

        void set(int code, String state, String msg, int rows) {
            a.slice(12, 4).bytes(ByteBuffer.allocate(4).putInt(code).array());
            String m = msg == null ? "" : msg;
            a.slice(16, 2).bytes(ByteBuffer.allocate(2).putShort((short) Math.min(70, m.length())).array());
            Text.set(a.slice(18, 70), m);
            a.slice(104, 4).bytes(ByteBuffer.allocate(4).putInt(rows).array());
            Text.set(a.slice(131, 5), state);
        }
    }

    private static void bind(PreparedStatement ps, In... in) throws SQLException {
        for (int i = 0; i < in.length; i++) ps.setObject(i + 1, in[i].value());
    }

    private static void error(Sqlca ca, SQLException e) {
        int code = e.getErrorCode() == 0 ? -1 : -Math.abs(e.getErrorCode());
        ca.set(code, e.getSQLState() == null ? "HY000" : e.getSQLState(), e.getMessage(), 0);
    }

    static void fetchInto(ResultSet rs, Out... out) throws SQLException {
        for (int i = 0; i < out.length; i++) {
            Object v = rs.getObject(i + 1);
            Out o = out[i];
            if (o.indicator() != null) Num.set(o.indicator(), Pic.of("PIC S9(4) COMP"), v == null ? -1 : 0);
            if (v == null) continue;
            if (o.pic().category == Pic.Category.ALPHANUMERIC) Text.set(o.area(), o.pic(), String.valueOf(v));
            else Move.move(new BigDecimal(String.valueOf(v)), o.area(), o.pic());
        }
    }

    /** SELECT ... INTO: one row gives 0, none +100 (02000), more than one -811 (21000). */
    public static int selectInto(Sqlca ca, String sql, In[] in, Out... out) {
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            bind(ps, in);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) { ca.set(100, "02000", "", 0); return 100; }
                fetchInto(rs, out);
                if (rs.next()) { ca.set(-811, "21000", "more than one row", 0); return -811; }
                ca.set(0, "00000", "", 1);
                return 0;
            }
        } catch (SQLException e) {
            error(ca, e);
            return ca.code();
        }
    }

    /** INSERT, UPDATE, DELETE: a searched UPDATE or DELETE of no row gives +100 (02000). */
    public static int execute(Sqlca ca, String sql, In... in) {
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            bind(ps, in);
            int n = ps.executeUpdate();
            String verb = sql.strip().split("\\s+")[0].toUpperCase();
            if (n == 0 && (verb.equals("UPDATE") || verb.equals("DELETE"))) { ca.set(100, "02000", "", 0); return 100; }
            ca.set(0, "00000", "", n);
            return 0;
        } catch (SQLException e) {
            error(ca, e);
            return ca.code();
        }
    }

    /** DECLARE ... CURSOR FOR a SELECT; OPEN, FETCH (+100 at the end), CLOSE. */
    public static final class Cursor {
        private final String sql;
        private PreparedStatement ps;
        private ResultSet rs;

        public Cursor(String sql) { this.sql = sql; }

        public int open(Sqlca ca, In... in) {
            try {
                ps = connection.prepareStatement(sql);
                bind(ps, in);
                rs = ps.executeQuery();
                ca.set(0, "00000", "", 0);
                return 0;
            } catch (SQLException e) {
                error(ca, e);
                return ca.code();
            }
        }

        public int fetch(Sqlca ca, Out... out) {
            try {
                if (rs == null) { ca.set(-501, "24501", "cursor not open", 0); return -501; }
                if (!rs.next()) { ca.set(100, "02000", "", 0); return 100; }
                fetchInto(rs, out);
                ca.set(0, "00000", "", 1);
                return 0;
            } catch (SQLException e) {
                error(ca, e);
                return ca.code();
            }
        }

        public int close(Sqlca ca) {
            try {
                if (rs != null) rs.close();
                if (ps != null) ps.close();
                rs = null;
                ca.set(0, "00000", "", 0);
                return 0;
            } catch (SQLException e) {
                error(ca, e);
                return ca.code();
            }
        }
    }
}
