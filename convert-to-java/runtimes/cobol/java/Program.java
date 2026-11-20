package @PKG@.runtime.cobol;

/** Runs a program's entry the way a run unit ends: RETURN-CODE starts at 0, STOP RUN ends it, every file still
 *  open is closed (GnuCOBOL's implicit CLOSE). Returns RETURN-CODE; the process exit status is exitStatus(rc). */
public final class Program {
    private Program() {}

    public static int run(Runnable entry) {
        ReturnCode.set(0);
        try {
            entry.run();
        } catch (StopRun s) {
            // the run ends here, with RETURN-CODE as set
        } finally {
            CobolFile.closeAll();
        }
        return ReturnCode.get();
    }

    /** The exit status a shell sees: RETURN-CODE modulo 256 (999 gives 231). */
    public static int exitStatus(int rc) { return rc & 0xFF; }
}
