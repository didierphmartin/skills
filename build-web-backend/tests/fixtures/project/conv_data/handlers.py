# A converted package for the data layer's tests: the record types are convert-to-python's output for two record
# layouts (copied, imports made relative); runtime/ and support/keyed_store.py are copied from convert-to-python at
# test time (tests/conftest.py, data_package).
"""PROFILE and RECORDS as convert-to-python's handlers.py states them."""
from __future__ import annotations

from .runtime.cobol.rows import Record
from .types.account_record import AccountRecord
from .types.sec_user_data import SecUserData

PROFILE: dict[str, str | None] = {'encoding': 'cp037', 'collation': 'cp037'}

PROGRAMS: dict[str, type] = {}

RECORDS: dict[str, Record] = {
    'file:ACCTDAT': Record(AccountRecord, {
        'ACCT-ID': ('acct_id', 'acct_id_area()'),
        'ACCT-ACTIVE-STATUS': ('acct_active_status', 'acct_active_status_area()'),
        'ACCT-CURR-BAL': ('acct_curr_bal', 'acct_curr_bal_area()'),
        'ACCT-CREDIT-LIMIT': ('acct_credit_limit', 'acct_credit_limit_area()'),
        'ACCT-CASH-CREDIT-LIMIT': ('acct_cash_credit_limit', 'acct_cash_credit_limit_area()'),
        'ACCT-OPEN-DATE': ('acct_open_date', 'acct_open_date_area()'),
        'ACCT-EXPIRAION-DATE': ('acct_expiraion_date', 'acct_expiraion_date_area()'),
        'ACCT-REISSUE-DATE': ('acct_reissue_date', 'acct_reissue_date_area()'),
        'ACCT-CURR-CYC-CREDIT': ('acct_curr_cyc_credit', 'acct_curr_cyc_credit_area()'),
        'ACCT-CURR-CYC-DEBIT': ('acct_curr_cyc_debit', 'acct_curr_cyc_debit_area()'),
        'ACCT-ADDR-ZIP': ('acct_addr_zip', 'acct_addr_zip_area()'),
        'ACCT-GROUP-ID': ('acct_group_id', 'acct_group_id_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['ACCT-CASH-CREDIT-LIMIT', 'ACCT-CREDIT-LIMIT', 'ACCT-CURR-BAL', 'ACCT-CURR-CYC-CREDIT', 'ACCT-CURR-CYC-DEBIT', 'ACCT-ID']), overlays=frozenset([])),
    'file:USRSEC': Record(SecUserData, {
        'SEC-USR-ID': ('sec_usr_id', 'sec_usr_id_area()'),
        'SEC-USR-FNAME': ('sec_usr_fname', 'sec_usr_fname_area()'),
        'SEC-USR-LNAME': ('sec_usr_lname', 'sec_usr_lname_area()'),
        'SEC-USR-PWD': ('sec_usr_pwd', 'sec_usr_pwd_area()'),
        'SEC-USR-TYPE': ('sec_usr_type', 'sec_usr_type_area()'),
        'SEC-USR-FILLER': ('sec_usr_filler', 'sec_usr_filler_area()'),
    }, numbers=frozenset([]), overlays=frozenset([])),
}
