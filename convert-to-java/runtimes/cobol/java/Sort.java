package @PKG@.runtime.cobol;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;

/** SORT and MERGE: stable (ties keep their input order), keys compared as bytes or, with a Pic, by value. */
public final class Sort {
    private Sort() {}

    public record Key(int offset, int length, boolean ascending, Pic pic) {
        public static Key asc(int offset, int length) { return new Key(offset, length, true, null); }
        public static Key desc(int offset, int length) { return new Key(offset, length, false, null); }
    }

    public static Comparator<byte[]> comparator(List<Key> keys) {
        return (a, b) -> {
            for (Key k : keys) {
                int c;
                if (k.pic() != null && k.pic().isNumeric()) {
                    c = Num.get(Area.wrap(Arrays.copyOfRange(a, k.offset(), k.offset() + k.length())), k.pic())
                            .compareTo(Num.get(Area.wrap(Arrays.copyOfRange(b, k.offset(), k.offset() + k.length())), k.pic()));
                } else {
                    c = Arrays.compareUnsigned(a, k.offset(), k.offset() + k.length(), b, k.offset(), k.offset() + k.length());
                }
                if (c != 0) return k.ascending() ? c : -c;
            }
            return 0;
        };
    }

    public static List<byte[]> sort(List<byte[]> records, List<Key> keys) {
        List<byte[]> out = new ArrayList<>(records);
        out.sort(comparator(keys));   // List.sort is stable
        return out;
    }

    /** SORT ... USING in GIVING out (the files are closed; record areas of `length` bytes). */
    public static String sort(List<Key> keys, int length, CobolFile using, CobolFile giving) {
        Work w = new Work(length);
        String s = using.open(CobolFile.Mode.INPUT);
        if (!s.equals("00")) return s;
        Area rec = Area.of(length);
        while (using.read(rec).equals("00")) w.release(rec);
        using.close();
        w.sort(keys);
        s = giving.open(CobolFile.Mode.OUTPUT);
        if (!s.equals("00")) return s;
        while (w.returnRecord(rec)) giving.write(rec);
        return giving.close();
    }

    /** The sort work file of an input or output procedure: RELEASE, then RETURN until it answers false (AT END). */
    public static final class Work {
        private final int length;
        private final List<byte[]> records = new ArrayList<>();
        private int next;

        public Work(int length) { this.length = length; }

        public void release(Area rec) { records.add(Arrays.copyOf(rec.bytes(), length)); }

        public void sort(List<Key> keys) {
            List<byte[]> s = Sort.sort(records, keys);
            records.clear();
            records.addAll(s);
            next = 0;
        }

        public boolean returnRecord(Area rec) {
            if (next >= records.size()) return false;
            byte[] r = records.get(next++);
            for (int i = 0; i < Math.min(r.length, rec.length()); i++) rec.put(i, r[i]);
            return true;
        }
    }
}
