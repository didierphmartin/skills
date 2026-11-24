       IDENTIFICATION DIVISION.
       PROGRAM-ID. TSQ01C.
      * P1c Task 8 fixture: temporary storage and transient data
      * queues. The first COMMAREA byte picks the action; the TS
      * queue is named after the terminal (EIBTRMID).
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-TSQ.
           05  WS-TSQ-PREFIX        PIC X(4) VALUE 'TSQ1'.
           05  WS-TSQ-TERM          PIC X(4) VALUE SPACES.
       01  WS-ITEM                  PIC S9(4) COMP VALUE 0.
       01  WS-NUM                   PIC S9(4) COMP VALUE 0.
       01  WS-LEN                   PIC S9(4) COMP VALUE 0.
       01  WS-RESP                  PIC S9(8) COMP VALUE 0.
       01  WS-DATA                  PIC X(10) VALUE SPACES.
       01  WS-SHORT                 PIC X(4) VALUE SPACES.
       01  WS-MSG.
           05  WS-MSG-TEXT          PIC X(12) VALUE SPACES.
           05  WS-MSG-ITEM          PIC 9(2) VALUE 0.
           05  FILLER               PIC X VALUE SPACE.
           05  WS-MSG-NUM           PIC 9(2) VALUE 0.
           05  FILLER               PIC X VALUE SPACE.
           05  WS-MSG-LEN           PIC 9(2) VALUE 0.
           05  FILLER               PIC X VALUE SPACE.
           05  WS-MSG-DATA          PIC X(10) VALUE SPACES.
       01  WS-COMMAREA              PIC X VALUE 'R'.
       LINKAGE SECTION.
       01  DFHCOMMAREA.
           05  LK-ACTION            PIC X.
       PROCEDURE DIVISION.
       0000-MAIN.
           MOVE EIBTRMID TO WS-TSQ-TERM
           IF EIBCALEN = 0
               PERFORM 1000-WRITE
           ELSE
               EVALUATE LK-ACTION
                   WHEN 'R'
                       PERFORM 2000-READ
                   WHEN 'W'
                       PERFORM 3000-REWRITE
                   WHEN 'D'
                       PERFORM 4000-DELETE
                   WHEN 'L'
                       PERFORM 5000-SHORT
                   WHEN 'T'
                       PERFORM 6000-TD
                   WHEN 'N'
                       PERFORM 8000-NEXT
                   WHEN OTHER
                       PERFORM 7000-TD-UNDEFINED
               END-EVALUATE
           END-IF
           PERFORM 9000-SEND.
       1000-WRITE.
           EXEC CICS DELETEQ TS QUEUE(WS-TSQ) RESP(WS-RESP) END-EXEC
           MOVE 'FIRST ITEM' TO WS-DATA
           EXEC CICS WRITEQ TS QUEUE(WS-TSQ) FROM(WS-DATA)
                     ITEM(WS-ITEM) MAIN
           END-EXEC
           MOVE 'SECOND' TO WS-DATA
           EXEC CICS WRITEQ TS QUEUE(WS-TSQ) FROM(WS-DATA) LENGTH(6)
                     NUMITEMS(WS-NUM) AUXILIARY
           END-EXEC
           MOVE 'WRITTEN' TO WS-MSG-TEXT
           MOVE WS-ITEM TO WS-MSG-ITEM
           MOVE WS-NUM TO WS-MSG-NUM.
       2000-READ.
           EXEC CICS HANDLE CONDITION ITEMERR(2900-ITEMERR) END-EXEC
           MOVE 10 TO WS-LEN
           EXEC CICS READQ TS QUEUE(WS-TSQ) INTO(WS-DATA)
                     LENGTH(WS-LEN) ITEM(2) NUMITEMS(WS-NUM)
           END-EXEC
           MOVE WS-NUM TO WS-MSG-NUM
           MOVE WS-LEN TO WS-MSG-LEN
           EXEC CICS READQ TS QUEUE(WS-TSQ) INTO(WS-DATA) NEXT
           END-EXEC
           MOVE 'READ' TO WS-MSG-TEXT
           MOVE WS-DATA TO WS-MSG-DATA.
       2900-ITEMERR.
           MOVE 'END OF QUEUE' TO WS-MSG-TEXT
           MOVE WS-DATA TO WS-MSG-DATA
           PERFORM 9000-SEND.
       3000-REWRITE.
           MOVE 1 TO WS-ITEM
           MOVE 'REWRITTEN' TO WS-DATA
           EXEC CICS WRITEQ TS QUEUE(WS-TSQ) FROM(WS-DATA)
                     ITEM(WS-ITEM) REWRITE RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(QIDERR)
               MOVE 'NO QUEUE' TO WS-MSG-TEXT
           ELSE
               MOVE 'REWRITTEN' TO WS-MSG-TEXT
           END-IF.
       4000-DELETE.
           EXEC CICS DELETEQ TS QUEUE(WS-TSQ) END-EXEC
           EXEC CICS READQ TS QUEUE(WS-TSQ) INTO(WS-DATA) ITEM(1)
                     RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(QIDERR)
               MOVE 'DELETED' TO WS-MSG-TEXT
           END-IF.
       5000-SHORT.
           MOVE 4 TO WS-LEN
           EXEC CICS READQ TS QUEUE(WS-TSQ) INTO(WS-SHORT)
                     LENGTH(WS-LEN) ITEM(1) RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(LENGERR)
               MOVE 'TRUNCATED' TO WS-MSG-TEXT
           END-IF
           MOVE WS-LEN TO WS-MSG-LEN
           MOVE WS-SHORT TO WS-MSG-DATA.
       6000-TD.
           EXEC CICS HANDLE CONDITION QZERO(6900-TD-EMPTY) END-EXEC
           MOVE 'TD NEW' TO WS-DATA
           EXEC CICS WRITEQ TD QUEUE('TDQ1') FROM(WS-DATA) LENGTH(6)
           END-EXEC
           PERFORM 6100-TD-READ UNTIL WS-NUM > 9
           MOVE 'TD FULL' TO WS-MSG-TEXT.
       6100-TD-READ.
           MOVE 10 TO WS-LEN
           MOVE SPACES TO WS-DATA
           EXEC CICS READQ TD QUEUE('TDQ1') INTO(WS-DATA)
                     LENGTH(WS-LEN)
           END-EXEC
           ADD 1 TO WS-NUM
           MOVE WS-DATA TO WS-MSG-DATA
           MOVE WS-LEN TO WS-MSG-LEN.
       6900-TD-EMPTY.
           EXEC CICS DELETEQ TD QUEUE('TDQ1') END-EXEC
           MOVE 'TD EMPTY' TO WS-MSG-TEXT
           MOVE WS-NUM TO WS-MSG-NUM
           PERFORM 9000-SEND.
       7000-TD-UNDEFINED.
           MOVE 10 TO WS-LEN
           EXEC CICS READQ TD QUEUE('TDQX') INTO(WS-DATA)
                     LENGTH(WS-LEN) RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(QIDERR)
               MOVE 'NO TD QUEUE' TO WS-MSG-TEXT
           END-IF.
       8000-NEXT.
           EXEC CICS HANDLE CONDITION ITEMERR(2900-ITEMERR) END-EXEC
           EXEC CICS READQ TS QUEUE(WS-TSQ) INTO(WS-DATA) NEXT
           END-EXEC
           MOVE 'NEXT' TO WS-MSG-TEXT
           MOVE WS-DATA TO WS-MSG-DATA.
       9000-SEND.
           EXEC CICS SEND TEXT FROM(WS-MSG) ERASE END-EXEC
           EXEC CICS RETURN TRANSID('TS01') COMMAREA(WS-COMMAREA)
                     LENGTH(1)
           END-EXEC.
