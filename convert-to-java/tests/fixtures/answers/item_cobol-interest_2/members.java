/** 2000-ADD-INTEREST: adds one month of interest. The interest is rounded half-up; the ADD has an error branch:
 *  on a size error the balance is kept and the status says so. */
void addInterest() {
    ws.setWsOk();                                            // MOVE 'Y' TO WS-STATUS
    AcctRecord rec = ws.getAcctRecord();
    // COMPUTE WS-INTEREST ROUNDED = ACCT-BALANCE * ACCT-RATE / 12  (no error branch: high digits dropped)
    BigDecimal raw = rec.getAcctBalance().multiply(rec.getAcctRate())
            .divide(BigDecimal.valueOf(12), new MathContext(34, RoundingMode.DOWN));
    ws.setWsInterest(Decimals.truncateHigh(raw, IntcalcStorage.WS_INTEREST_PRECISION,
            IntcalcStorage.WS_INTEREST_SCALE, Decimals.rounding("half-up")));
    // ADD WS-INTEREST TO ACCT-BALANCE ON SIZE ERROR ...
    Decimals.Fit sum = Decimals.fit(rec.getAcctBalance().add(ws.getWsInterest()),
            AcctRecord.ACCT_BALANCE_PRECISION, AcctRecord.ACCT_BALANCE_SCALE, RoundingMode.DOWN);
    if (sum.sizeError()) {
        ws.setWsOverflow();                                  // MOVE 'O' TO WS-STATUS
        ws.getDfhcommarea().setCaResult("OV");
    } else {
        rec.setAcctBalance(sum.value());
    }
    // IF ACCT-HIST-COUNT < 12: ADD 1 TO ACCT-HIST-COUNT, MOVE WS-INTEREST TO ACCT-HIST-AMOUNT(ACCT-HIST-COUNT)
    if (rec.getAcctHistCount().compareTo(BigDecimal.valueOf(12)) < 0) {
        rec.setAcctHistCount(rec.getAcctHistCount().add(BigDecimal.ONE));
        int n = rec.getAcctHistCount().intValueExact();
        rec.getAcctHist(n - 1).setAcctHistAmount(ws.getWsInterest());   // source subscripts start at 1
    }
    // CALL 'AUDITLOG' USING ACCT-ID WS-INTEREST: a blocker, called through its interface (by reference)
    Ref<String> acctId = new Ref<>(rec.getAcctId());
    Ref<BigDecimal> interest = new Ref<>(ws.getWsInterest());
    auditlog.call(acctId, interest);
    rec.setAcctId(acctId.get());
    ws.setWsInterest(interest.get());
}

/** 3000-REWRITE-ACCOUNT: rewrites the locked record and reports the result in the commarea. */
void rewriteAccount() {
    AcctRecord rec = ws.getAcctRecord();
    StoreResult<AcctRecord> r = acctfile.rewrite(rec.getAcctId(), rec);   // releases the record lock
    ws.setWsResp(r.resp().ordinal());
    if (ws.getWsResp() == Resp.NORMAL.ordinal()) {
        ws.getDfhcommarea().setCaResult("OK");
        ws.getDfhcommarea().setCaNewBalance(rec.getAcctBalance());
    } else {
        ws.getDfhcommarea().setCaResult("RW");
    }
}
