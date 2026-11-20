# COBOL: notes for converters

- `cobol-program`: a module with no types of its own; its data is the `fields` (WORKING-STORAGE, LINKAGE) and the
  record layouts it copies (`types`). Every field is a value (`by: value`): MOVE copies bytes.
- `cobol-paragraph`: a routine with no parameters and no return value; it works on the program's fields. `PERFORM`
  is a static call. Control falls from the end of one paragraph into the next unless the paragraph ends with
  `GO TO`, `GOBACK`, `STOP RUN` or `EXEC CICS RETURN`; the routine graph says which.
- `cobol-record`, `cobol-redefines`: fixed layouts with byte `offset` and `length`. A REDEFINES field (`overlays`)
  shares the storage of the field it names: writing one changes the other.
- `cobol-cics-commarea`: the program's parameters, passed by reference; changes are seen by the caller.
- MOVE to a shorter `text` field truncates on the right; to a longer one pads with spaces. MOVE to a numeric field
  truncates high-order digits silently (`overflow: truncate-high`) unless `ON SIZE ERROR` is coded
  (`overflow: error-branch`). `ROUNDED` is `rounding: half-up`; without it, `truncate`.
- 88 levels (`conditions`): `IF WS-OK` tests the field against the listed values; `SET WS-OK TO TRUE` moves the
  first value.
- CICS `READ ... UPDATE` locks the record until `REWRITE`, `UNLOCK` or the end of the task; `EXEC CICS RETURN` ends
  the task and commits (`transactions`).
