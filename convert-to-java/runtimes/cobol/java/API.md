# Runtime `runtime.cobol` (Java)

Generated from the sources by tools/runtime_api.py. Converted code calls these; it never re-implements
them. Package: `<base package>.runtime.cobol`.

### public final class Area
Bytes of storage: a whole record or a view of part of one. Views share the bytes (REDEFINES, groups).
- `static Area of(int length)` — New storage of `length` bytes, every byte X'00' (storage no VALUE sets, as the oracle compiles).
- `static Area wrap(byte[] bytes)`
- `static Area text(String s)`
- `Area slice(int offset, int length)`
- `int length()`
- `byte get(int i)`
- `void put(int i, byte b)`
- `byte[] bytes()`
- `void bytes(byte[] b)`
- `void fill(byte b)`
- `void spaces()`
- `void moveFrom(Area src)` — Group move: the source bytes, cut or padded with spaces on the right.
- `String string()`

### public final class Arith
Storing an arithmetic result (COMPUTE, ADD, ... [ROUNDED] [ON SIZE ERROR]) as GnuCOBOL -std=ibm does.

### public record Result(BigDecimal value, boolean sizeError)
The value the target holds after the statement, and whether the result did not fit (a size error). ROUNDED rounds half away from zero; otherwise the excess fraction is dropped.
- `static Result fit(BigDecimal v, Pic p, boolean rounded)`
- `static boolean store(Area a, Pic p, BigDecimal v, boolean rounded)` — Statement without ON SIZE ERROR: the target gets the truncated value; returns the size error.
- `static boolean storeOnSizeError(Area a, Pic p, BigDecimal v, boolean rounded)` — Statement with ON SIZE ERROR: on a size error the target keeps its value; returns the size error.

### public final class Clock
The one clock FUNCTION CURRENT-DATE, ACCEPT FROM DATE/DAY/TIME/DAY-OF-WEEK and CEELOCT read. Frozen by RUNTIME_CLOCK (or COB_CURRENT_DATE, as the oracle sets it) = "YYYY/MM/DD HH:MM:SS": hundredths 00, offset +0000.
- `static LocalDateTime now()`
- `static String currentDate()` — FUNCTION CURRENT-DATE: YYYYMMDDHHMMSShh+hhmm (21 characters).
- `static String date()`
- `static String date8()`
- `static String day()`
- `static String day8()`
- `static String time()` — ACCEPT FROM TIME: HHMMSShh.
- `static String dayOfWeek()` — ACCEPT FROM DAY-OF-WEEK: 1 = Monday ... 7 = Sunday.

### public final class CobolFile
A COBOL file as GnuCOBOL -std=ibm runs it: every verb returns the two-character file status (also in status()). Physical forms: sequential = fixed records with no line ends (variable: a 4-byte header, length big-endian then two zero bytes); line = one record per line, trailing spaces dropped; indexed = each record (record-length bytes) then LF, in the order written, which keeps duplicate alternate keys in write order across runs (unloaded() gives the primary-key order the oracle compares); relative = 8-byte slot number then the record. The file name comes from DD_<assign> (then dd_<assign>), else the assign name itself.

### public enum Org

### public enum Mode

