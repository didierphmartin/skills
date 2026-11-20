package @PKG@.runtime.cobol;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.TreeMap;

/** A COBOL file as GnuCOBOL -std=ibm runs it: every verb returns the two-character file status (also in status()).
 *  Physical forms: sequential = fixed records with no line ends (variable: a 4-byte header, length big-endian then
 *  two zero bytes); line = one record per line, trailing spaces dropped; indexed = each record (record-length bytes)
 *  then LF, in the order written, which keeps duplicate alternate keys in write order across runs (unloaded() gives
 *  the primary-key order the oracle compares); relative = 8-byte slot number then the record.
 *  The file name comes from DD_<assign> (then dd_<assign>), else the assign name itself. */
public final class CobolFile {
    public enum Org { SEQUENTIAL, LINE, RELATIVE, INDEXED }
    public enum Mode { INPUT, OUTPUT, IO, EXTEND }
    public record Key(int offset, int length, boolean duplicates) {}

    private static final Set<CobolFile> OPEN = new LinkedHashSet<>();

    private final String assign;
    private final Org org;
    private final int recordLength;
    private final boolean variable;
    private final List<Key> keys;          // indexed: primary first, then alternates
    private String status = "00";
    private Mode mode;
    private Path path;
    private boolean dirty;
    private int lastLength;
    // sequential, line
    private final List<byte[]> records = new ArrayList<>();
    private int next;
    private boolean atEnd;
    private int current = -1;
    // indexed, relative
    private final List<Entry> entries = new ArrayList<>();
    private long seq;
    private int curKey;
    private Entry cur;
    private boolean inclusive;

    private static final class Entry {
        byte[] rec;
        long seq;
        long slot;
        long[] alt;            // per alternate key: its place among duplicates (renewed when that key changes)
        Entry(byte[] rec, long seq, long slot) { this.rec = rec; this.seq = seq; this.slot = slot; }
    }

    private long order(Entry e, int k) { return k == 0 || e.alt == null ? e.seq : e.alt[k]; }

    private Path altPath() { return Paths.get(path.toString() + ".alt"); }

    private CobolFile(String assign, Org org, int recordLength, boolean variable, List<Key> keys) {
        this.assign = assign;
        this.org = org;
        this.recordLength = recordLength;
        this.variable = variable;
        this.keys = keys;
    }

    public static CobolFile sequential(String assign, int recordLength) {
        return new CobolFile(assign, Org.SEQUENTIAL, recordLength, false, List.of());
    }

    public static CobolFile variable(String assign, int maxLength) {
        return new CobolFile(assign, Org.SEQUENTIAL, maxLength, true, List.of());
    }

    public static CobolFile line(String assign, int recordLength) {
        return new CobolFile(assign, Org.LINE, recordLength, false, List.of());
    }

    public static CobolFile relative(String assign, int recordLength) {
        return new CobolFile(assign, Org.RELATIVE, recordLength, false, List.of());
    }

    public static CobolFile indexed(String assign, int recordLength, Key primary, Key... alternates) {
        List<Key> k = new ArrayList<>();
        k.add(primary);
        k.addAll(Arrays.asList(alternates));
        return new CobolFile(assign, Org.INDEXED, recordLength, false, k);
    }

    public String status() { return status; }

    /** Bytes of the last record read (variable records); the record length otherwise. */
    public int length() { return lastLength; }

    public static Path path(String assign) {
        String v = Env.get("DD_" + assign);
        if (v == null || v.isEmpty()) v = Env.get("dd_" + assign);
        return Paths.get(v == null || v.isEmpty() ? assign : v);
    }

    private String st(String s) { status = s; return s; }

    // ------------------------------------------------------------------ open / close

    public String open(Mode m) {
        if (mode != null) return st("41");
        path = path(assign);
        boolean exists = Files.exists(path);
        if ((m == Mode.INPUT || m == Mode.IO) && !exists) return st("35");
        records.clear();
        entries.clear();
        seq = 0;
        try {
            if (m != Mode.OUTPUT && exists) load(Files.readAllBytes(path));
            if (m == Mode.OUTPUT) Files.write(path, new byte[0]);
        } catch (IOException e) {
            return st("30");
        }
        mode = m;
        next = 0;
        atEnd = false;
        current = -1;
        cur = null;
        curKv = null;
        curKey = 0;
        inclusive = false;
        dirty = m == Mode.OUTPUT;
        OPEN.add(this);
        return st("00");
    }

    public String close() {
        if (mode == null) return st("42");
        try {
            if (dirty) Files.write(path, unload());
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        } finally {
            mode = null;
            OPEN.remove(this);
        }
        return st("00");
    }

