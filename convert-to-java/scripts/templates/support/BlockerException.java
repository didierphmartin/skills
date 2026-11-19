package @PKG@.support;

/** Thrown by a blocker stub: the model reported this unit as not convertible (e.g. its source is missing). */
public class BlockerException extends RuntimeException {
    private final String blocker;

    public BlockerException(String blocker, String evidence) {
        super("blocker " + blocker + " is not converted (evidence " + evidence + ")");
        this.blocker = blocker;
    }

    public String blocker() { return blocker; }
}
