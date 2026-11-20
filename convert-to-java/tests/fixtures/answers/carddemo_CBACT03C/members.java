    /** XREFFILE-FILE: indexed, record FD-XREFFILE-REC (50 bytes), key FD-XREF-CARD-NUM (bytes 0-15). */
    private final CobolFile xreffileFile = CobolFile.indexed("XREFFILE", 50, new CobolFile.Key(0, 16, false));

    public int run(String parm) {
        procedureDivision();
        return ReturnCode.get();
    }

    void procedureDivision() {
        Console.display("START OF EXECUTION OF PROGRAM CBACT03C");
        xreffileOpen();
        while (!ws.getEndOfFile().equals("Y")) {
            if (ws.getEndOfFile().equals("N")) {
                xreffileGetNext();
                if (ws.getEndOfFile().equals("N")) {
                    Console.display(ws.getCardXrefRecord().area());
                }
            }
        }
        xreffileClose();
        Console.display("END OF EXECUTION OF PROGRAM CBACT03C");
    }

    void xreffileGetNext() {
        String status = xreffileFile.read(ws.getFdXreffileRec().area());
        Text.set(ws.getXreffileStatus().area(), status);
        if (status.equals("00")) {
            ws.getCardXrefRecord().area().moveFrom(ws.getFdXreffileRec().area());
            ws.setApplResult(0);
            Console.display(ws.getCardXrefRecord().area());
        } else if (status.equals("10")) {
            ws.setApplResult(16);
        } else {
            ws.setApplResult(12);
        }
        if (ws.isApplAok()) {
            return;
        }
        if (ws.isApplEof()) {
            ws.setEndOfFile("Y");
        } else {
            Console.display("ERROR READING XREFFILE");
            ws.getIoStatus().area().moveFrom(ws.getXreffileStatus().area());
            displayIoStatus();
            abendProgram();
        }
    }

    void xreffileOpen() {
        ws.setApplResult(8);
        String status = xreffileFile.open(CobolFile.Mode.INPUT);
        Text.set(ws.getXreffileStatus().area(), status);
        ws.setApplResult(status.equals("00") ? 0 : 12);
        if (!ws.isApplAok()) {
            Console.display("ERROR OPENING XREFFILE");
            ws.getIoStatus().area().moveFrom(ws.getXreffileStatus().area());
            displayIoStatus();
            abendProgram();
        }
    }

    void xreffileClose() {
        ws.setApplResult(8);
        String status = xreffileFile.close();
        Text.set(ws.getXreffileStatus().area(), status);
        if (status.equals("00")) {
            ws.setApplResult(ws.getApplResult() - ws.getApplResult());
        } else {
            ws.setApplResult(12);
        }
        if (!ws.isApplAok()) {
            Console.display("ERROR CLOSING XREFFILE");
            ws.getIoStatus().area().moveFrom(ws.getXreffileStatus().area());
            displayIoStatus();
            abendProgram();
        }
    }

    void abendProgram() {
        Console.display("ABENDING PROGRAM");
        ws.setTiming(0);
        ws.setAbcode(999);
        Platform.CEE3ABD(ws.getAbcode(), ws.getTiming());
    }

    void displayIoStatus() {
        String io = ws.getIoStatus().area().string();
        if (!io.chars().allMatch(Character::isDigit) || ws.getIoStatus().getIoStat1().equals("9")) {
            ws.getIoStatus04().area().slice(0, 1).moveFrom(ws.getIoStatus().area().slice(0, 1));
            ws.setTwoBytesBinary(0);
            ws.getTwoBytesAlpha().setTwoBytesRight(ws.getIoStatus().getIoStat2());
            ws.getIoStatus04().setIoStatus0403(new java.math.BigDecimal(ws.getTwoBytesBinary()));
        } else {
            Text.set(ws.getIoStatus04().area(), "0000");
            ws.getIoStatus04().area().slice(2, 2).moveFrom(ws.getIoStatus().area());
        }
        Console.display("FILE STATUS IS: NNNN", ws.getIoStatus04().area());
    }
