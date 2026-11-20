package converted.example_java_transfer.com.example.bank;

import converted.example_java_transfer.support.*;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/** Runs find or save on one recorded case against an in-memory ACCOUNT table. inputs: "op" (find|save), "id",
 *  "balance" (save); stores: table:ACCOUNT rows {ID, BALANCE}. */
public final class JdbcAccountRepositoryEquivalence {
    private JdbcAccountRepositoryEquivalence() {}

    public static EquivalenceResult run(EquivalenceCase c) {
        JdbcTemplate jdbc = new JdbcTemplate(new DriverManagerDataSource("jdbc:h2:mem:eq" + System.nanoTime() + ";DB_CLOSE_DELAY=-1"));
        jdbc.execute("CREATE TABLE ACCOUNT (ID VARCHAR(20) PRIMARY KEY, BALANCE DECIMAL(15,2))");
        var table = c.stores() == null ? null : c.stores().get("table:ACCOUNT");
        for (Map<String, Object> r : table == null ? List.<Map<String, Object>>of() : table.getOrDefault("before", List.of())) {
            jdbc.update("INSERT INTO ACCOUNT VALUES (?, ?)", r.get("ID"), new BigDecimal(String.valueOf(r.get("BALANCE"))));
        }
        JdbcAccountRepository repo = new JdbcAccountRepository(jdbc);
        Map<String, Object> out = new LinkedHashMap<>();
        String raised = null;
        try {
            String id = String.valueOf(c.inputs().get("id"));
            if ("save".equals(c.inputs().get("op"))) {
                repo.save(new Account(id, new BigDecimal(String.valueOf(c.inputs().get("balance")))));
            } else {
                out.put("find", repo.find(id).map(a -> a.getBalance().toPlainString()).orElse(null));
            }
        } catch (RuntimeException e) {
            raised = e.getClass().getSimpleName();
        }
        List<Map<String, Object>> after = new ArrayList<>();
        for (Map<String, Object> r : jdbc.queryForList("SELECT ID, BALANCE FROM ACCOUNT ORDER BY ID")) {
            after.add(Map.of("ID", r.get("ID"), "BALANCE", ((BigDecimal) r.get("BALANCE")).toPlainString()));
        }
        return new EquivalenceResult(out, Map.of("table:ACCOUNT", after), raised);
    }
}
