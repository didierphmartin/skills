package @PKG@.runtime.cobol;

/** The RETURN-CODE special register. */
public final class ReturnCode {
    private ReturnCode() {}

    private static int value;

    public static int get() { return value; }

    public static void set(int v) { value = v; }
}
