package converted.example_cobol_interest.app;

import static org.junit.jupiter.api.Assertions.*;

import converted.example_cobol_interest.blockers.RecordingAuditlog;
import converted.example_cobol_interest.support.*;
import converted.example_cobol_interest.types.AcctRecord;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class IntcalcRunTest {
    final InMemoryKeyedStore<String, AcctRecord> file = new InMemoryKeyedStore<>(AcctRecord::copy);
    final InMemoryCommit commit = new InMemoryCommit();
    final RecordingAuditlog audit = new RecordingAuditlog();

    IntcalcStorage.Dfhcommarea run(String id) {
        IntcalcStorage.Dfhcommarea ca = new IntcalcStorage.Dfhcommarea();
        ca.setCaAcctId(id);
        new Intcalc(file, commit, audit).run(ca);
        return ca;
    }

    void account(String id, String balance, String rate) {
        AcctRecord r = new AcctRecord();
        r.setAcctId(id);
        r.setAcctBalance(new BigDecimal(balance));
        r.setAcctRate(new BigDecimal(rate));
        file.put(r.getAcctId(), r);
    }

    @Test
    void commitsAtReturn() {
        // covers: transaction:prog:INTCALC#0000-MAIN:0
        account("A1", "1234.56", "0.0125");
        IntcalcStorage.Dfhcommarea ca = run("A1");
        assertEquals("OK", ca.getCaResult());
        assertEquals(new BigDecimal("1235.85"), ca.getCaNewBalance());
        assertEquals(new BigDecimal("1235.85"), file.get("A1        ").getAcctBalance());
        assertEquals(List.of("commit"), commit.points);
    }

    @Test
    void recordLockIsReleasedOnEveryPath() {
        // covers: resource:prog:INTCALC#1000-READ-ACCOUNT:0
        account("A1", "1234.56", "0.0125");                 // rewritten: REWRITE releases the lock
        run("A1");
        assertFalse(file.anyLocked());
        account("A2", "999999999.99", "1.2000");            // size error: no rewrite, released at RETURN
        assertEquals("OV", run("A2").getCaResult());
        assertFalse(file.anyLocked());
        assertEquals(new BigDecimal("999999999.99"), file.get("A2        ").getAcctBalance());
        assertEquals("NF", run("NOPE").getCaResult());      // not found: nothing locked
        assertFalse(file.anyLocked());
    }
}
