package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/** Replays vectors/strings.json, clock.json and display.json (checked against GnuCOBOL). */
class MoreVectorsTest {
    static final HexFormat HEX = HexFormat.of().withUpperCase();

    static String s(Object o) { return o == null ? null : String.valueOf(o); }

    @TestFactory
    List<DynamicTest> vectors() throws Exception {
        List<DynamicTest> out = new ArrayList<>();
        int n = 0;
        for (Map<String, Object> v : VectorsTest.load("strings")) out.add(DynamicTest.dynamicTest("strings#" + (n++) + " " + v, () -> strings(v)));
        for (Map<String, Object> v : VectorsTest.load("clock")) out.add(DynamicTest.dynamicTest("clock " + v.get("clock"), () -> clock(v)));
        n = 0;
        for (Map<String, Object> v : VectorsTest.load("display")) out.add(DynamicTest.dynamicTest("display#" + (n++) + " " + v, () -> display(v)));
        return out;
    }

    @SuppressWarnings("unchecked")
    static void strings(Map<String, Object> v) {
        switch (s(v.get("op"))) {
            case "string" -> {
                Area into = Area.text(s(v.get("init")));
                List<Strings.Part> parts = new ArrayList<>();
                for (List<String> p : (List<List<String>>) v.get("parts")) {
                    parts.add(p.get(1).equals("size") ? Strings.Part.size(p.get(0)) : Strings.Part.by(p.get(0), p.get(1)));
                }
                Strings.StringResult r = Strings.string(into, (Integer) v.get("pointer"), parts.toArray(Strings.Part[]::new));
                assertEquals(v.get("result"), into.string());
                assertEquals(v.get("pointer_after"), r.pointer());
                assertEquals(v.get("overflow"), r.overflow());
            }
            case "unstring" -> {
                List<Integer> widths = (List<Integer>) v.get("targets");
                Area[] t = new Area[widths.size()];
                Strings.Target[] ts = new Strings.Target[t.length];
                for (int i = 0; i < t.length; i++) {
                    t[i] = Area.text(".".repeat(widths.get(i)));
                    ts[i] = Strings.Target.of(t[i]);
                }
                List<Strings.Delim> ds = new ArrayList<>();
                for (List<Object> d : (List<List<Object>>) v.get("delims")) ds.add(new Strings.Delim(s(d.get(0)), (Boolean) d.get(1)));
                Strings.UnstringResult r = Strings.unstring(Area.text(s(v.get("source"))), (Integer) v.get("pointer"), ds, ts);
                List<String> results = new ArrayList<>(), delims = new ArrayList<>();
                List<Integer> counts = new ArrayList<>();
                for (int i = 0; i < t.length; i++) {
                    results.add(t[i].string());
                    Area d = Area.text("...");
                    if (r.delimiters()[i] != null) Text.set(d, r.delimiters()[i]);
                    delims.add(d.string());
                    counts.add(r.delimiters()[i] == null ? 0 : r.counts()[i]);
                }
                assertEquals(v.get("results"), results, "results");
                assertEquals(v.get("delimiters"), delims, "delimiters");
                assertEquals(v.get("counts"), counts, "counts");
                assertEquals(v.get("pointer_after"), r.pointer(), "pointer");
                assertEquals(v.get("tally"), r.tally(), "tally");
                assertEquals(v.get("overflow"), r.overflow(), "overflow");
            }
            case "tally" -> assertEquals(v.get("count"), Strings.tally(Area.text(s(v.get("text"))), s(v.get("mode")),
                    s(v.get("what")), s(v.get("before")), s(v.get("after"))));
            case "replace" -> {
                Area a = Area.text(s(v.get("text")));
                Strings.replace(a, s(v.get("mode")), s(v.get("what")), s(v.get("by")), s(v.get("before")), s(v.get("after")));
                assertEquals(v.get("result"), a.string());
            }
            case "convert" -> {
                Area a = Area.text(s(v.get("text")));
                Strings.convert(a, s(v.get("from")), s(v.get("to")), s(v.get("before")), s(v.get("after")));
                assertEquals(v.get("result"), a.string());
            }
            default -> throw new IllegalArgumentException(s(v.get("op")));
        }
    }

    static void clock(Map<String, Object> v) {
        Env.clear();
        Env.override(Map.of("RUNTIME_CLOCK", s(v.get("clock"))));
        try {
            assertEquals(v.get("current_date"), Clock.currentDate());
            assertEquals(v.get("date"), Clock.date());
            assertEquals(v.get("date8"), Clock.date8());
            assertEquals(v.get("day"), Clock.day());
            assertEquals(v.get("day8"), Clock.day8());
            assertEquals(v.get("time"), Clock.time());
            assertEquals(v.get("day_of_week"), Clock.dayOfWeek());
        } finally {
            Env.clear();
        }
    }

    static void display(Map<String, Object> v) {
        Pic p = Pic.of(s(v.get("pic")));
        Area a = Area.wrap(HEX.parseHex(s(v.get("hex"))));
        assertEquals(v.get("text"), p.isNumeric() ? Num.display(a, p) : a.string());
    }

}
