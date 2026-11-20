package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.InputStream;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/** Replays the shared vectors (vectors/*.json, checked against GnuCOBOL by tools/verify_vectors.py). */
class VectorsTest {
    static final HexFormat HEX = HexFormat.of().withUpperCase();

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> load(String name) throws Exception {
        try (InputStream in = VectorsTest.class.getResourceAsStream("/vectors/" + name + ".json")) {
            return new ObjectMapper().readValue(in, List.class);
        }
    }

    static String s(Map<String, Object> v, String k) { return String.valueOf(v.get(k)); }

    @TestFactory
    List<DynamicTest> vectors() throws Exception {
        List<DynamicTest> out = new ArrayList<>();
        for (String f : List.of("zoned", "packed", "binary", "edited", "arith", "move")) {
            int n = 0;
            for (Map<String, Object> v : load(f)) {
                String name = f + "#" + (n++) + " " + v;
                out.add(DynamicTest.dynamicTest(name, () -> check(v)));
            }
        }
        return out;
    }

    static void check(Map<String, Object> v) {
        switch (s(v, "op")) {
            case "set" -> {
                Pic p = Pic.of(s(v, "pic"));
                Area a = Area.of(p.length);
                Num.set(a, p, new BigDecimal(s(v, "value")));
                assertEquals(s(v, "hex"), HEX.formatHex(a.bytes()));
            }
            case "get" -> {
                Pic p = Pic.of(s(v, "pic"));
                BigDecimal got = Num.get(Area.wrap(HEX.parseHex(s(v, "hex"))), p);
                assertEquals(0, new BigDecimal(s(v, "value")).compareTo(got), "value " + got);
            }
            case "format" -> assertEquals(s(v, "text"), Edited.format(Pic.of(s(v, "pic")), new BigDecimal(s(v, "value"))));
            case "store" -> {
                Pic p = Pic.of(s(v, "pic"));
                Arith.Result r = Arith.fit(new BigDecimal(s(v, "value")), p, (Boolean) v.get("rounded"));
                assertEquals(0, new BigDecimal(s(v, "result")).compareTo(r.value()), "value " + r.value());
                assertEquals(v.get("size_error"), r.sizeError(), "size error");
            }
            case "move" -> {
                Pic sp = Pic.of(s(v, "from_pic")), dp = Pic.of(s(v, "to_pic"));
                Area dst = Area.of(dp.length);
                Move.move(Area.wrap(HEX.parseHex(s(v, "from_hex"))), sp, dst, dp);
                assertEquals(s(v, "hex"), HEX.formatHex(dst.bytes()));
            }
            default -> throw new IllegalArgumentException(s(v, "op"));
        }
    }
}
