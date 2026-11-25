# convert-to-python: generated batch launcher; model 435cc21f0c43@f9f2f9068b7f
# design-web-app test fixture: a copy of converted/carddemo-batch-py src/carddemo_batch/batch.py (read as text)
"""The batch programs: each runs as a run unit (RETURN-CODE from 0, STOP RUN ends it, files closed at the
end). `python -m carddemo_batch.batch <program> [parm]`: the exit status is RETURN-CODE modulo 256."""
from __future__ import annotations

import sys

from carddemo_batch.runtime.cobol import profiles as _profiles
from carddemo_batch.runtime.cobol import program as _program
from carddemo_batch.app.cbtrn03c import Cbtrn03c

PROGRAMS = ['CBTRN03C']
# the application's platform profile (model.json `platform_profile`): every program runs under it
PROFILE: dict = {'name': 'zos', 'source': 'default', 'encoding': 'cp037', 'collation': 'cp037', 'cics': 'cics-ts', 'definitions': 'csd', 'dialect': 'ibm', 'files': 'vsam', 'numbers': {'sign': 'ebcdic', 'trunc': 'std', 'comp5': 'big', 'binary_size': 'ibm'}, 'locale': 'C', 'arith': 'compat'}


def run(name: str, parm: str = "") -> int:
    """Runs program `name` with the run's parameter text; returns RETURN-CODE."""
    def body() -> None:
        if name == 'CBTRN03C':
            _program.set_return_code(Cbtrn03c().run(parm))
            return
        raise ValueError(f"unknown program {name}; known: {PROGRAMS}")
    with _profiles.use(PROFILE):
        return _program.run(body)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return _program.exit_status(run(args[0] if args else "", args[1] if len(args) > 1 else ""))


if __name__ == "__main__":
    sys.exit(main())
