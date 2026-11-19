package converted.example_java_transfer.com.example.bank;

import java.math.BigDecimal;
import java.util.*;

/** In-memory AccountRepository for tests: stores balances by id; can fail the n-th save. */
class InMemoryAccounts implements AccountRepository {
    final Map<String, BigDecimal> rows = new LinkedHashMap<>();
    int failOnSave = -1;
    int saves = 0;

    InMemoryAccounts with(String id, String balance) { rows.put(id, new BigDecimal(balance)); return this; }

    @Override public Optional<Account> find(String id) {
        BigDecimal b = rows.get(id);
        return b == null ? Optional.empty() : Optional.of(new Account(id, b));
    }

    @Override public void save(Account a) {
        if (++saves == failOnSave) throw new IllegalStateException("account save failed");
        rows.put(a.getId(), a.getBalance());
    }
}
