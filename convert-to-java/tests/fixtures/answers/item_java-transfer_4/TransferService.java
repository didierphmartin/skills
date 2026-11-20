package converted.example_java_transfer.com.example.bank;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;
import java.util.function.Predicate;
import org.springframework.stereotype.Service;

/** Moves money between accounts. Kept as in the model: one transfer at a time per instance (synchronized), and
 *  no transaction around the two saves (none was declared). */
@Service
public class TransferService {
    private final AccountRepository accounts;

    public TransferService(AccountRepository accounts) {
        this.accounts = accounts;
    }

    /** Moves amount from one account to another; amounts are rounded half-up to the cent. */
    public synchronized void transfer(String fromId, String toId, BigDecimal amount) {
        BigDecimal cents = amount.setScale(2, RoundingMode.HALF_UP);
        Account from = accounts.find(fromId).orElseThrow(() -> new IllegalArgumentException(fromId));
        Account to = accounts.find(toId).orElseThrow(() -> new IllegalArgumentException(toId));
        if (from.getBalance().compareTo(cents) < 0) {
            throw new InsufficientFundsException(fromId);
        }
        from.setBalance(from.getBalance().subtract(cents));
        to.setBalance(to.getBalance().add(cents));
        accounts.save(from);
        accounts.save(to);
    }

    public static <T> long count(List<T> items, Predicate<T> test) {
        return items.stream().filter(test).count();
    }
}
