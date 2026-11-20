package @PKG@.runtime.cobol;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/** Runs a converted program on a recorded case of the original (case.json, in/, out/ as the oracle records them)
 *  and compares: exit status, stdout, stderr and each output file byte for byte (indexed files in unloaded form).
 *  Each file's DD resolves to a work path through DD_<dd>; the clock is frozen at the case's clock. */
public final class OracleCase {
    private OracleCase() {}

    public record Result(int rc, byte[] stdout, byte[] stderr, Map<String, byte[]> files) {}

    /** Runs `entry` (parm -> RETURN-CODE) on the case in `caseDir`, in a fresh work folder. */
    @SuppressWarnings("unchecked")
    public static Result run(Path caseDir, Function<String, Integer> entry) throws IOException {
        Map<String, Object> c = (Map<String, Object>) Json.parse(Files.readString(caseDir.resolve("case.json")));
        Path work = Files.createTempDirectory("oracle-case");
        Map<String, String> env = new HashMap<>();
        List<Map<String, Object>> files = (List<Map<String, Object>>) c.getOrDefault("files", List.of());
        for (Map<String, Object> f : files) {
            String dd = (String) f.get("dd");
            Path p = work.resolve(dd);
            env.put("DD_" + dd, p.toString());
            String role = (String) f.getOrDefault("role", "in");
            if (role.equals("out")) {
                Files.deleteIfExists(p);
                continue;
            }
            Files.write(p, input(caseDir, f));
        }
        if (c.get("clock") != null) env.put("RUNTIME_CLOCK", (String) c.get("clock"));
        ((Map<String, Object>) c.getOrDefault("env", Map.of())).forEach((k, v) -> env.put(k, String.valueOf(v)));
        ByteArrayOutputStream out = new ByteArrayOutputStream(), err = new ByteArrayOutputStream();
        Env.clear();
        Env.override(env);
        Console.streams(out, err);
        int rc;
        try {
            Object parm = c.get("parm");
            rc = entry.apply(parm == null ? "" : (String) parm);
        } finally {
            Console.reset();
            Env.clear();
        }
        Map<String, byte[]> got = new LinkedHashMap<>();
        for (Map<String, Object> f : files) {
            if (((String) f.getOrDefault("role", "in")).equals("in")) continue;
            String dd = (String) f.get("dd");
            Path p = work.resolve(dd);
            if (!Files.exists(p)) continue;
            got.put(dd, "indexed".equals(f.get("organization"))
                    ? CobolFile.unloaded(p, ((Number) f.get("record_length")).intValue(), key(f)) : Files.readAllBytes(p));
        }
        return new Result(Program.exitStatus(rc), out.toByteArray(), err.toByteArray(), got);
    }

    @SuppressWarnings("unchecked")
    static CobolFile.Key key(Map<String, Object> f) {
        List<Number> k = (List<Number>) f.get("key");
        return new CobolFile.Key(k.get(0).intValue(), k.get(1).intValue(), false);
    }

    /** The bytes of an input file as the program reads it: built from text (load_from) or copied as it is. */
    static byte[] input(Path caseDir, Map<String, Object> f) throws IOException {
        Object from = f.get("load_from");
        if (from == null) return Files.readAllBytes(caseDir.resolve((String) f.get("path")));
        byte[] data = Files.readAllBytes(caseDir.resolve((String) from));
        int len = ((Number) f.get("record_length")).intValue();
        List<byte[]> recs = records(data, len, (String) f.getOrDefault("load_form", "lines"));
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        boolean lf = !"sequential".equals(f.get("organization"));
        for (byte[] r : recs) {
            b.writeBytes(r);
            if (lf) b.write('\n');
        }
        return b.toByteArray();
    }

    /** Text cut into records: "lines" (a CR before LF dropped, short lines padded with spaces) or "unloaded"
     *  (each record exactly `len` bytes then a LF). */
    static List<byte[]> records(byte[] data, int len, String form) {
        List<byte[]> out = new ArrayList<>();
        if (form.equals("unloaded")) {
            for (int i = 0; i + len <= data.length; i += len + 1) out.add(java.util.Arrays.copyOfRange(data, i, i + len));
            return out;
        }
        int s = 0;
        for (int i = 0; i <= data.length; i++) {
            if (i == data.length || data[i] == '\n') {
                if (i == data.length && s == i) break;
                int e = i > s && data[i - 1] == '\r' ? i - 1 : i;
                if (e - s > len) throw new IllegalArgumentException("a line of " + (e - s) + " bytes for records of " + len);
                byte[] r = new byte[len];
                java.util.Arrays.fill(r, (byte) ' ');
                System.arraycopy(data, s, r, 0, e - s);
                out.add(r);
                s = i + 1;
            }
        }
        return out;
    }

