def add_interest(self) -> None:
    """2000-ADD-INTEREST: adds one month of interest. The interest is rounded half-up; the ADD has an error
    branch: on a size error the balance is kept and the status says so."""
    self.ws.set_ws_ok()                                          # MOVE 'Y' TO WS-STATUS
    rec = self.ws.acct_record
    # COMPUTE WS-INTEREST ROUNDED = ACCT-BALANCE * ACCT-RATE / 12  (no error branch: high digits dropped)
    with localcontext() as c:
        c.prec, c.rounding = 34, ROUND_DOWN
        raw = rec.acct_balance * rec.acct_rate / Decimal(12)
    self.ws.ws_interest = decimals.truncate_high(raw, IntcalcStorage.WS_INTEREST_PRECISION,
                                                 IntcalcStorage.WS_INTEREST_SCALE, decimals.rounding("half-up"))
    # ADD WS-INTEREST TO ACCT-BALANCE ON SIZE ERROR ...
    total = decimals.fit(rec.acct_balance + self.ws.ws_interest, AcctRecord.ACCT_BALANCE_PRECISION,
                         AcctRecord.ACCT_BALANCE_SCALE, decimals.rounding("truncate"))
    if total.size_error:
        self.ws.set_ws_overflow()                                # MOVE 'O' TO WS-STATUS
        self.ws.dfhcommarea.ca_result = "OV"
    else:
        rec.acct_balance = total.value
    # IF ACCT-HIST-COUNT < 12: ADD 1, MOVE WS-INTEREST TO ACCT-HIST-AMOUNT(ACCT-HIST-COUNT)
    if rec.acct_hist_count < 12:
        rec.acct_hist_count += 1
        n = int(rec.acct_hist_count)
        rec.acct_hist[n - 1].acct_hist_amount = self.ws.ws_interest   # OCCURS subscripts start at 1
    # CALL 'AUDITLOG' USING ACCT-ID WS-INTEREST: a blocker, called through its protocol (by reference)
    acct_id, interest = Ref(rec.acct_id), Ref(self.ws.ws_interest)
    self.auditlog.call(acct_id, interest)
    rec.acct_id = acct_id.value
    self.ws.ws_interest = interest.value

def rewrite_account(self) -> None:
    """3000-REWRITE-ACCOUNT: rewrites the locked record and reports the result in the commarea."""
    rec = self.ws.acct_record
    r = self.acctfile.rewrite(rec.acct_id, rec)                  # releases the record lock
    self.ws.ws_resp = list(Resp).index(r.resp)
    if self.ws.ws_resp == list(Resp).index(Resp.NORMAL):
        self.ws.dfhcommarea.ca_result = "OK"
        self.ws.dfhcommarea.ca_new_balance = rec.acct_balance
    else:
        self.ws.dfhcommarea.ca_result = "RW"