    /** Closes every file still open (GnuCOBOL's implicit CLOSE at the end of the run). */
    public static void closeAll() {
        for (CobolFile f : new ArrayList<>(OPEN)) f.close();
    }

    private void load(byte[] b) {
        switch (org) {
            case SEQUENTIAL -> {
                if (variable) {
                    int i = 0;
                    while (i + 4 <= b.length) {
                        int n = ((b[i] & 0xFF) << 8) | (b[i + 1] & 0xFF);
                        records.add(Arrays.copyOfRange(b, i + 4, Math.min(b.length, i + 4 + n)));
                        i += 4 + n;
                    }
                } else {
                    for (int i = 0; i + recordLength <= b.length; i += recordLength) {
                        records.add(Arrays.copyOfRange(b, i, i + recordLength));
                    }
                }
            }
            case LINE -> {
                int s = 0;
                for (int i = 0; i < b.length; i++) {
                    if (b[i] == '\n') {
                        int e = i > s && b[i - 1] == '\r' ? i - 1 : i;
                        records.add(Arrays.copyOfRange(b, s, e));
                        s = i + 1;
                    }
                }
                if (s < b.length) records.add(Arrays.copyOfRange(b, s, b.length));
            }
            case INDEXED -> {
                for (int i = 0; i + recordLength <= b.length; i += recordLength + 1) {
                    Entry e = new Entry(Arrays.copyOfRange(b, i, i + recordLength), seq++, 0);
                    e.alt = new long[keys.size()];
                    Arrays.fill(e.alt, e.seq);
                    entries.add(e);
                }
                loadAlt();
            }
            case RELATIVE -> {
                ByteBuffer bb = ByteBuffer.wrap(b);
                while (bb.remaining() >= 8 + recordLength) {
                    long slot = bb.getLong();
                    byte[] r = new byte[recordLength];
                    bb.get(r);
                    entries.add(new Entry(r, seq++, slot));
                }
            }
        }
    }

    private byte[] unload() {
        ByteBuffer out;
        switch (org) {
            case SEQUENTIAL -> {
                int n = 0;
                for (byte[] r : records) n += r.length + (variable ? 4 : 0);
                out = ByteBuffer.allocate(n);
                for (byte[] r : records) {
                    if (variable) out.put((byte) (r.length >> 8)).put((byte) r.length).put((byte) 0).put((byte) 0);
                    out.put(r);
                }
            }
            case LINE -> {
                int n = 0;
                List<byte[]> lines = new ArrayList<>();
                for (byte[] r : records) {
                    int e = r.length;
                    while (e > 0 && r[e - 1] == ' ') e--;
                    lines.add(Arrays.copyOf(r, e));
                    n += e + 1;
                }
                out = ByteBuffer.allocate(n);
                for (byte[] l : lines) out.put(l).put((byte) '\n');
            }
            case INDEXED -> {
                List<Entry> s = new ArrayList<>(entries);
                s.sort(Comparator.comparingLong(e -> e.seq));
                out = ByteBuffer.allocate(s.size() * (recordLength + 1));
                for (Entry e : s) out.put(e.rec).put((byte) '\n');
                saveAlt(s);
            }
            default -> {
                List<Entry> s = new ArrayList<>(entries);
                s.sort(Comparator.comparingLong(e -> e.slot));
                out = ByteBuffer.allocate(s.size() * (recordLength + 8));
                for (Entry e : s) out.putLong(e.slot).put(e.rec);
            }
        }
        return out.array();
    }

    /** The duplicate order of each alternate key, kept beside the file (one line per record, in file order). */
    private void loadAlt() {
        if (keys.size() < 2) return;
        try {
            Path f = altPath();
            if (!Files.exists(f)) return;
            List<String> lines = Files.readAllLines(f);
            if (lines.size() != entries.size()) return;
            long max = seq;
            for (int i = 0; i < lines.size(); i++) {
                String[] v = lines.get(i).split(",");
                for (int k = 1; k < keys.size() && k <= v.length; k++) {
                    entries.get(i).alt[k] = Long.parseLong(v[k - 1].trim());
                    max = Math.max(max, entries.get(i).alt[k] + 1);
                }
            }
            seq = max;
        } catch (IOException | NumberFormatException e) {
            // the order falls back to the file order
        }
    }

