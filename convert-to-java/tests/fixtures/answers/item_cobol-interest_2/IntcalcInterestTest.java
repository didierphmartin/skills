package converted.example_cobol_interest.app;

import static org.junit.jupiter.api.Assertions.*;

import converted.example_cobol_interest.blockers.RecordingAuditlog;
import converted.example_cobol_interest.support.*;
import converted.example_cobol_interest.types.AcctRecord;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class IntcalcInterestTest {
    final InMemoryKeyedStore<String, AcctRecord> file = new InMemoryKeyedStore<>(AcctRecord::copy);
    final InMemoryCommit commit = new InMemoryCommit();
    final RecordingAuditlog audit = new RecordingAuditlog();
    final Intcalc unit = new Intcalc(file, commit, audit);

    static AcctRecord account(String balance, String rate) {
        AcctRecord r = new AcctRecord();
        r.setAcctId("A1");
        r.setAcctBalance(new BigDecimal(balance));
        r.setAcctRate(new BigDecimal(rate));
        return r;
    }

    @Test
    void interestIsRoundedHalfUp() {
        // covers: behavior:prog:INTCALC#2000-ADD-INTEREST:rounding
        unit.storage().setAcctRecord(account("120.00", "0.0005"));   // 120.00 * 0.0005 / 12 = 0.005
        unit.addInterest();
        assertEquals(new BigDecimal("0.01"), unit.storage().getWsInterest());      // truncation would give 0.00
        assertEquals(new BigDecimal("120.01"), unit.storage().getAcctRecord().getAcctBalance());
        assertTrue(unit.storage().isWsOk());
    }

    @Test
    void sizeErrorKeepsTheBalance() {
        // covers: behavior:prog:INTCALC#2000-ADD-INTEREST:overflow
        unit.storage().setAcctRecord(account("999999999.99", "1.2000"));
        unit.addInterest();
        assertEquals(new BigDecimal("999999999.99"), unit.storage().getAcctRecord().getAcctBalance());
        assertTrue(unit.storage().isWsOverflow());
        assertEquals("OV", unit.storage().getDfhcommarea().getCaResult());
    }

    @Test
    void historyAndAuditCall() {
        unit.storage().setAcctRecord(account("1234.56", "0.0125"));   // 1.286 -> 1.29
        unit.addInterest();
        AcctRecord r = unit.storage().getAcctRecord();
        assertEquals(new BigDecimal("1"), r.getAcctHistCount());
        assertEquals(new BigDecimal("1.29"), r.getAcctHist(0).getAcctHistAmount());
        assertEquals(1, audit.calls.size());
    }
}
