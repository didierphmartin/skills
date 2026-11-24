       *> The order passed between the order programs (COMMAREA and TS queue item). Valid in fixed, variable and
       *> Micro Focus free format alike: copied by ORDMENU (variable) and ORDLIST (free).
       01  ORD-COMM.
           05  ORD-ID           PIC X(8) VALUE SPACES.
           05  ORD-AMOUNT       PIC S9(7)V99 COMP-3 VALUE ZERO.
           05  ORD-STATE        PIC X(7) VALUE 'NEW'.
