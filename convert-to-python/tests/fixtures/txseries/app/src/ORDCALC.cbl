      $SET SOURCEFORMAT"FREE"
      $SET NOTRUNC
*> Order price: a synthetic TXSeries program, Micro Focus COBOL in free format. Linked to through the
*> program definition ORDPRICE (its PathName is ordcalc.gnt), or started as transaction ORDP with the
*> order as its start data. It reads the order's price from the file.
IDENTIFICATION DIVISION.
PROGRAM-ID. ORDCALC.
DATA DIVISION.
WORKING-STORAGE SECTION.
01  WS-ABS             PIC S9(15) COMP-3.
01  WS-DATE            PIC X(8).
01  WS-RESP            PIC S9(8) COMP.
01  WS-KEY             PIC X(8).
01  WS-LEN             PIC S9(4) COMP VALUE 20.
01  WS-START-DATA.
    05  WS-START-ID    PIC X(8).
    05  FILLER         PIC X(12).
01  WS-PRICE-REC.
    05  WS-PR-ID       PIC X(8).
    05  WS-PR-AMT      PIC S9(7)V99 COMP-3.
LINKAGE SECTION.
01  DFHCOMMAREA.
    05  CA-ID          PIC X(8).
    05  CA-AMT         PIC S9(7)V99 COMP-3.
PROCEDURE DIVISION.
MAIN-PARA.
    IF EIBCALEN = 0
        EXEC CICS RETRIEVE INTO(WS-START-DATA) LENGTH(WS-LEN) END-EXEC
        MOVE WS-START-ID TO WS-KEY
    ELSE
        MOVE CA-ID TO WS-KEY
    END-IF
    EXEC CICS ASKTIME ABSTIME(WS-ABS) END-EXEC
    EXEC CICS FORMATTIME ABSTIME(WS-ABS) YYYYMMDD(WS-DATE) END-EXEC
    EXEC CICS READ FILE('PRICES') INTO(WS-PRICE-REC) RIDFLD(WS-KEY) RESP(WS-RESP) END-EXEC
    IF EIBCALEN > 0
        IF WS-RESP = DFHRESP(NORMAL)
            MOVE WS-PR-AMT TO CA-AMT
        ELSE
            MOVE ZERO TO CA-AMT
        END-IF
    END-IF
    EXEC CICS RETURN END-EXEC.
