package @PKG@.runtime.cobol;

/** Routines with no source in the application, written by hand from their documented behaviour (the oracle runs
 *  the same behaviour as oracle/provided/<NAME>/<NAME>.cbl). platform.json lists them under "provided". */
public final class Provided {
    private Provided() {}

    /** COBDATFT (CardDemo's assembler date routine), on the 80-byte CODATECN-REC: type X(1), input date X(20),
     *  output type X(1), output date X(20), error message X(38).
     *  Type '1' (YYYYMMDD in), output type not '2': output bytes 1-10 = YYYY-MM-DD, bytes 11-20 unchanged.
     *  Type '2' (YYYY-MM-DD in), output type not '1': output bytes 1-8 = YYYYMMDD, bytes 9-20 unchanged.
     *  Anything else: the message is 'INVALID INPUT' padded with spaces, nothing else changes.
     *  A '-' in input byte 5 is not checked (the assembler compares the whole field with its literal pool).
     *  RETURN-CODE is 0 on every path. */
    public static void COBDATFT(Area rec) {
        String type = rec.slice(0, 1).string(), outType = rec.slice(21, 1).string();
        Area in = rec.slice(1, 20), out = rec.slice(22, 20);
        if (type.equals("1") && !outType.equals("2")) {
            out.slice(0, 4).moveFrom(in.slice(0, 4));
            Text.set(out.slice(4, 1), "-");
            out.slice(5, 2).moveFrom(in.slice(4, 2));
            Text.set(out.slice(7, 1), "-");
            out.slice(8, 2).moveFrom(in.slice(6, 2));
        } else if (type.equals("2") && !outType.equals("1")) {
            out.slice(0, 4).moveFrom(in.slice(0, 4));
            out.slice(4, 2).moveFrom(in.slice(5, 2));
            out.slice(6, 2).moveFrom(in.slice(8, 2));
        } else {
            Text.set(rec.slice(42, 38), "INVALID INPUT");
        }
        ReturnCode.set(0);
    }
}
