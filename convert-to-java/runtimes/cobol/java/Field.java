package @PKG@.runtime.cobol;

import java.math.BigDecimal;

/** An elementary item at an offset of a record or storage area, described by its source text: what generated
 *  record classes read and write through. Writing follows MOVE (truncation, padding, editing). */
public final class Field {
    private final Pic pic;
    private final int offset;
    private final int length;

    private Field(Pic pic, int offset, int length) {
        this.pic = pic;
        this.offset = offset;
        this.length = length;
    }

    public static Field of(String source, int offset, int length) { return new Field(Pic.of(source), offset, length); }

    /** The same item `delta` bytes further (an occurrence of a table). */
    public Field at(int delta) { return new Field(pic, offset + delta, length); }

    public Pic pic() { return pic; }

    public Area in(Area a) { return a.slice(offset, length); }

    public BigDecimal number(Area a) {
        Area x = in(a);
        return switch (pic.category) {
            case NUMERIC -> Num.get(x, pic);
            case EDITED -> Edited.value(pic, x.string());
            case ALPHANUMERIC -> Move.asNumber(x, pic);
        };
    }

    public int intValue(Area a) { return number(a).intValue(); }

    public long longValue(Area a) { return number(a).longValue(); }

    public String text(Area a) { return in(a).string(); }

    /** What DISPLAY prints for this item. */
    public String display(Area a) { return pic.isNumeric() ? Num.display(in(a), pic) : text(a); }

    public void set(Area a, BigDecimal v) { Move.move(v, in(a), pic); }

    public void set(Area a, long v) { set(a, BigDecimal.valueOf(v)); }

    public void set(Area a, String s) { Move.move(s, in(a), pic); }
}
