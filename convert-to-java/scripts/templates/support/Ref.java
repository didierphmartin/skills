package @PKG@.support;

/** A parameter passed by reference (direction out or inout): the callee may replace the value. */
public final class Ref<T> {
    private T value;

    public Ref(T value) { this.value = value; }
    public T get() { return value; }
    public void set(T value) { this.value = value; }
}
