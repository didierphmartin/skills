package @PKG@.runtime.cobol;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Bytes of storage: a whole record or a view of part of one. Views share the bytes (REDEFINES, groups). */
public final class Area {
    final byte[] buf;
    final int off;
    final int len;

    private Area(byte[] buf, int off, int len) {
        if (off < 0 || len < 0 || off + len > buf.length) {
            throw new IndexOutOfBoundsException("area " + off + "+" + len + " outside " + buf.length + " bytes");
        }
        this.buf = buf;
        this.off = off;
        this.len = len;
    }

    /** New storage of `length` bytes, every byte X'00' (storage no VALUE sets, as the oracle compiles). */
    public static Area of(int length) { return new Area(new byte[length], 0, length); }

    public static Area wrap(byte[] bytes) { return new Area(bytes, 0, bytes.length); }

    public static Area text(String s) { return wrap(s.getBytes(StandardCharsets.ISO_8859_1)); }

    public Area slice(int offset, int length) { return new Area(buf, off + offset, length); }

    public int length() { return len; }

    public byte get(int i) { return buf[off + i]; }

    public void put(int i, byte b) { buf[off + i] = b; }

    public byte[] bytes() { return Arrays.copyOfRange(buf, off, off + len); }

    public void bytes(byte[] b) {
        if (b.length != len) throw new IllegalArgumentException(b.length + " bytes for an area of " + len);
        System.arraycopy(b, 0, buf, off, len);
    }

    public void fill(byte b) { Arrays.fill(buf, off, off + len, b); }

    public void spaces() { fill((byte) ' '); }

    /** Group move: the source bytes, cut or padded with spaces on the right. */
    public void moveFrom(Area src) {
        int n = Math.min(len, src.len);
        System.arraycopy(src.buf, src.off, buf, off, n);
        Arrays.fill(buf, off + n, off + len, (byte) ' ');
    }

    public String string() { return new String(buf, off, len, StandardCharsets.ISO_8859_1); }

    @Override public String toString() { return string(); }
}
