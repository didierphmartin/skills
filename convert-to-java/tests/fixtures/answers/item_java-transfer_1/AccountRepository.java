package converted.example_java_transfer.com.example.bank;

import java.util.Optional;

public interface AccountRepository {
    Optional<Account> find(String id);

    void save(Account account);
}
