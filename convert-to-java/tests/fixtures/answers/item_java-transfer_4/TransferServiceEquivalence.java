package converted.example_java_transfer.com.example.bank;

import converted.example_java_transfer.support.*;
import java.math.BigDecimal;
import java.util.*;

/** Runs transfer on one recorded case. inputs: fromId, toId, amount; stores: table:ACCOUNT rows {ID, BALANCE}. */
public final class TransferServiceEquivalence {
    private TransferServiceEquivalence() {}

    public static EquivalenceResult run(EquivalenceCase c) {
        InMemoryAccounts db = new InMemoryAccounts();
        var table = c.stores() == null ? null : c.stores().get("table:ACCOUNT");
        for (Map<String, Object> r : table == null ? List.<Map<String, Object>>of() : table.getOrDefault("before", List.of())) {
            db.with(String.valueOf(r.get("ID")), String.valueOf(r.get("BALANCE")));
        }
        String raised = null;
        try {
            new TransferService(db).transfer(String.valueOf(c.inputs().get("fromId")),
                    String.valueOf(c.inputs().get("toId")), new BigDecimal(String.valueOf(c.inputs().get("amount"))));
        } catch (RuntimeException e) {
            raised = e.getClass().getSimpleName();
        }
        List<Map<String, Object>> after = new ArrayList<>();
        db.rows.forEach((id, b) -> after.add(Map.of("ID", id, "BALANCE", b.toPlainString())));
        return new EquivalenceResult(Map.of(), Map.of("table:ACCOUNT", after), raised);
    }
}
