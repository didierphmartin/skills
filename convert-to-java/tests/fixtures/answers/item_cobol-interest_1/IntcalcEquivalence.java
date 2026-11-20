package converted.example_cobol_interest.app;

import converted.example_cobol_interest.blockers.RecordingAuditlog;
import converted.example_cobol_interest.support.*;
import converted.example_cobol_interest.types.AcctRecord;
import java.math.BigDecimal;
import java.util.*;

/** Runs INTCALC on one recorded case: COMMAREA CA-ACCT-ID in; CA-RESULT, CA-NEW-BALANCE and file:ACCTFILE out. */
public final class IntcalcEquivalence {
    private IntcalcEquivalence() {}

    static AcctRecord record(Map<String, Object> m) {
        AcctRecord r = new AcctRecord();
        r.setAcctId(String.valueOf(m.get("ACCT-ID")));
        r.setAcctBalance(new BigDecimal(String.valueOf(m.get("ACCT-BALANCE"))));
        r.setAcctRate(new BigDecimal(String.valueOf(m.get("ACCT-RATE"))));
        if (m.containsKey("ACCT-HIST-COUNT")) r.setAcctHistCount(new BigDecimal(String.valueOf(m.get("ACCT-HIST-COUNT"))));
        return r;
    }

    static Map<String, Object> row(AcctRecord r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("ACCT-ID", r.getAcctId());
        m.put("ACCT-BALANCE", r.getAcctBalance().toPlainString());
        m.put("ACCT-RATE", r.getAcctRate().toPlainString());
        m.put("ACCT-HIST-COUNT", r.getAcctHistCount().toPlainString());
        return m;
    }

    public static EquivalenceResult run(EquivalenceCase c) {
        InMemoryKeyedStore<String, AcctRecord> file = new InMemoryKeyedStore<>(AcctRecord::copy);
        List<String> keys = new ArrayList<>();
        Map<String, List<Map<String, Object>>> before = c.stores() == null ? null : c.stores().get("file:ACCTFILE");
        for (Map<String, Object> m : before == null ? List.<Map<String, Object>>of() : before.getOrDefault("before", List.of())) {
            AcctRecord r = record(m);
            file.put(r.getAcctId(), r);
            keys.add(r.getAcctId());
        }
        IntcalcStorage.Dfhcommarea ca = new IntcalcStorage.Dfhcommarea();
        ca.setCaAcctId(String.valueOf(c.inputs().get("COMMAREA CA-ACCT-ID")));
        String raised = null;
        try {
            new Intcalc(file, new InMemoryCommit(), new RecordingAuditlog()).run(ca);
        } catch (RuntimeException e) {
            raised = e.getClass().getSimpleName();
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("COMMAREA CA-RESULT", ca.getCaResult());
        out.put("COMMAREA CA-NEW-BALANCE", ca.getCaNewBalance().toPlainString());
        List<Map<String, Object>> after = new ArrayList<>();
        for (String k : keys) after.add(row(file.get(k)));
        return new EquivalenceResult(out, Map.of("file:ACCTFILE", after), raised);
    }
}
