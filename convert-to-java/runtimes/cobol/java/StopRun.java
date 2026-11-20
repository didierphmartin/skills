package @PKG@.runtime.cobol;

/** STOP RUN (and an abend): ends the run with RETURN-CODE as it stands, or with `code` when given. */
public final class StopRun extends RuntimeException {
    public StopRun() { super("STOP RUN", null, false, false); }

    public StopRun(int code) {
        this();
        ReturnCode.set(code);
    }
}
