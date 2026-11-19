package converted.example_java_transfer.com.example.bank;

import java.util.List;
import java.util.Optional;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** AccountRepository on table ACCOUNT. JdbcTemplate opens and closes the statement and result set on every path
 *  (the old try-with-resources); a database failure is still an IllegalStateException for callers. */
@Repository
public class JdbcAccountRepository implements AccountRepository {
    private final JdbcTemplate jdbc;

    public JdbcAccountRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public Optional<Account> find(String id) {
        try {
            List<Account> rows = jdbc.query("SELECT ID, BALANCE FROM ACCOUNT WHERE ID = ?",
                    (rs, n) -> new Account(rs.getString(1), rs.getBigDecimal(2)), id);
            return rows.stream().findFirst();
        } catch (DataAccessException e) {
            throw new IllegalStateException("account lookup failed", e);
        }
    }

    @Override
    public void save(Account account) {
        try {
            jdbc.update("UPDATE ACCOUNT SET BALANCE = ? WHERE ID = ?", account.getBalance(), account.getId());
        } catch (DataAccessException e) {
            throw new IllegalStateException("account save failed", e);
        }
    }
}
