# The job runner, its data sets and the batch window (`batch/`)

A program that writes JCL to a transient data queue read by the internal reader submits a job (design D4: the
operation `submit` of the `jobs` resource, `resources.json jobs[]`). The generated backend has a minimal job runner
for those jobs: no JES, no CICS emulation beyond this page. It reads the records the program wrote, expands the
procedures the design approved, and runs each step: a program of the converted batch project (`build.py
--batch-project`), or one of two utilities, IDCAMS REPRO and DFSORT, in the subset below. **Anything outside the
subset is refused, never approximated**: the job ends `jcl_error` with the statement and the reason.

Each behaviour cites the IBM manual it comes from (IBM Documentation, z/OS library; the topic named; the IDCAMS quotes are from SC23-6846-60, z/OS 3.1):
- **JCL**: *z/OS MVS JCL Reference* (SA23-1385);
- **internal reader**: *z/OS MVS Programming: Authorized Assembler Services Guide*, "Using the internal reader";
- **IDCAMS**: *z/OS DFSMS Access Method Services Commands* (SC23-6846);
- **DFSORT**: *DFSORT Application Programming Guide* (SC23-6878);
- **messages**: *z/OS MVS System Messages, Vol 6 (GOS-IEA)* (IDC…), *DFSORT Messages, Codes and Diagnosis Guide*
  (ICE…).

## The hand-off (`adapter/screen_io.py`)

The records a task writes to a queue that is a design job's `queue` go to `Runner.submit(job, records, owner)`
(`batch/runner.py`) once a record `/*EOF` is written ("Using the internal reader": `/*EOF` ends the job and makes it
eligible to run; the line belongs to the job it ends). Records after the last `/*EOF` wait for the next one, in the
backend process. The job is the operation's `job` (resources.json), else the queue's only job. The owner is the
claim holding the login's user id (no login: none). The operation's response carries `job_id` (the first job the
call submitted; null when none). The program's answer is the program's: a job that ends `jcl_error` does not
change it.

## JCL (`batch/jcl.py`)

