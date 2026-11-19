package @PKG@.support;

import java.util.ArrayList;
import java.util.List;

/** Records commit and rollback points for tests; runs the given end-of-task actions (lock release) on each. */
public class InMemoryCommit implements Commit {
    public final List<String> points = new ArrayList<>();
    private final List<Runnable> onEnd = new ArrayList<>();

    public InMemoryCommit onEnd(Runnable r) { onEnd.add(r); return this; }
    @Override public void commit() { points.add("commit"); onEnd.forEach(Runnable::run); }
    @Override public void rollback() { points.add("rollback"); onEnd.forEach(Runnable::run); }
}
