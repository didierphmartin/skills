package @PKG@.support;

/** A store operation's response and, for reads, the record (a copy). */
public record StoreResult<R>(Resp resp, R record) {
    public boolean normal() { return resp == Resp.NORMAL; }
    public static <R> StoreResult<R> of(Resp resp) { return new StoreResult<>(resp, null); }
}
