package @PKG@.support;

import org.springframework.stereotype.Component;
import org.springframework.transaction.interceptor.TransactionAspectSupport;

/** Commit points mapped onto Spring transactions: the entry method is @Transactional, so commit() marks the end
 *  of the unit of work (Spring commits when the method returns) and rollback() marks it rollback-only. */
@Component
public class SpringCommit implements Commit {
    @Override public void commit() { /* committed by the @Transactional boundary on return */ }
    @Override public void rollback() { TransactionAspectSupport.currentTransactionStatus().setRollbackOnly(); }
}
