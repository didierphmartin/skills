/** 0000-MAIN, the entry. The commarea is passed by reference: the caller sees CA-RESULT and CA-NEW-BALANCE.
 *  EXEC CICS RETURN ends the task: the record lock is released and the changes are committed. */
public void run(IntcalcStorage.Dfhcommarea commarea) {
    ws.setDfhcommarea(commarea);
    readAccount();
    if (ws.getWsResp() == Resp.NORMAL.ordinal()) {
        addInterest();
        if (ws.isWsOk()) {
            rewriteAccount();
        }
    } else {
        ws.getDfhcommarea().setCaResult("NF");
    }
    // EXEC CICS RETURN: end of the task. A lock still held (no rewrite) is released, then commit.
    acctfile.unlock(ws.getAcctRecord().getAcctId());
    commit.commit();
    commarea.setCaResult(ws.getDfhcommarea().getCaResult());
    commarea.setCaNewBalance(ws.getDfhcommarea().getCaNewBalance());
}

/** 1000-READ-ACCOUNT: reads the account for update (locks the record until rewrite or the end of the task). */
void readAccount() {
    ws.getAcctRecord().setAcctId(ws.getDfhcommarea().getCaAcctId());     // MOVE CA-ACCT-ID TO ACCT-ID
    StoreResult<AcctRecord> r = acctfile.readForUpdate(ws.getAcctRecord().getAcctId());
    ws.setWsResp(r.resp().ordinal());                                     // RESP(WS-RESP)
    if (r.normal()) {
        ws.setAcctRecord(r.record());                                     // INTO(ACCT-RECORD)
    }
}
