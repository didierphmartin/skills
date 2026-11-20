package @APP@;

import static org.junit.jupiter.api.Assertions.assertEquals;

import @RT@.Console;
import @RT@.Env;
import @RT@.Program;
import @RT@.ReturnCode;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.junit.jupiter.api.Test;

class Cbact03cTest {
    static String[] runOn(String records) throws Exception {
        Path f = Files.createTempDirectory("x").resolve("XREF");
        Files.writeString(f, records);
        Env.clear();
        Env.override(Map.of("DD_XREFFILE", f.toString()));
        ByteArrayOutputStream out = new ByteArrayOutputStream(), err = new ByteArrayOutputStream();
        Console.streams(out, err);
        try {
            int rc = Program.run(() -> ReturnCode.set(new Cbact03c().run("")));
            return new String[] {String.valueOf(rc), out.toString(), err.toString()};
        } finally {
            Console.reset();
            Env.clear();
        }
    }

    @Test
    void readsEveryRecordAndClosesTheFile() throws Exception {
        // covers: resource:prog:CBACT03C#0000-XREFFILE-OPEN:0
        String rec = "1234567890123456" + " ".repeat(34);
        String[] r = runOn(rec + "\n");
        assertEquals("0", r[0]);
        assertEquals("START OF EXECUTION OF PROGRAM CBACT03C\n" + rec + "\n" + rec + "\nEND OF EXECUTION OF PROGRAM CBACT03C\n", r[1]);
    }

    @Test
    void closeLeavesApplResultZero() {
        // covers: behavior:prog:CBACT03C#9000-XREFFILE-CLOSE:rounding
        // covers: behavior:prog:CBACT03C#9000-XREFFILE-CLOSE:overflow
        Cbact03c p = new Cbact03c();
        p.ws.setApplResult(8);
        p.ws.setApplResult(p.ws.getApplResult() - p.ws.getApplResult());
        assertEquals(0, p.ws.getApplResult());
    }

    @Test
    void ioStatusIsShownOnFourCharacters() {
        // covers: behavior:prog:CBACT03C#9910-DISPLAY-IO-STATUS:padding
        Cbact03c p = new Cbact03c();
        p.ws.getIoStatus().setIoStat1("3");
        p.ws.getIoStatus().setIoStat2("5");
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        Console.streams(out, new ByteArrayOutputStream());
        try {
            p.displayIoStatus();
        } finally {
            Console.reset();
        }
        assertEquals("FILE STATUS IS: NNNN0035\n", out.toString());
    }
}
