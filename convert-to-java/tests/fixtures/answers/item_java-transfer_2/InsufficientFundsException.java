package converted.example_java_transfer.com.example.bank;

public class InsufficientFundsException extends RuntimeException {
    public InsufficientFundsException(String accountId) {
        super("insufficient funds in " + accountId);
    }
}
