package @PKG@.support;

/** A keyed record store (a file, a queue with keys, ...). readForUpdate locks the key until rewrite, delete,
 *  unlock or the end of the unit of work. Records are values: reads return copies, writes store copies. */
public interface KeyedStore<K, R> {
    StoreResult<R> read(K key);
    StoreResult<R> readForUpdate(K key);
    StoreResult<R> rewrite(K key, R record);
    StoreResult<R> write(K key, R record);
    StoreResult<R> delete(K key);
    void unlock(K key);
}
