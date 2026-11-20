package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

/** COBDATFT, branch by branch as oracle/provided/COBDATFT/COBDATFT.cbl documents it. */
class ProvidedTest {
    static Area rec(String type, String in, String outType, String out, String msg) {
        Area a = Area.of(80);
        Text.set(a.slice(0, 1), type);
        Text.set(a.slice(1, 20), in);
        Text.set(a.slice(21, 1), outType);
        Text.set(a.slice(22, 20), out);
        Text.set(a.slice(42, 38), msg);
        return a;
    }

    @Test
    void type1GivesDashedDateAndLeavesTheRest() {
        Area a = rec("1", "20220718", " ", "xxxxxxxxxxyyyyyyyyyy", "m");
        ReturnCode.set(7);
        Provided.COBDATFT(a);
        assertEquals("2022-07-18yyyyyyyyyy", a.slice(22, 20).string());
        assertEquals("m" + " ".repeat(37), a.slice(42, 38).string());
        assertEquals(0, ReturnCode.get());
    }

    @Test
    void type2GivesPlainDateAndLeavesTheRest() {
        Area a = rec("2", "2022-07-18", "2", "xxxxxxxxyyyyyyyyyyyy", "");
        Provided.COBDATFT(a);
        assertEquals("20220718yyyyyyyyyyyy", a.slice(22, 20).string());
    }

    @Test
    void conflictingOrUnknownTypesAreAnError() {
        for (String[] t : new String[][] {{"1", "2"}, {"2", "1"}, {"3", " "}}) {
            Area a = rec(t[0], "20220718", t[1], "unchanged", "old");
            Provided.COBDATFT(a);
            assertEquals("unchanged" + " ".repeat(11), a.slice(22, 20).string());
            assertEquals("INVALID INPUT" + " ".repeat(25), a.slice(42, 38).string());
        }
    }
}