| | the subset | refused |
|---|---|---|
| statements ("JCL statement fields") | `//name operation operands comments`, columns 1-71 (72-80 not read); `//*` comments; the null statement `//` ends the job; `/*EOF` ends it ("Using the internal reader") | a JES2 / JES3 control statement (`/*JOBPARM`, ...); data outside a DD `*` / `DATA` |
| continuation ("Continuing JCL statements") | an operand field ending with a comma, continued on the next `//` statement after one or more blanks | a quoted string continued across lines |
| JOB ("JOB statement") | positional accounting and programmer fields; CLASS, MSGCLASS, MSGLEVEL, NOTIFY (accepted: they direct JES output and notification, nothing here) | any other parameter, COND among them |
| JCLLIB ("JCLLIB statement") | `ORDER=`: accepted; the procedures are the design's (`jobs[].procs`), whatever library it names | other parameters; a procedure the design does not hold |
| JOBLIB / STEPLIB DD | ignored: the programs are the converted ones | |
| EXEC ("EXEC statement") | `PGM=` with `PARM=` (a program's parameter; IDCAMS: `MARGINS(l r)` only; DFSORT: none); `PROC=` or the procedure as first positional, with symbolic parameters | COND, IF/THEN/ELSE/ENDIF, SET, INCLUDE, OUTPUT, any other EXEC parameter; a step name used twice |
| procedures ("Using cataloged and in-stream procedures") | the design's procedures, nested (up to 15); steps named `jobstep.procstep[.procstep]` | in-stream procedures (PROC / PEND in the job) |
| symbols ("Using system symbols and JCL symbols") | `&NAME` (a period after it ends it) in a procedure's operands, from the EXEC's value or the PROC statement's default | an undefined symbol; a symbol given but not used by the procedure; a symbol in the job's own statements (NOTIFY's `&SYSUID` aside: NOTIFY is not read); `&&` temporary data sets |
| overrides ("Modifying a DD statement in a procedure", "Adding a DD statement to a procedure") | `procstep.ddname` after the EXEC PROC: an in-stream (`*`, DATA) or DUMMY override replaces the DD; otherwise each parameter given replaces the procedure's (an empty value nullifies it); a DD name the step does not have is added | an override naming no procedure step, or a step the procedure does not have; an override of a step that calls a procedure |
| DD ("DD statement") | DSN / DSNAME, DISP, UNIT and SPACE (no effect), DCB / LRECL / RECFM (F, FB) / BLKSIZE, SYSOUT, `*` and `DATA` in-stream data up to `/*` (DD `*` also up to the next `//`), DUMMY, `DSN=NULLFILE` (DUMMY) | DLM, concatenations, any other parameter; RECFM other than F / FB |
| DISP ("DISP parameter") | NEW (normal CATLG or DELETE), OLD, SHR (normal KEEP, CATLG, DELETE) | MOD, PASS, UNCATLG; `(NEW,KEEP)` |
| generations ("Relative generation number") | `(+1)` makes the job's new generation (DISP=NEW, cataloged at its step's end), `(0)`, `(-n)` as the catalog stood when the job first named the group | `(+2)` and beyond |

The submitted job's steps must be the design's (`jobs[].steps`: the same names in the same order), each running
what the design says: `program:<id>` the program of that name, `utility:repro` PGM=IDCAMS, `utility:sort` PGM=SORT
or ICEMAN; `refused:<reason>` ends the job `jcl_error` with the reason. Every data set a DD names must be one of the
design's (`jobs[].datasets`).

## Data sets (`batch/datasets.py`, `scripts/load.py dataset`)

Records are in the runtime's form (one latin-1 character per byte, as the converted programs read them). A data
set's binding (design D4, ruling P11):

- **`store:<id>`** — the online store's table. An input is exported in key order (the profile's collation). A job
  outside a batch window reads every store it allocates from **one snapshot** taken when it starts (one database
  transaction, REPEATABLE READ on MySQL and Postgres), so the online updates beside it do not mix into it. A step
  that writes a store — REPRO into it, a program opening it for output, I-O or EXTEND — waits: outside a window the
  job is **`held`**: what its earlier steps cataloged is removed (their data sets and generations, outputs and
  condition codes), and it runs again **from its first step** when a window starts, so it reads the stores as they
  are then and never writes back records read before the online updates made since; inside one, its records are applied to the table at the step's end through the data loader's
  codec (REPRO: insert, or replace by key with REPLACE; a program: the table made to hold the file it left), in
  the step's database transaction. A store is allocated as it is: DISP=SHR or OLD, no generation, not deleted.
- **`catalog`** — `DATA_DIR/datasets/<name>/` (`data`: the records back to back; `meta.json`: `lrecl`, `org`
  sequential | indexed, `key`); a generation data group's generations in `<base>/G<nnnn>V00/`; a partitioned data
  set's member is the data set `NAME(MEMBER)`. A data set is written whole (a temporary folder renamed over the old
  one). A data set a step reads that the catalog does not hold ends the job **`jcl_error`** naming it (P11), the
  steps before it done. `scripts/load.py dataset --dsn <name> --file <path> --lrecl <n> [--key <offset>,<length>]
  [--form fixed|lines|unloaded]` loads one (D8): a catalog data set of the design's jobs, from the same export the
  tables come from; with `--key` a key-sequenced one (kept in key order; a key given twice is refused).

