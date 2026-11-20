package @PKG@.runtime.cobol;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.Test;

/** CBACT03C written by hand on the runtime, as a conversion would, run on the oracle's recorded case. */
class OracleCaseTest {
    static final class Cbact03c {
        final CobolFile xref = CobolFile.indexed("XREFFILE", 50, new CobolFile.Key(0, 16, false));
        final Area fdRec = Area.of(50), cardXrefRecord = Area.of(50), xrefStatus = Area.of(2), ioStatus = Area.of(2);
        final Area twoBytes = Area.of(2), ioStatus04 = Area.of(4);
        final Field applResult = Field.of("PIC S9(9) COMP", 0, 4);
        final Area appl = Area.of(4);
        String endOfFile = "N";

        Cbact03c() {
            Field.of("PIC 9", 0, 1).set(ioStatus04, 0);
            Field.of("PIC 999", 1, 3).set(ioStatus04, 0);
        }

        int run(String parm) {
            Console.display("START OF EXECUTION OF PROGRAM CBACT03C");
            open();
            while (!endOfFile.equals("Y")) {
                if (endOfFile.equals("N")) {
                    getNext();
                    if (endOfFile.equals("N")) Console.display(cardXrefRecord);
                }
            }
            close();
            Console.display("END OF EXECUTION OF PROGRAM CBACT03C");
            return ReturnCode.get();
        }

        void getNext() {
            Text.set(xrefStatus, xref.read(fdRec));
            if (xrefStatus.string().equals("00")) {
                cardXrefRecord.moveFrom(fdRec);
                applResult.set(appl, 0);
                Console.display(cardXrefRecord);
            } else applResult.set(appl, xrefStatus.string().equals("10") ? 16 : 12);
            if (applResult.intValue(appl) == 0) return;
            if (applResult.intValue(appl) == 16) endOfFile = "Y";
            else { Console.display("ERROR READING XREFFILE"); ioStatus.moveFrom(xrefStatus); abend(); }
        }

        void open() {
            Text.set(xrefStatus, xref.open(CobolFile.Mode.INPUT));
            if (!xrefStatus.string().equals("00")) { Console.display("ERROR OPENING XREFFILE"); abend(); }
        }

        void close() {
            Text.set(xrefStatus, xref.close());
            if (!xrefStatus.string().equals("00")) { Console.display("ERROR CLOSING XREFFILE"); abend(); }
        }

        void abend() {
            Console.display("ABENDING PROGRAM");
            Platform.CEE3ABD(999, 0);
        }
    }

    static Path oracleCase(String program, String name) {
        String root = System.getProperty("oracle.root", System.getenv("ORACLE_ROOT"));
        Assumptions.assumeTrue(root != null && !root.isEmpty(), "no oracle (oracle.root)");
        Path p = Paths.get(root, "cases", "carddemo", program, name);
        Assumptions.assumeTrue(Files.isDirectory(p), "no case " + p);
        return p;
    }

    static int cbact03c(String parm) {
        return Program.run(() -> ReturnCode.set(new Cbact03c().run(parm)));
    }

    @Test
    void handConvertedCbact03cMatchesTheOracle() throws Exception {
        Path c = oracleCase("CBACT03C", "xref");
        assertEquals(List.of(), OracleCase.compare(c, OracleCase.run(c, OracleCaseTest::cbact03c)));
    }

    @Test
    void oneChangedExpectedByteIsOneDifference() throws Exception {
        Path c = oracleCase("CBACT03C", "xref");
        Path copy = Files.createTempDirectory("case");
        for (String d : List.of("in", "out")) {
            Files.createDirectories(copy.resolve(d));
            try (var s = Files.list(c.resolve(d))) {
                for (Path f : s.toList()) Files.copy(f, copy.resolve(d).resolve(f.getFileName()));
            }
        }
        Files.copy(c.resolve("case.json"), copy.resolve("case.json"));
        byte[] out = Files.readAllBytes(copy.resolve("out/stdout"));
        out[40] = (byte) (out[40] == '9' ? '8' : '9');
        Files.write(copy.resolve("out/stdout"), out);
        List<String> d = OracleCase.compare(copy, OracleCase.run(copy, OracleCaseTest::cbact03c));
        assertEquals(1, d.size(), String.valueOf(d));
        assertTrue(d.get(0).startsWith("stdout: differs at byte 40"), d.get(0));
    }

    @Test
    void recordsFromTextArePaddedAndCrDropped() {
        List<byte[]> r = OracleCase.records("AB\r\nCDE\n".getBytes(), 4, "lines");
        assertEquals("AB  ", new String(r.get(0)));
        assertEquals("CDE ", new String(r.get(1)));
        assertEquals(2, r.size());
    }
}
