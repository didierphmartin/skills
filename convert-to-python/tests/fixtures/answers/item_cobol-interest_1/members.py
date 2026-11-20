def run(self, commarea: IntcalcStorage.Dfhcommarea) -> None:
    """0000-MAIN, the entry. The commarea is passed by reference: the caller sees CA-RESULT and CA-NEW-BALANCE.
    EXEC CICS RETURN ends the task: the record lock is released and the changes are committed."""
    self.ws.dfhcommarea = commarea
    self.read_account()
    if self.ws.ws_resp == list(Resp).index(Resp.NORMAL):
        self.add_interest()
        if self.ws.is_ws_ok():
            self.rewrite_account()
    else:
        self.ws.dfhcommarea.ca_result = "NF"
    # EXEC CICS RETURN: end of the task. A lock still held (no rewrite) is released, then commit.
    self.acctfile.unlock(self.ws.acct_record.acct_id)
    self.commit.commit()
    commarea.ca_result = self.ws.dfhcommarea.ca_result
    commarea.ca_new_balance = self.ws.dfhcommarea.ca_new_balance

def read_account(self) -> None:
    """1000-READ-ACCOUNT: reads the account for update (locks the record until rewrite or the end of the task)."""
    self.ws.acct_record.acct_id = self.ws.dfhcommarea.ca_acct_id             # MOVE CA-ACCT-ID TO ACCT-ID
    r = self.acctfile.read_for_update(self.ws.acct_record.acct_id)
    self.ws.ws_resp = list(Resp).index(r.resp)                                 # RESP(WS-RESP)
    if r.normal:
        self.ws.acct_record = r.record                                         # INTO(ACCT-RECORD)