The generations are all kept (no GDG limit is defined: the site's DEFINE GDG is not in the design).

## A step (`batch/runner.py`, `batch/step.py`)

1. Its DD statements are allocated: SYSOUT, DUMMY, in-stream data (80-byte records), a store's snapshot, a catalog
   data set (it must be there for OLD / SHR, must not be for NEW).
2. It runs:
   - **a program**: `<batch package>.batch.run(program, parm)` in a process of its own (`python -m batch.step`),
     the converted program unchanged, with `DD_<ddname>` naming each DD's file, the backend's clock (`RUNTIME_CLOCK`
     when set, D7), and of the backend's environment only PATH, the locale (LANG, LC_*), TZ and the temporary
     folder (never JWT_SECRET, BATCH_WINDOW_TOKEN, DATABASE_URL or any other setting) and the condition code its RETURN-CODE. Each input is put in the file in the form the program's
     file has when it opens it (sequential: records back to back; indexed: each record then a LF; line
     sequential: one per line), after checking that the program's record length is the data set's; a file the step
     has no DD for is not found (status 35); an output's DCB LRECL must be the program's record length. Its DISPLAY
     output (stdout, then stderr) is the step's SYSOUT. Relative and variable-length files are refused. A program
     that fails (an exception of the converted code) ends the job; the step has no condition code and the job's
     `error` names it.
   - **IDCAMS** or **DFSORT** (below), in the backend's process.
3. At its end, whatever its condition code, what it wrote is kept: the store writes (one database transaction),
   then the data sets and generations, cataloged (DISP normal CATLG; DELETE: not kept), each SYSOUT and output data
   set copied to the job's outputs. A VSAM REPRO that ends with condition code 8 on duplicate keys keeps the records
   it inserted, as it does on z/OS (VSAM is not transactional). A step's data sets are cataloged once it ended, each
   written whole; a step that ends abnormally (an exception of the converted code, a JCL error, a program still
   running after `BATCH_STEP_SECONDS`, default 3600: stopped, the job's `error` naming the step) keeps nothing.
   Outside a window, a catalog data set a step deletes (DISP=(OLD,DELETE)) or rewrites is first copied to the job's
   `undo/` folder, so that a later hold puts it back (a held job finds its inputs as they were before it ran); a job
   that ends drops that folder.

Steps run in order, every one of them whatever the condition codes before it: no COND or IF is read (refused), and
z/OS runs a step without COND whatever the earlier return codes (z/OS MVS JCL Reference, COND parameter: with COND
omitted no return code test is made; after an abnormal end the remaining steps are bypassed unless they code
COND=EVEN or ONLY). The condition codes are the API's strings (R40).

## IDCAMS REPRO (`batch/utilities.py`)

*z/OS DFSMS Access Method Services Commands*:
- "How to code access method services commands": "For batch processing jobs, the default margins are 2 and 72";
  comments are strings surrounded by `/*` and `*/`. "PARM command", MARGINS(leftmargin rightmargin): the EXEC's
  `PARM='MARGINS(l r)'` changes them (the right greater than the left); only the columns between the margins are
  scanned, and "you can use respecification of margins to cause the /* and */ characters to be omitted from the
  scan. This causes comments to be treated as commands." So a `/*` starting in column 1 under the default margins
  is not scanned: the rest of its line is read as a command, which is not REPRO and ends the job `jcl_error` naming
  the line. Other PARM options (TEST, GRAPHICS) are refused. A line ending with `-` or `+` continues on the next.
- "REPRO": `REPRO INFILE(dd)|INDATASET(dsn) OUTFILE(dd)|OUTDATASET(dsn) [REPLACE|NOREPLACE]` (abbreviations
  IFILE, OFILE, IDS, ODS, REP, NREP). Into a sequential data set: the records copied (the same record length). Into a
  key-sequenced one (an indexed catalog data set, or a store): each record inserted by key, in ascending key order;
  a record out of key order is IDC3314I, an existing key without REPLACE IDC3316I (condition code 8, the record
  skipped); after four such errors REPRO stops (IDC31467I, condition code 12). With REPLACE a record whose key is
  there replaces it.
- Other commands (DEFINE, DELETE, PRINT, ...) and parameters (FROMKEY, COUNT, SKIP, REUSE, ...) are refused.
- SYSPRINT: the command, IDC0005I (records processed), IDC0001I (the function's highest condition code), IDC0002I
  (the maximum condition code).

## DFSORT (`batch/utilities.py`)

*DFSORT Application Programming Guide*:
- "Control statement format": columns 2-71 (a label in column 1 is refused), `*` comment lines, operands continued
  after a trailing comma, a remark after the operands.
- "SORT control statement": `FIELDS=(p,l,f,o,...)` (`f` CH, ZD or BI, or `FORMAT=f` for all; `o` A or D) or
  `FIELDS=COPY`; EQUALS / NOEQUALS. Records with equal keys keep their input order (EQUALS; under NOEQUALS DFSORT
  leaves that order unspecified, so this is one of its valid outcomes).
- "INCLUDE control statement", "OMIT control statement": `COND=(...)` [,FORMAT=f]: comparisons `field,op,field`
  (the same format; CH of the same length) or `field,op,constant` with EQ NE GT GE LT LE, joined by AND (`&`) and
  OR (`|`), AND before OR, parentheses grouping; constants `C'...'` (padded on the right with blanks or truncated to
  the field's length), `X'...'` (padded with X'00'), decimal numbers (for ZD and BI fields). One INCLUDE or OMIT.
- "OPTION control statement": COPY, EQUALS, NOEQUALS. END ends the statements.
- "Using symbols for fields and constants" (SYMNAMES): `symbol,p,l,f`, `symbol,p,l` and `symbol,constant`
  (`C'...'`, `X'...'`, a decimal number), a remark after the value, `*` comment lines; POSITION, SKIP and ALIGN
  are refused.
- "Data format descriptions": CH compares the characters' bytes in the profile's code page (EBCDIC on z/OS), BI
  the unsigned binary number, ZD the zoned decimal value (a digit in each byte's numeric part, the sign in the zone
  of the last: F, C, A, E positive, B, D negative). On a platform whose code page is not EBCDIC only unsigned digits
  are read (no sign convention is assumed); invalid zoned data is refused.
- MERGE, INREC, OUTREC, OUTFIL, SUM, ALTSEQ and every other statement or format are refused, and so is a PARM on
  the EXEC (DFSORT's run-time options). SORTOUT is a new
  catalog data set (or DUMMY) with SORTIN's record length.
- SYSOUT: the statements, ICE054I (records in and out), ICE052I.

## Jobs and their outputs (`app/jobs.py`, D5)

`GET /jobs` lists the caller's jobs (no login: every job), newest first; `GET /jobs/{id}` one job; `GET
/jobs/{id}/output/{dd}` one output's bytes (`application/octet-stream`): `{dd}` is `<step>.<dd>` (e.g.
`JS10.PS20.REPORT`), or the DD name alone when only one output has it (`REPORT`). A data set's output is
its records back to back; a SYSOUT its lines. Another user's job is 404 `not_found`, as one that does not exist.

A job (`Job`): `status` `running` (from its submission to its end), `held` (waits for a window), `ended` (each step's
`condition_code` as decimal text, null for a step that did not run), `jcl_error` (`error`: `statement`, `reason`);
`error` also names a program that failed in an `ended` job. The jobs live in `DATA_DIR/jobs/<id>/` (`job.json`,
the submitted records, the outputs), with the design's definition of the job as it was at its submission, so any
backend process and the window's command run it. A worker thread in each backend process runs the queued jobs; a
lock file (`DATA_DIR/jobs/.run.lock`) held for the whole of each run makes every process sharing `DATA_DIR` (the
backend's workers, the window's command) run one job at a time, in submission order, so two jobs never take the
same new generation; a job left running by a process that is gone
is ended with an error naming it.

## The batch window (`batch/window.py`, D6)

The API's maintenance mode, started and ended by the operator's command `python -m app.batch window
start|end|status` or by `POST /admin/batch-window {"action": "start"|"end"|"status"}` with `Authorization: Bearer
<BATCH_WINDOW_TOKEN>` (unset: the endpoint is off, 404; a wrong token 401). `start`:

1. new requests get the maintenance answer while the requests in flight drain (every backend process sharing
   `DATA_DIR` publishes its count); at most `BATCH_DRAIN_SECONDS` (default 30): past it the start fails (the
   command exits 1, the endpoint answers 409 `window_not_started`) and the API stays open, as it does when the
   process that drains dies (a draining state whose process is gone reads as open);
2. every API request (GET /openapi.yaml and the window endpoint aside) is answered `503 {"error": "maintenance",
   "message": "The application is closed for batch processing. Please try again later."}` (the design gives no
   other text);
3. the held jobs run in submission order, their store writes allowed, each step at most `BATCH_STEP_SECONDS`;
   `start` answers once they ended (`ran`: their ids); when running them fails, the API opens again and the start
   fails.

`end` opens the API again. A second start runs only the jobs held since: a job runs once.

## Settings

| variable | default | |
|---|---|---|
| `DATA_DIR` | `var/` in the project folder | the jobs, their outputs, the catalog, the window's state |
| `BATCH_DRAIN_SECONDS` | 30 | how long a window's start waits for the requests in flight |
| `BATCH_WINDOW_TOKEN` | none (the endpoint is off) | the token of `POST /admin/batch-window` |
| `BATCH_STEP_SECONDS` | 3600 | how long a step's program may run; past it the program is stopped and the job ends abnormally, naming the step |
