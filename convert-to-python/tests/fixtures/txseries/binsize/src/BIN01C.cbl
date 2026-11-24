      * A record holding binary items whose size differs under Micro Focus without IBMCOMP (PIC 99 COMP: IBM 2
      * bytes, Micro Focus 1; PIC 9(5) COMP: IBM 4, Micro Focus 3): under the aix profile (binary_size mf) codemap
      * gives their records no layout. Written for the converter tests (no client material).
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BIN01C.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-REC.
           05 WS-N           PIC 99 COMP.
           05 WS-T           PIC X(4).
       01  WS-OUT            PIC X(6).
       01  WS-WHOLE          PIC S9(9) COMP.
           COPY BINREC.
       PROCEDURE DIVISION.
       0000-MAIN.
           MOVE WS-REC TO WS-OUT
           MOVE BIN-REC TO WS-OUT
           GOBACK.
