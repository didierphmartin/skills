package @PKG@.support;

import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.function.UnaryOperator;

/** In-memory KeyedStore for tests: keeps records by value and tracks locks. */
public class InMemoryKeyedStore<K, R> implements KeyedStore<K, R> {
    private final Map<K, R> records = new LinkedHashMap<>();
    private final Set<K> locks = new HashSet<>();
    private final UnaryOperator<R> copy;

    public InMemoryKeyedStore(UnaryOperator<R> copy) { this.copy = copy; }

    public InMemoryKeyedStore<K, R> put(K key, R record) { records.put(key, copy.apply(record)); return this; }
    public R get(K key) { R r = records.get(key); return r == null ? null : copy.apply(r); }
    public boolean isLocked(K key) { return locks.contains(key); }
    public boolean anyLocked() { return !locks.isEmpty(); }
    /** End of the unit of work: every lock is released. */
    public void endOfTask() { locks.clear(); }

    @Override public StoreResult<R> read(K key) {
        R r = records.get(key);
        return r == null ? StoreResult.of(Resp.NOT_FOUND) : new StoreResult<>(Resp.NORMAL, copy.apply(r));
    }

    @Override public StoreResult<R> readForUpdate(K key) {
        StoreResult<R> r = read(key);
        if (r.normal()) locks.add(key);
        return r;
    }

    @Override public StoreResult<R> rewrite(K key, R record) {
        if (!locks.contains(key)) return StoreResult.of(Resp.NOT_LOCKED);
        records.put(key, copy.apply(record));
        locks.remove(key);
        return StoreResult.of(Resp.NORMAL);
    }

    @Override public StoreResult<R> write(K key, R record) {
        if (records.containsKey(key)) return StoreResult.of(Resp.DUPLICATE);
        records.put(key, copy.apply(record));
        return StoreResult.of(Resp.NORMAL);
    }

    @Override public StoreResult<R> delete(K key) {
        if (records.remove(key) == null) return StoreResult.of(Resp.NOT_FOUND);
        locks.remove(key);
        return StoreResult.of(Resp.NORMAL);
    }

    @Override public void unlock(K key) { locks.remove(key); }
}
