       01  ORDMAPI.
           02  FILLER           PIC X(12).
           02  ORDIDL           PIC S9(4) COMP.
           02  ORDIDF           PIC X.
           02  FILLER REDEFINES ORDIDF.
               03  ORDIDA       PIC X.
           02  ORDIDI           PIC X(8).
           02  ORDAMTL          PIC S9(4) COMP.
           02  ORDAMTF          PIC X.
           02  FILLER REDEFINES ORDAMTF.
               03  ORDAMTA      PIC X.
           02  ORDAMTI          PIC X(12).
       01  ORDMAPO REDEFINES ORDMAPI.
           02  FILLER           PIC X(12).
           02  FILLER           PIC X(3).
           02  ORDIDO           PIC X(8).
           02  FILLER           PIC X(3).
           02  ORDAMTO          PIC ZZZZ,ZZ9.99-.
