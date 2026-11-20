# XREFFILE-FILE: indexed, record FD-XREFFILE-REC (50 bytes), key FD-XREF-CARD-NUM (bytes 0-15).
xreffile_file = None


def run(self, parm: str) -> int:
    self.xreffile_file = CobolFile.indexed("XREFFILE", 50, Key(0, 16))
    self.procedure_division()
    return program.return_code()


def procedure_division(self) -> None:
    console.display("START OF EXECUTION OF PROGRAM CBACT03C")
    self.xreffile_open()
    while self.ws.end_of_file != "Y":
        if self.ws.end_of_file == "N":
            self.xreffile_get_next()
            if self.ws.end_of_file == "N":
                console.display(self.ws.card_xref_record.area())
    self.xreffile_close()
    console.display("END OF EXECUTION OF PROGRAM CBACT03C")


def xreffile_get_next(self) -> None:
    status = self.xreffile_file.read(self.ws.fd_xreffile_rec.area())
    set_text(self.ws.xreffile_status.area(), status)
    if status == "00":
        self.ws.card_xref_record.area().move_from(self.ws.fd_xreffile_rec.area())
        self.ws.appl_result = 0
        console.display(self.ws.card_xref_record.area())
    elif status == "10":
        self.ws.appl_result = 16
    else:
        self.ws.appl_result = 12
    if self.ws.is_appl_aok():
        return
    if self.ws.is_appl_eof():
        self.ws.end_of_file = "Y"
    else:
        console.display("ERROR READING XREFFILE")
        self.ws.io_status.area().move_from(self.ws.xreffile_status.area())
        self.display_io_status()
        self.abend_program()


def xreffile_open(self) -> None:
    self.ws.appl_result = 8
    status = self.xreffile_file.open(INPUT)
    set_text(self.ws.xreffile_status.area(), status)
    self.ws.appl_result = 0 if status == "00" else 12
    if not self.ws.is_appl_aok():
        console.display("ERROR OPENING XREFFILE")
        self.ws.io_status.area().move_from(self.ws.xreffile_status.area())
        self.display_io_status()
        self.abend_program()


def xreffile_close(self) -> None:
    self.ws.appl_result = 8
    status = self.xreffile_file.close()
    set_text(self.ws.xreffile_status.area(), status)
    self.ws.appl_result = self.ws.appl_result - self.ws.appl_result if status == "00" else 12
    if not self.ws.is_appl_aok():
        console.display("ERROR CLOSING XREFFILE")
        self.ws.io_status.area().move_from(self.ws.xreffile_status.area())
        self.display_io_status()
        self.abend_program()


def abend_program(self) -> None:
    console.display("ABENDING PROGRAM")
    self.ws.timing = 0
    self.ws.abcode = 999
    platform.CEE3ABD(self.ws.abcode, self.ws.timing)


def display_io_status(self) -> None:
    io = self.ws.io_status.area().string()
    if not io.isdigit() or self.ws.io_status.io_stat1 == "9":
        self.ws.io_status_04.area().slice(0, 1).move_from(self.ws.io_status.area().slice(0, 1))
        self.ws.two_bytes_binary = 0
        self.ws.two_bytes_alpha.two_bytes_right = self.ws.io_status.io_stat2
        self.ws.io_status_04.io_status_0403 = self.ws.two_bytes_binary
    else:
        set_text(self.ws.io_status_04.area(), "0000")
        self.ws.io_status_04.area().slice(2, 2).move_from(self.ws.io_status.area())
    console.display("FILE STATUS IS: NNNN", self.ws.io_status_04.area())
