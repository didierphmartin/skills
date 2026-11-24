"""gate_app: a small fictional converted project with a sign-on (as convert-to-python lays one out) for the adapter's
tests: GTSIGN signs a user on (its user store keeps the password, a role of two characters) and, when it refuses,
records the attempt in a recoverable log store before showing its message on its own screen; GTUSER shows the
signed-on user's record (its limit, a numeric field; its note, kept as bytes) and saves what is typed, checking it
itself and echoing what it received in its message."""
