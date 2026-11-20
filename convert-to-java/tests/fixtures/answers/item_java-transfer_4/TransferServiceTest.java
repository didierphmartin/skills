package converted.example_java_transfer.com.example.bank;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.util.List;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;

class TransferServiceTest {
    @Test
    void amountIsRoundedHalfUpToTheCent() {
        // covers: behavior:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):rounding
        InMemoryAccounts db = new InMemoryAccounts().with("A", "100.00").with("B", "0.00");
        new TransferService(db).transfer("A", "B", new BigDecimal("10.005"));
        assertEquals(new BigDecimal("89.99"), db.rows.get("A"));
        assertEquals(new BigDecimal("10.01"), db.rows.get("B"));
    }

    @Test
    void failures() {
        InMemoryAccounts db = new InMemoryAccounts().with("A", "5.00").with("B", "0.00");
        TransferService s = new TransferService(db);
        assertThrows(InsufficientFundsException.class, () -> s.transfer("A", "B", new BigDecimal("6")));
        assertThrows(IllegalArgumentException.class, () -> s.transfer("A", "X", BigDecimal.ONE));
    }

    @Test
    void theTwoSavesAreNotOneTransaction() {
        // covers: transaction:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):0
        InMemoryAccounts db = new InMemoryAccounts().with("A", "100.00").with("B", "0.00");
        db.failOnSave = 2;
        assertThrows(IllegalStateException.class, () -> new TransferService(db).transfer("A", "B", BigDecimal.TEN));
        assertEquals(new BigDecimal("90.00"), db.rows.get("A"));   // first save kept, as in the old code
        assertEquals(new BigDecimal("0.00"), db.rows.get("B"));
    }

    @Test
    void oneTransferAtATime() throws Exception {
        // covers: concurrency:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal)
        InMemoryAccounts db = new InMemoryAccounts().with("A", "1000.00").with("B", "0.00");
        TransferService s = new TransferService(db);
        ExecutorService pool = Executors.newFixedThreadPool(8);
        List<Callable<Void>> jobs = new java.util.ArrayList<>();
        for (int i = 0; i < 200; i++) jobs.add(() -> { s.transfer("A", "B", BigDecimal.ONE); return null; });
        for (Future<Void> f : pool.invokeAll(jobs)) f.get();
        pool.shutdown();
        assertEquals(new BigDecimal("800.00"), db.rows.get("A"));
        assertEquals(new BigDecimal("200.00"), db.rows.get("B"));
    }

    @Test
    void count() {
        assertEquals(2, TransferService.count(List.of(1, 2, 3), x -> x > 1));
    }
}