    private void saveAlt(List<Entry> inFileOrder) {
        if (keys.size() < 2) return;
        StringBuilder b = new StringBuilder();
        for (Entry e : inFileOrder) {
            for (int k = 1; k < keys.size(); k++) b.append(k > 1 ? "," : "").append(e.alt == null ? e.seq : e.alt[k]);
            b.append('\n');
        }
        try {
            Files.writeString(altPath(), b.toString());
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    // ------------------------------------------------------------------ sequential and line

    private boolean canRead() { return mode == Mode.INPUT || mode == Mode.IO; }

    private boolean canWrite() { return mode == Mode.OUTPUT || mode == Mode.EXTEND || (mode == Mode.IO && org != Org.SEQUENTIAL && org != Org.LINE); }

    /** READ [NEXT]: the next record (in the current key order for indexed and relative files). */
    public String read(Area rec) {
        if (!canRead()) return st("47");
        if (org == Org.INDEXED || org == Org.RELATIVE) return step(rec, true);
        if (atEnd) return st("46");
        if (next >= records.size()) { atEnd = true; return st("10"); }
        byte[] r = records.get(next);
        current = next++;
        copyIn(rec, r);
        return st("00");
    }

    public String readNext(Area rec) { return read(rec); }

    public String readPrevious(Area rec) {
        if (!canRead()) return st("47");
        return step(rec, false);
    }

    private void copyIn(Area rec, byte[] r) {
        if (org == Org.LINE) {
            byte[] p = new byte[rec.length()];
            Arrays.fill(p, (byte) ' ');
            System.arraycopy(r, 0, p, 0, Math.min(r.length, p.length));
            rec.bytes(p);
            lastLength = rec.length();
        } else {
            int n = Math.min(r.length, rec.length());
            for (int i = 0; i < n; i++) rec.put(i, r[i]);
            lastLength = r.length;
        }
    }

    public String write(Area rec) { return write(rec, rec.length()); }

    /** WRITE of a variable record: its first `length` bytes. */
    public String write(Area rec, int length) {
        if (!canWrite()) return st("48");
        byte[] r = Arrays.copyOf(rec.bytes(), Math.min(length, rec.length()));
        dirty = true;
        switch (org) {
            case SEQUENTIAL, LINE -> { records.add(r); return st("00"); }
            case INDEXED -> {
                byte[] full = Arrays.copyOf(rec.bytes(), recordLength);
                for (int k = 0; k < keys.size(); k++) {
                    if ((k == 0 || !keys.get(k).duplicates()) && find(k, key(full, k), true) != null) return st("22");
                }
                Entry e = new Entry(full, seq++, 0);
                e.alt = new long[keys.size()];
                Arrays.fill(e.alt, e.seq);
                entries.add(e);
                return st("00");
            }
            default -> throw new IllegalStateException("relative files write with writeAt");
        }
    }

    /** REWRITE: sequential files replace the record last read; indexed files the record with the key in rec. */
    public String rewrite(Area rec) {
        if (mode != Mode.IO) return st("49");
        dirty = true;
        if (org == Org.SEQUENTIAL || org == Org.LINE) {
            if (current < 0) return st("43");
            records.set(current, Arrays.copyOf(rec.bytes(), records.get(current).length));
            return st("00");
        }
        byte[] full = Arrays.copyOf(rec.bytes(), recordLength);
        Entry e = org == Org.INDEXED ? find(0, key(full, 0), true) : cur;
        if (e == null) return st(org == Org.INDEXED ? "23" : "43");
        for (int k = 1; k < keys.size(); k++) {
            Entry o = find(k, key(full, k), true);
            if (!keys.get(k).duplicates() && o != null && o != e) return st("22");
        }
        if (org == Org.INDEXED && e.alt != null) {
            for (int k = 1; k < keys.size(); k++) {
                if (!Arrays.equals(key(e.rec, k), key(full, k))) e.alt[k] = seq++;   // to the end of its new group
            }
        }
        e.rec = full;
        return st("00");
    }

    /** DELETE: indexed files the record with the key in rec; relative files the record last read. */
    public String delete(Area rec) {
        if (mode != Mode.IO) return st("49");
        Entry e = org == Org.INDEXED ? find(0, key(rec.bytes(), 0), true) : cur;
        if (e == null) return st("23");
        entries.remove(e);
        dirty = true;
        return st("00");
    }

    // ------------------------------------------------------------------ indexed

    private byte[] key(byte[] rec, int k) {
        Key x = keys.get(k);
        return Arrays.copyOfRange(rec, x.offset(), x.offset() + x.length());
    }

    private int cmp(Entry a, int k, byte[] kv, long s) {
        int c = Arrays.compareUnsigned(org == Org.RELATIVE ? slotKey(a.slot) : key(a.rec, k), kv);
        return c != 0 ? c : Long.compare(order(a, k), s);
    }

    private static byte[] slotKey(long slot) { return ByteBuffer.allocate(8).putLong(slot).array(); }

    private byte[] keyOf(Entry e, int k) { return org == Org.RELATIVE ? slotKey(e.slot) : key(e.rec, k); }

    private List<Entry> ordered(int k) {
        List<Entry> s = new ArrayList<>(entries);
        s.sort((a, b) -> {
            int c = Arrays.compareUnsigned(keyOf(a, k), keyOf(b, k));
            return c != 0 ? c : Long.compare(order(a, k), order(b, k));
        });
        return s;
    }

    private Entry find(int k, byte[] kv, boolean equal) {
        for (Entry e : ordered(k)) if (Arrays.equals(keyOf(e, k), kv)) return e;
        return null;
    }

    private String step(Area rec, boolean forward) {
        List<Entry> s = ordered(curKey);
        Entry hit = null;
        if (cur == null && !inclusive && curKv == null) {
            if (!s.isEmpty()) hit = forward ? s.get(0) : null;
        } else {
            byte[] kv = curKv;
            long sq = curSeq;
            if (forward) {
                for (Entry e : s) { int c = cmp(e, curKey, kv, sq); if (c > 0 || (inclusive && c == 0)) { hit = e; break; } }
            } else {
                for (int i = s.size() - 1; i >= 0; i--) {
                    int c = cmp(s.get(i), curKey, kv, sq);
                    if (c < 0 || (inclusive && c == 0)) { hit = s.get(i); break; }
                }
            }
        }
        if (hit == null) return st("10");
        position(hit, false);
        copyIn(rec, hit.rec);
        return st("00");
    }

    private byte[] curKv;
    private long curSeq;

    private void position(Entry e, boolean incl) {
        cur = e;
        curKv = keyOf(e, curKey);
        curSeq = order(e, curKey);
        inclusive = incl;
    }

    /** READ ... KEY IS: the record whose key (primary, or alternate `k` >= 1) equals the key bytes in rec. */
    public String readKey(Area rec) { return readKey(rec, 0); }

    public String readKey(Area rec, int k) {
        if (!canRead()) return st("47");
        curKey = k;
        byte[] kv = key(rec.bytes(), k);
        Entry e = find(k, kv, true);
        if (e == null) {
            cur = null;
            curKv = kv;
            curSeq = Long.MAX_VALUE;
            inclusive = false;
            return st("23");
        }
        position(e, false);
        copyIn(rec, e.rec);
        return st("00");
    }

    /** START KEY IS =, >=, > (primary key, or alternate `k`): positions before the first matching record. */
    public String start(Area rec, String op) { return start(rec, op, 0); }

    public String start(Area rec, String op, int k) {
        if (!canRead()) return st("47");
        return startAt(k, key(rec.bytes(), k), op);
    }

    private String startAt(int k, byte[] kv, String op) {
        curKey = k;
        for (Entry e : ordered(k)) {
            int c = Arrays.compareUnsigned(keyOf(e, k), kv);
            boolean ok = switch (op) {
                case "=" -> c == 0;
                case ">=" -> c >= 0;
                case ">" -> c > 0;
                default -> throw new IllegalArgumentException("START " + op);
            };
            if (ok) { position(e, true); return st("00"); }
        }
        return st("23");
    }

    // ------------------------------------------------------------------ relative

    public String writeAt(long slot, Area rec) {
        if (!canWrite()) return st("48");
        for (Entry e : entries) if (e.slot == slot) return st("22");
        entries.add(new Entry(Arrays.copyOf(rec.bytes(), recordLength), seq++, slot));
        dirty = true;
        return st("00");
    }

    public String readAt(long slot, Area rec) {
        if (!canRead()) return st("47");
        curKey = 0;
        for (Entry e : entries) {
            if (e.slot == slot) { position(e, false); copyIn(rec, e.rec); return st("00"); }
        }
        cur = null;
        curKv = slotKey(slot);
        curSeq = Long.MAX_VALUE;
        inclusive = false;
        return st("23");
    }

    public String startAt(long slot, String op) {
        if (!canRead()) return st("47");
        return startAt(0, slotKey(slot), op);
    }

    /** The slot number of the record last read (RELATIVE KEY after READ NEXT). */
    public long slot() { return cur == null ? 0 : cur.slot; }

    /** An indexed file in its unloaded form: records in primary-key order, each record-length bytes then LF. */
    public static byte[] unloaded(Path file, int recordLength, Key primary) throws IOException {
        byte[] b = Files.readAllBytes(file);
        List<byte[]> recs = new ArrayList<>();
        for (int i = 0; i + recordLength <= b.length; i += recordLength + 1) recs.add(Arrays.copyOfRange(b, i, i + recordLength));
        recs.sort((x, y) -> Arrays.compareUnsigned(x, primary.offset(), primary.offset() + primary.length(),
                y, primary.offset(), primary.offset() + primary.length()));
        ByteBuffer out = ByteBuffer.allocate(recs.size() * (recordLength + 1));
        for (byte[] r : recs) out.put(r).put((byte) '\n');
        return out.array();
    }
}
