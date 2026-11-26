# A converted package for the data layer's tests: the record types are convert-to-python's output for six record
# layouts (copied, imports made relative); runtime/ and support/keyed_store.py are copied from convert-to-python at
# test time (tests/conftest.py, data_package).
"""PROFILE and RECORDS as convert-to-python's handlers.py states them."""
from __future__ import annotations

from .runtime.cobol.rows import Record
from .types.account_record import AccountRecord
from .types.card_record import CardRecord
from .types.card_xref_record import CardXrefRecord
from .types.customer_record_2 import CustomerRecord2
from .types.sec_user_data import SecUserData
from .types.tran_record import TranRecord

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
    'file:CARDDAT': Record(CardRecord, {
        'CARD-NUM': ('card_num', 'card_num_area()'),
        'CARD-ACCT-ID': ('card_acct_id', 'card_acct_id_area()'),
        'CARD-CVV-CD': ('card_cvv_cd', 'card_cvv_cd_area()'),
        'CARD-EMBOSSED-NAME': ('card_embossed_name', 'card_embossed_name_area()'),
        'CARD-EXPIRAION-DATE': ('card_expiraion_date', 'card_expiraion_date_area()'),
        'CARD-ACTIVE-STATUS': ('card_active_status', 'card_active_status_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['CARD-ACCT-ID', 'CARD-CVV-CD']), overlays=frozenset([])),
    'file:CARDAIX': Record(CardRecord, {
        'CARD-NUM': ('card_num', 'card_num_area()'),
        'CARD-ACCT-ID': ('card_acct_id', 'card_acct_id_area()'),
        'CARD-CVV-CD': ('card_cvv_cd', 'card_cvv_cd_area()'),
        'CARD-EMBOSSED-NAME': ('card_embossed_name', 'card_embossed_name_area()'),
        'CARD-EXPIRAION-DATE': ('card_expiraion_date', 'card_expiraion_date_area()'),
        'CARD-ACTIVE-STATUS': ('card_active_status', 'card_active_status_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['CARD-ACCT-ID', 'CARD-CVV-CD']), overlays=frozenset([])),
    'file:USRSEC': Record(SecUserData, {
        'SEC-USR-ID': ('sec_usr_id', 'sec_usr_id_area()'),
        'SEC-USR-FNAME': ('sec_usr_fname', 'sec_usr_fname_area()'),
        'SEC-USR-LNAME': ('sec_usr_lname', 'sec_usr_lname_area()'),
        'SEC-USR-PWD': ('sec_usr_pwd', 'sec_usr_pwd_area()'),
        'SEC-USR-TYPE': ('sec_usr_type', 'sec_usr_type_area()'),
        'SEC-USR-FILLER': ('sec_usr_filler', 'sec_usr_filler_area()'),
    }, numbers=frozenset([]), overlays=frozenset([])),
    'file:CUSTDAT': Record(CustomerRecord2, {
        'CUST-ID': ('cust_id', 'cust_id_area()'),
        'CUST-FIRST-NAME': ('cust_first_name', 'cust_first_name_area()'),
        'CUST-MIDDLE-NAME': ('cust_middle_name', 'cust_middle_name_area()'),
        'CUST-LAST-NAME': ('cust_last_name', 'cust_last_name_area()'),
        'CUST-ADDR-LINE-1': ('cust_addr_line_1', 'cust_addr_line_1_area()'),
        'CUST-ADDR-LINE-2': ('cust_addr_line_2', 'cust_addr_line_2_area()'),
        'CUST-ADDR-LINE-3': ('cust_addr_line_3', 'cust_addr_line_3_area()'),
        'CUST-ADDR-STATE-CD': ('cust_addr_state_cd', 'cust_addr_state_cd_area()'),
        'CUST-ADDR-COUNTRY-CD': ('cust_addr_country_cd', 'cust_addr_country_cd_area()'),
        'CUST-ADDR-ZIP': ('cust_addr_zip', 'cust_addr_zip_area()'),
        'CUST-PHONE-NUM-1': ('cust_phone_num_1', 'cust_phone_num_1_area()'),
        'CUST-PHONE-NUM-2': ('cust_phone_num_2', 'cust_phone_num_2_area()'),
        'CUST-SSN': ('cust_ssn', 'cust_ssn_area()'),
        'CUST-GOVT-ISSUED-ID': ('cust_govt_issued_id', 'cust_govt_issued_id_area()'),
        'CUST-DOB-YYYY-MM-DD': ('cust_dob_yyyy_mm_dd', 'cust_dob_yyyy_mm_dd_area()'),
        'CUST-EFT-ACCOUNT-ID': ('cust_eft_account_id', 'cust_eft_account_id_area()'),
        'CUST-PRI-CARD-HOLDER-IND': ('cust_pri_card_holder_ind', 'cust_pri_card_holder_ind_area()'),
        'CUST-FICO-CREDIT-SCORE': ('cust_fico_credit_score', 'cust_fico_credit_score_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['CUST-FICO-CREDIT-SCORE', 'CUST-ID', 'CUST-SSN']), overlays=frozenset([])),
    'file:CXACAIX': Record(CardXrefRecord, {
        'XREF-CARD-NUM': ('xref_card_num', 'xref_card_num_area()'),
        'XREF-CUST-ID': ('xref_cust_id', 'xref_cust_id_area()'),
        'XREF-ACCT-ID': ('xref_acct_id', 'xref_acct_id_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['XREF-ACCT-ID', 'XREF-CUST-ID']), overlays=frozenset([])),
    'file:CCXREF': Record(CardXrefRecord, {
        'XREF-CARD-NUM': ('xref_card_num', 'xref_card_num_area()'),
        'XREF-CUST-ID': ('xref_cust_id', 'xref_cust_id_area()'),
        'XREF-ACCT-ID': ('xref_acct_id', 'xref_acct_id_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['XREF-ACCT-ID', 'XREF-CUST-ID']), overlays=frozenset([])),
    'file:TRANSACT': Record(TranRecord, {
        'TRAN-ID': ('tran_id', 'tran_id_area()'),
        'TRAN-TYPE-CD': ('tran_type_cd', 'tran_type_cd_area()'),
        'TRAN-CAT-CD': ('tran_cat_cd', 'tran_cat_cd_area()'),
        'TRAN-SOURCE': ('tran_source', 'tran_source_area()'),
        'TRAN-DESC': ('tran_desc', 'tran_desc_area()'),
        'TRAN-AMT': ('tran_amt', 'tran_amt_area()'),
        'TRAN-MERCHANT-ID': ('tran_merchant_id', 'tran_merchant_id_area()'),
        'TRAN-MERCHANT-NAME': ('tran_merchant_name', 'tran_merchant_name_area()'),
        'TRAN-MERCHANT-CITY': ('tran_merchant_city', 'tran_merchant_city_area()'),
        'TRAN-MERCHANT-ZIP': ('tran_merchant_zip', 'tran_merchant_zip_area()'),
        'TRAN-CARD-NUM': ('tran_card_num', 'tran_card_num_area()'),
        'TRAN-ORIG-TS': ('tran_orig_ts', 'tran_orig_ts_area()'),
        'TRAN-PROC-TS': ('tran_proc_ts', 'tran_proc_ts_area()'),
        'FILLER': ('filler', 'filler_area()'),
    }, numbers=frozenset(['TRAN-AMT', 'TRAN-CAT-CD', 'TRAN-MERCHANT-ID']), overlays=frozenset([])),
}
