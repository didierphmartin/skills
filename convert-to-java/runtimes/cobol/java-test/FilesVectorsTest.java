package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;

/** Replays vectors/files.json and vectors/sort.json (checked against GnuCOBOL by tools/verify_vectors.py). */
class FilesVectorsTest {
    static final HexFormat HEX = HexFormat.of().withUpperCase();

    @TestFactory
    List<DynamicTest> files() throws Exception {
        List<DynamicTest> out = new ArrayList<>();
        for (Map<String, Object> v : VectorsTest.load("files")) out.add(DynamicTest.dynamicTest(String.valueOf(v.get("name")), () -> file(v)));
        for (Map<String, Object> v : VectorsTest.load("sort")) out.add(DynamicTest.dynamicTest(String.valueOf(v.get("name")), () -> sort(v)));
        return out;
    }

    @SuppressWarnings("unchecked")
    static CobolFile make(Map<String, Object> v) {
        int n = (Integer) v.get("record");
        String org = String.valueOf(v.get("org"));
        if (Boolean.TRUE.equals(v.get("variable"))) return CobolFile.variable("F", n);
        return switch (org) {
            case "sequential" -> CobolFile.sequential("F", n);
            case "line" -> CobolFile.line("F", n);
            case "relative" -> CobolFile.relative("F", n);
            default -> {
                List<Integer> k = (List<Integer>) v.get("key");
                List<List<Object>> alts = (List<List<Object>>) v.getOrDefault("alt", List.of());
                CobolFile.Key[] a = alts.stream().map(x -> new CobolFile.Key((Integer) x.get(0), (Integer) x.get(1), (Boolean) x.get(2)))
                        .toArray(CobolFile.Key[]::new);
                yield CobolFile.indexed("F", n, new CobolFile.Key(k.get(0), k.get(1), false), a);
            }
        };
    }

    static void put(Area rec, int offset, String text) {
        Text.set(rec.slice(offset, text.length()), text);
    }

    @SuppressWarnings("unchecked")
    static void file(Map<String, Object> v) throws Exception {
        Path dir = Files.createTempDirectory("cobfile");
        Path f = dir.resolve("F.DAT");
        Env.clear();
        Env.override(Map.of("DD_F", f.toString()));
        try {
            CobolFile file = make(v);
            int n = (Integer) v.get("record");
            Area rec = Area.of(n);
            List<String> statuses = new ArrayList<>();
            List<String> records = new ArrayList<>();
            List<Integer> key = (List<Integer>) v.get("key");
            for (List<Object> step : (List<List<Object>>) v.get("steps")) {
                String op = String.valueOf(step.get(0));
                String s;
                boolean read = op.startsWith("read");
                switch (op) {
                    case "open" -> s = file.open(switch (String.valueOf(step.get(1))) {
                        case "input" -> CobolFile.Mode.INPUT;
                        case "output" -> CobolFile.Mode.OUTPUT;
                        case "i-o" -> CobolFile.Mode.IO;
                        default -> CobolFile.Mode.EXTEND;
                    });
                    case "close" -> s = file.close();
                    case "write" -> { Text.set(rec, String.valueOf(step.get(1))); s = file.write(rec); }
                    case "write-len" -> { Text.set(rec, String.valueOf(step.get(2))); s = file.write(rec, (Integer) step.get(1)); }
                    case "rewrite" -> { Text.set(rec, String.valueOf(step.get(1))); s = file.rewrite(rec); }
                    case "delete" -> { put(rec, key.get(0), String.valueOf(step.get(1))); s = file.delete(rec); }
                    case "read", "read-next" -> s = file.read(rec);
                    case "read-prev" -> s = file.readPrevious(rec);
                    case "read-key" -> { put(rec, key.get(0), String.valueOf(step.get(1))); s = file.readKey(rec); }
                    case "read-alt" -> {
                        int i = (Integer) step.get(1);
                        List<Object> alt = ((List<List<Object>>) v.get("alt")).get(i);
                        put(rec, (Integer) alt.get(0), String.valueOf(step.get(2)));
                        s = file.readKey(rec, i + 1);
                    }
                    case "start" -> { put(rec, key.get(0), String.valueOf(step.get(2))); s = file.start(rec, String.valueOf(step.get(1))); }
                    case "write-at" -> { Text.set(rec, String.valueOf(step.get(2))); s = file.writeAt((Integer) step.get(1), rec); }
                    case "read-at" -> s = file.readAt((Integer) step.get(1), rec);
                    default -> throw new IllegalArgumentException(op);
                }
                statuses.add(s);
                records.add(read ? rec.string() : null);
            }
            assertEquals(v.get("statuses"), statuses, "statuses");
            assertEquals(v.get("records"), records, "records");
            if (v.containsKey("file_hex")) {
                assertEquals(v.get("file_hex"), Files.exists(f) ? HEX.formatHex(Files.readAllBytes(f)) : null, "file bytes");
            }
        } finally {
            Env.clear();
        }
    }

    @Test
    void indexedFileKeepsWriteOrderAndUnloadsInKeyOrder() throws Exception {
        Path f = Files.createTempDirectory("cobfile").resolve("K.DAT");
        Env.clear();
        Env.override(Map.of("DD_K", f.toString()));
        try {
            CobolFile k = CobolFile.indexed("K", 4, new CobolFile.Key(0, 2, false));
            Area rec = Area.of(4);
            k.open(CobolFile.Mode.OUTPUT);
            for (String r : List.of("20bb", "10aa", "30cc")) { Text.set(rec, r); k.write(rec); }
            k.close();
            assertEquals("20bb\n10aa\n30cc\n", new String(Files.readAllBytes(f)));
            assertEquals("10aa\n20bb\n30cc\n", new String(CobolFile.unloaded(f, 4, new CobolFile.Key(0, 2, false))));
        } finally {
            Env.clear();
        }
    }

    @SuppressWarnings("unchecked")
    static void sort(Map<String, Object> v) {
        List<Sort.Key> keys = new ArrayList<>();
        for (List<Object> k : (List<List<Object>>) v.get("keys")) {
            keys.add(new Sort.Key((Integer) k.get(0), (Integer) k.get(1), "asc".equals(k.get(2)),
                    k.size() > 3 ? Pic.of(String.valueOf(k.get(3))) : null));
        }
        List<byte[]> in = new ArrayList<>();
        for (String r : (List<String>) v.get("input")) in.add(Area.text(r).bytes());
        List<String> got = new ArrayList<>();
        for (byte[] r : Sort.sort(in, keys)) got.add(Area.wrap(r).string());
        assertEquals(v.get("output"), got);
    }
}
