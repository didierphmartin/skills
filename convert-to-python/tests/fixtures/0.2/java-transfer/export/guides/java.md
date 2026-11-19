# Java: notes for converters

- `java-class`, `java-interface`: types; every variable of a class or interface type is a reference
  (`by: reference`); assignment shares the object, it does not copy it.
- `java-method`, `java-constructor`: routines. A non-static, non-private, non-final method is overridable; calls to
  it are `virtual`, calls through an interface type are `interface`, with the implementations in `candidates`.
- `synchronized` (in `concurrency`): one thread at a time per object for that method.
- try-with-resources (`resources`, `scope: block`): the resource is closed when the block ends, even on exception.
- Unchecked exceptions (`RuntimeException` subclasses) need not be declared; `raises` lists them anyway.
- `BigDecimal` is `decimal` with `storage: object`: arbitrary precision, scale set by the code (`setScale`).
