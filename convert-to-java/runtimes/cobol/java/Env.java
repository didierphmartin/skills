package @PKG@.runtime.cobol;

import java.util.HashMap;
import java.util.Map;

/** The environment the program sees: the process environment, overridden in-process by tests (DD_<name>, the clock). */
public final class Env {
    private Env() {}

    private static final Map<String, String> OVERRIDES = new HashMap<>();

    public static synchronized String get(String name) {
        return OVERRIDES.containsKey(name) ? OVERRIDES.get(name) : System.getenv(name);
    }

    public static synchronized void override(Map<String, String> values) { OVERRIDES.putAll(values); }

    public static synchronized void clear() { OVERRIDES.clear(); }
}