### public record Key(int offset, int length, boolean duplicates)
- `static CobolFile sequential(String assign, int recordLength)`
- `static CobolFile variable(String assign, int maxLength)`
- `static CobolFile line(String assign, int recordLength)`
- `static CobolFile relative(String assign, int recordLength)`
- `static CobolFile indexed(String assign, int recordLength, Key primary, Key... alternates)`
- `String status()`
- `int length()` — Bytes of the last record read (variable records); the record length otherwise.
- `static Path path(String assign)`
- `String open(Mode m)`
- `String close()`
- `static void closeAll()` — Closes every file still open (GnuCOBOL's implicit CLOSE at the end of the run).
- `String read(Area rec)` — READ [NEXT]: the next record (in the current key order for indexed and relative files).
- `String readNext(Area rec)`
- `String readPrevious(Area rec)`
- `String write(Area rec)`
- `String write(Area rec, int length)` — WRITE of a variable record: its first `length` bytes.
- `String rewrite(Area rec)` — REWRITE: sequential files replace the record last read; indexed files the record with the key in rec.
- `String delete(Area rec)` — DELETE: indexed files the record with the key in rec; relative files the record last read.
- `String readKey(Area rec)` — READ ... KEY IS: the record whose key (primary, or alternate `k` >= 1) equals the key bytes in rec.
- `String readKey(Area rec, int k)`
- `String start(Area rec, String op)` — START KEY IS =, >=, > (primary key, or alternate `k`): positions before the first matching record.
- `String start(Area rec, String op, int k)`
- `String writeAt(long slot, Area rec)`
- `String readAt(long slot, Area rec)`
- `String startAt(long slot, String op)`
- `long slot()` — The slot number of the record last read (RELATIVE KEY after READ NEXT).
- `static byte[] unloaded(Path file, int recordLength, Key primary) throws IOException` — An indexed file in its unloaded form: records in primary-key order, each record-length bytes then LF.

### public final class Console
DISPLAY: each item's bytes in order, then a line end, on stdout (or stderr: UPON SYSERR). Items are Strings (literals, already-formatted text) or Areas (their bytes as stored); use Num.display for numeric items.
- `static synchronized void streams(OutputStream o, OutputStream e)`
- `static synchronized void reset()`
- `static void display(Object... items)`
- `static void displayErr(Object... items)`

### public final class Edited
Numeric-edited pictures: formatting a value (MOVE to an edited item) and reading one back (de-editing).
- `static String format(Pic p, BigDecimal v)`
- `static BigDecimal value(Pic p, String text)` — De-editing: the digits of an edited item, negative when it shows -, CR or DB.

### public final class Env
The environment the program sees: the process environment, overridden in-process by tests (DD_<name>, the clock).
- `static synchronized String get(String name)`
- `static synchronized void override(Map<String, String> values)`
- `static synchronized void clear()`

### public final class Field
An elementary item at an offset of a record or storage area, described by its source text: what generated record classes read and write through. Writing follows MOVE (truncation, padding, editing).
- `static Field of(String source, int offset, int length)`
- `Field at(int delta)` — The same item `delta` bytes further (an occurrence of a table).
- `Pic pic()`
- `Area in(Area a)`
- `BigDecimal number(Area a)`
- `int intValue(Area a)`
- `long longValue(Area a)`
- `String text(Area a)`
- `String display(Area a)` — What DISPLAY prints for this item.
- `void set(Area a, BigDecimal v)`
- `void set(Area a, long v)`
- `void set(Area a, String s)`

### public final class Move
MOVE between elementary items, by the categories of source and target (group moves: Area.moveFrom).
- `static void move(Area src, Pic sp, Area dst, Pic dp)`
- `static void move(BigDecimal v, Area dst, Pic dp)` — MOVE of a numeric value (a literal or an expression's result) to an item of any category.
- `static void move(String s, Area dst, Pic dp)` — MOVE of a text literal.

### public final class Num
Numeric items: read and write a value in its storage (display with an EBCDIC overpunch sign, packed, binary big-endian, native little-endian). Writing truncates as MOVE does: the fraction past the scale, the high-order digits past the PICTURE (binary: past its bytes, as GnuCOBOL -std=ibm does).
- `static BigDecimal get(Area a, Pic p)`
- `static void set(Area a, Pic p, BigDecimal v)`
- `static void set(Area a, Pic p, long v)`
- `static String display(Area a, Pic p)` — What DISPLAY prints for a numeric item, as GnuCOBOL does: display storage shows its digits with a trailing sign when signed; packed shows a leading '-' when negative; binary shows the digits a value of its byte size can have (5, 10 or 20) with a leading sign when signed. No decimal point is shown.

### public final class OracleCase
Runs a converted program on a recorded case of the original (case.json, in/, out/ as the oracle records them) and compares: exit status, stdout, stderr and each output file byte for byte (indexed files in unloaded form). Each file's DD resolves to a work path through DD_<dd>; the clock is frozen at the case's clock.

### public record Result(int rc, byte[] stdout, byte[] stderr, Map<String, byte[]> files)
- `static Result run(Path caseDir, Function<String, Integer> entry) throws IOException` — Runs `entry` (parm -> RETURN-CODE) on the case in `caseDir`, in a fresh work folder.
- `static List<String> compare(Path caseDir, Result r) throws IOException` — The differences from the recorded run (empty when identical).

### public final class Pic
A COBOL elementary item's description, parsed from its source text ("PIC S9(9)V99 COMP-3").

### public enum Category

### public enum Storage
- `static Pic of(String source)`
- `boolean isNumeric()`

### public final class Platform
The vendor run-time routines and system copybooks of the platform catalog (runtimes/<language>/platform.json lists what is implemented). Each routine follows the catalog entry's behaviour.
- `static void CEE3ABD(int abcode, int timing)` — CEE3ABD abcode, timing: "CEE3ABD ABCODE=<n> TIMING=<t>" on stderr, RETURN-CODE = abcode, the run stops.
- `static void CEE3ABD(Area abcode, Area timing)`
- `static void CEE3ABD()` — Called without arguments: "CEE3ABD (no arguments)" and code 999.

### public record Days(int lilian, int msgNo)
- `static Days ceedays(String date, String picture)` — CEEDAYS for the text of a date and its picture (YYYY, YY, MM, DD, DDD; other characters are placeholders).
- `static void CEEDAYS(Area date, Area picture, Area lilian, Area fc)` — CEEDAYS input_char_date, picture_string (VSTRINGs), output_Lilian_date (fullword), fc (12 bytes).
- `static void CEELOCT(Area lilian, Area seconds, Area gregorian, Area fc)` — CEELOCT output_Lilian (fullword), output_seconds (8-byte float), output_Gregorian (17 chars), fc.
- `static int CBL_TOUPPER(Area s, int length)`
- `static int CBL_TOLOWER(Area s, int length)`
- `static int CBL_DELETE_FILE(Area name)` — CBL_DELETE_FILE: 0 when deleted; 35 (file not found) otherwise, also put in RETURN-CODE.
- `static int DSNTIAC(Area eib, Area commarea, Area sqlca, Area message, Area lrecl)` — DSNTIAC: the SQLCA formatted as text lines of lrecl characters into message (a halfword length, then the text). The wording is this runtime's, not Db2's message catalog: SQLCODE, SQLSTATE and SQLERRM.
- `static String constant(String copybook, String name)` — A constant of a platform copybook, read as platform:<COPYBOOK>#<NAME>: the character the copybook declares. A name with no known value fails loudly (report it; never guess a byte).
- `static Area dfheiblk()` — DFHEIBLK: the EXEC interface block the CICS translator passes implicitly (fields zero).

### public final class Program
Runs a program's entry the way a run unit ends: RETURN-CODE starts at 0, STOP RUN ends it, every file still open is closed (GnuCOBOL's implicit CLOSE). Returns RETURN-CODE; the process exit status is exitStatus(rc).
- `static int run(Runnable entry)`
- `static int exitStatus(int rc)` — The exit status a shell sees: RETURN-CODE modulo 256 (999 gives 231).

### public final class Provided
Routines with no source in the application, written by hand from their documented behaviour (the oracle runs the same behaviour as oracle/provided/<NAME>/<NAME>.cbl). platform.json lists them under "provided".
- `static void COBDATFT(Area rec)` — COBDATFT (CardDemo's assembler date routine), on the 80-byte CODATECN-REC: type X(1), input date X(20), output type X(1), output date X(20), error message X(38). Type '1' (YYYYMMDD in), output type not '2': output bytes 1-10 = YYYY-MM-DD, bytes 11-20 unchanged. Type '2' (YYYY-MM-DD in), output type not '1': output bytes 1-8 = YYYYMMDD, bytes 9-20 unchanged. Anything else: the message is 'INVALID INPUT' padded with spaces, nothing else changes. A '-' in input byte 5 is not checked (the assembler compares the whole field with its literal pool). RETURN-CODE is 0 on every path.

### public final class ReturnCode
The RETURN-CODE special register.
- `static int get()`
- `static void set(int v)`

### public final class Sort
SORT and MERGE: stable (ties keep their input order), keys compared as bytes or, with a Pic, by value.

### public record Key(int offset, int length, boolean ascending, Pic pic)
- `static Key asc(int offset, int length)`
- `static Key desc(int offset, int length)`
- `static Comparator<byte[]> comparator(List<Key> keys)`
- `static List<byte[]> sort(List<byte[]> records, List<Key> keys)`
- `static String sort(List<Key> keys, int length, CobolFile using, CobolFile giving)` — SORT ... USING in GIVING out (the files are closed; record areas of `length` bytes).
- `Work(int length)`
- `void release(Area rec)`
- `void sort(List<Key> keys)`
- `boolean returnRecord(Area rec)`

### public final class Sql
EXEC SQL over JDBC: host variables in (values, with an optional null indicator) and out (an Area and its Pic, with an optional indicator set to -1 for NULL), the result in the program's SQLCA (SQLCODE, SQLSTATE, SQLERRM, SQLERRD(3) = rows). Statements use ? markers in host-variable order.
- `static void connect(Connection c)`

### public record In(Object value)
An input host variable: its value (null when its indicator is negative).
- `static In of(Area a, Pic p)`
- `static In of(Area a, Pic p, Area indicator)`

### public record Out(Area area, Pic pic, Area indicator)
An output host variable: where the column goes, and its indicator (may be null).
- `static Out of(Area a, Pic p)`
- `Sqlca(Area a)`
- `static Sqlca create()`
- `Area area()`
- `int code()`
- `String state()`
- `String message()`
- `int rows()`
- `static int selectInto(Sqlca ca, String sql, In[] in, Out... out)` — SELECT ... INTO: one row gives 0, none +100 (02000), more than one -811 (21000).
- `static int execute(Sqlca ca, String sql, In... in)` — INSERT, UPDATE, DELETE: a searched UPDATE or DELETE of no row gives +100 (02000).
- `Cursor(String sql)`
- `int open(Sqlca ca, In... in)`
- `int fetch(Sqlca ca, Out... out)`
- `int close(Sqlca ca)`

### public final class StopRun extends RuntimeException
STOP RUN (and an abend): ends the run with RETURN-CODE as it stands, or with `code` when given.
- `StopRun()`
- `StopRun(int code)`

### public final class Strings
STRING, UNSTRING and INSPECT as GnuCOBOL runs them. Pointers are 1-based, as in COBOL. INSPECT takes one TALLYING or REPLACING clause per call: a statement with several clauses is several calls, in order.

### public record Part(String text, String delimitedBy)
A sending item of STRING: its text, cut before the first `delimitedBy` (null = DELIMITED BY SIZE).
- `static Part size(String text)`
- `static Part size(Area a)`
- `static Part by(String text, String delimiter)`
- `static Part by(Area a, String delimiter)`

### public record StringResult(int pointer, boolean overflow)
- `static StringResult string(Area into, int pointer, Part... parts)`

### public record Delim(String text, boolean all)
- `static Delim of(String text)`
- `static Delim all(String text)`

### public record Target(Area area, Pic pic)
A receiving item of UNSTRING; pic null = alphanumeric.
- `static Target of(Area a)`
- `static Target of(Area a, Pic p)`

### public record UnstringResult(String[] delimiters, int[] counts, int pointer, int tally, boolean overflow)
delimiters[i] / counts[i]: what DELIMITER IN and COUNT IN of target i receive (null: target not reached).
- `static UnstringResult unstring(Area src, int pointer, List<Delim> delims, Target... targets)`
- `static int tally(Area a, String mode, String what, String before, String after)` — INSPECT TALLYING FOR ALL x | LEADING x | CHARACTERS [BEFORE/AFTER INITIAL ...] (null = no phrase).
- `static void replace(Area a, String mode, String what, String by, String before, String after)` — INSPECT REPLACING ALL | LEADING | FIRST x BY y, or CHARACTERS BY y [BEFORE/AFTER INITIAL ...].
- `static void convert(Area a, String from, String to, String before, String after)` — INSPECT CONVERTING from TO to [BEFORE/AFTER INITIAL ...].

### public final class Text
Alphanumeric items: one byte per character, padded with spaces or cut, on the right (left when JUSTIFIED).
- `static String get(Area a)`
- `static void set(Area a, Pic p, String s)`
- `static void set(Area a, String s)`
