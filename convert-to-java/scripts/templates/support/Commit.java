package @PKG@.support;

/** A commit or rollback point the model states (transactions). */
public interface Commit {
    void commit();
    void rollback();
}
