package converted.example_java_transfer.com.example.bank;

import java.math.BigDecimal;

/** A customer account. Balance is kept to the cent. Variables of this type share the object (by reference). */
public class Account {
    private final String id;
    private BigDecimal balance;

    public Account(String id, BigDecimal balance) {
        this.id = id;
        this.balance = balance;
    }

    public String getId() { return id; }

    public BigDecimal getBalance() { return balance; }

    void setBalance(BigDecimal balance) { this.balance = balance; }
}
