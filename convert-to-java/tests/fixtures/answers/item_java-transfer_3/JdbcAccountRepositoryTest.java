package converted.example_java_transfer.com.example.bank;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

class JdbcAccountRepositoryTest {
    JdbcTemplate jdbc;
    JdbcAccountRepository repo;

    @BeforeEach
    void db() {
        jdbc = new JdbcTemplate(new DriverManagerDataSource("jdbc:h2:mem:" + System.nanoTime() + ";DB_CLOSE_DELAY=-1"));
        jdbc.execute("CREATE TABLE ACCOUNT (ID VARCHAR(20) PRIMARY KEY, BALANCE DECIMAL(15,2))");
        jdbc.update("INSERT INTO ACCOUNT VALUES ('A', 100.00)");
        repo = new JdbcAccountRepository(jdbc);
    }

    @Test
    void findAndSave() {
        Account a = repo.find("A").orElseThrow();
        assertEquals(new BigDecimal("100.00"), a.getBalance());
        assertTrue(repo.find("missing").isEmpty());
        a.setBalance(new BigDecimal("42.50"));
        repo.save(a);
        assertEquals(new BigDecimal("42.50"), repo.find("A").orElseThrow().getBalance());
    }

    @Test
    void databaseFailureIsIllegalState() {
        // covers: raise:cls:com.example.bank.JdbcAccountRepository#find(String):0
        // covers: handle:cls:com.example.bank.JdbcAccountRepository#find(String):0
        jdbc.execute("DROP TABLE ACCOUNT");
        assertThrows(IllegalStateException.class, () -> repo.find("A"));
        assertThrows(IllegalStateException.class, () -> repo.save(new Account("A", BigDecimal.ONE)));
    }
}