    /** The differences from the recorded run (empty when identical). */
    @SuppressWarnings("unchecked")
    public static List<String> compare(Path caseDir, Result r) throws IOException {
        List<String> diffs = new ArrayList<>();
        Path out = caseDir.resolve("out");
        Path rc = out.resolve("rc");
        if (!Files.exists(rc)) diffs.add("expected rc missing");
        else if (Integer.parseInt(Files.readString(rc).strip()) != r.rc()) {
            diffs.add("rc: expected " + Files.readString(rc).strip() + ", got " + r.rc());
        }
        diff(diffs, "stdout", out.resolve("stdout"), r.stdout());
        diff(diffs, "stderr", out.resolve("stderr"), r.stderr());
        Map<String, Object> c = (Map<String, Object>) Json.parse(Files.readString(caseDir.resolve("case.json")));
        for (Map<String, Object> f : (List<Map<String, Object>>) c.getOrDefault("files", List.of())) {
            if (((String) f.getOrDefault("role", "in")).equals("in")) continue;
            String dd = (String) f.get("dd");
            byte[] got = r.files().get(dd);
            if (got == null) diffs.add(dd + ": not written");
            else diff(diffs, dd, out.resolve(dd), got);
        }
        return diffs;
    }

    static void diff(List<String> diffs, String name, Path expected, byte[] got) throws IOException {
        if (!Files.exists(expected)) {
            diffs.add("expected " + name + " missing");
            return;
        }
        byte[] want = Files.readAllBytes(expected);
        if (java.util.Arrays.equals(want, got)) return;
        int i = java.util.Arrays.mismatch(want, got);
        int line = 1;
        for (int k = 0; k < i && k < want.length; k++) if (want[k] == '\n') line++;
        String w = new String(want, Math.max(0, i - 20), Math.min(want.length, i + 40) - Math.max(0, i - 20), StandardCharsets.ISO_8859_1);
        String g = i >= got.length ? "<end>" : new String(got, Math.max(0, i - 20), Math.min(got.length, i + 40) - Math.max(0, i - 20), StandardCharsets.ISO_8859_1);
        diffs.add(name + ": differs at byte " + i + " (line " + line + ", " + want.length + " bytes expected, " + got.length
                + " got): expected …" + w.replace("\n", "\\n") + "… got …" + g.replace("\n", "\\n") + "…");
    }

    /** A small JSON reader (objects, arrays, strings, numbers, true/false/null): the runtime needs no library. */
    static final class Json {
        private final String s;
        private int i;

        private Json(String s) { this.s = s; }

        static Object parse(String s) {
            Json j = new Json(s);
            Object v = j.value();
            j.ws();
            if (j.i != s.length()) throw new IllegalArgumentException("JSON: trailing text at " + j.i);
            return v;
        }

        private void ws() { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; }

        private Object value() {
            ws();
            char c = s.charAt(i);
            if (c == '{') {
                Map<String, Object> m = new LinkedHashMap<>();
                i++;
                ws();
                if (s.charAt(i) == '}') { i++; return m; }
                while (true) {
                    ws();
                    String k = (String) value();
                    ws();
                    i++; // :
                    m.put(k, value());
                    ws();
                    if (s.charAt(i++) == '}') return m;
                }
            }
            if (c == '[') {
                List<Object> a = new ArrayList<>();
                i++;
                ws();
                if (s.charAt(i) == ']') { i++; return a; }
                while (true) {
                    a.add(value());
                    ws();
                    if (s.charAt(i++) == ']') return a;
                }
            }
            if (c == '"') {
                StringBuilder b = new StringBuilder();
                i++;
                while (s.charAt(i) != '"') {
                    char x = s.charAt(i++);
                    if (x == '\\') {
                        char e = s.charAt(i++);
                        switch (e) {
                            case 'n' -> b.append('\n');
                            case 't' -> b.append('\t');
                            case 'r' -> b.append('\r');
                            case 'b' -> b.append('\b');
                            case 'f' -> b.append('\f');
                            case 'u' -> { b.append((char) Integer.parseInt(s.substring(i, i + 4), 16)); i += 4; }
                            default -> b.append(e);
                        }
                    } else b.append(x);
                }
                i++;
                return b.toString();
            }
            if (s.startsWith("true", i)) { i += 4; return Boolean.TRUE; }
            if (s.startsWith("false", i)) { i += 5; return Boolean.FALSE; }
            if (s.startsWith("null", i)) { i += 4; return null; }
            int st = i;
            while (i < s.length() && "+-0123456789.eE".indexOf(s.charAt(i)) >= 0) i++;
            String n = s.substring(st, i);
            return n.contains(".") || n.contains("e") || n.contains("E") ? (Object) Double.valueOf(n) : (Object) Long.valueOf(n);
        }
    }
}
