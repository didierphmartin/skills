# Languages

## COBOL

- Read the header comment and the first paragraph of a program first (`outline` returns them): they usually state
  the purpose.
- A dynamic CALL, XCTL or LINK (`CALL WS-PGM-NAME`, `PROGRAM(WS-PGM)`) whose target the program sets from a literal
  (`MOVE 'ACCTUPD' TO WS-PGM-NAME`, or `VALUE 'ACCTUPD'`) appears as a `calls` edge with `how: resolved-literal`;
  state it as fact and cite its evidence (the CALL line and the line that sets the name). Whatever stays in
  `unresolved` (reason `dynamic CALL`, or `... (partly resolved)` when some assignments could not be read) goes
  under Gaps with its expression; for a partly resolved one, the resolved targets are already edges and the rest
  is unknown. Never guess a target.
- Copybooks (`COPY`) explain record layouts: an `includes` edge to a copybook named like a table or file tells you
  what data the program handles.
- CICS `EXEC CICS LINK` and `XCTL` are calls.
- A program that is called but not found in the folder is `missing`: list it under Gaps.

## ksh

Not yet extracted.

## Java

Not yet extracted.

## C/C++

Not yet extracted.
