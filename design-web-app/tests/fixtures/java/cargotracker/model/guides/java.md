# Java (codemap plug-in `java`)

How to read what this plug-in extracted, and how to explain Java code. Served by codemap's `guides` tool.

## Kinds

| kind | id | role | what it is |
|---|---|---|---|
| `class` | `cls:fully.qualified.Name` | unit | a class, interface, enum, record or nested type (`outline` gives its category) |
| `table` | `table:NAME` | store | a database table (last part of the name, upper case; the same id COBOL code uses) |
| `endpoint` | `endpoint:GET /path/{id}` | external | an HTTP endpoint a Spring MVC controller, a JAX-RS resource or a servlet serves (`ANY` when every verb reaches it) |
| `screen` | `screen:/quote.jsp` | external | a `.jsp` / `.jspf` / `.xhtml` page a servlet or dispatcher class hands over to, id = the path as written without `?` / `#` (no web-root prefix) |
| `queue` | `queue:jms/OrderQueue` | store | a message destination a message-driven bean reads (its JNDI name, see below) |
| `library` | `library:com.ibm.websphere.cache.DistributedMap`, `library:jndi:jdbc/BankDS` | external | an IBM WebSphere type or package the code uses, or a JNDI name it looks up |

Library and framework types (java.*, Spring, JPA, Java EE) are not nodes: edges go only to the application's own
types. The exceptions are the server dependencies below (`library:` nodes), which are what a move off WebSphere
must replace.

## Edges

- `extends`, `implements`, `instantiates` (`new`), `calls` (the receiver's declared type: a field, parameter,
  local, `this`, `super`, a type name for a static call, a static import). A call whose receiver type is unknown
  (a chain such as `a.b().c()`) adds no edge: say "probably" when explaining such code from `read`.
- A call through an interface goes to the interface; its implementations are the types with `implements` edges to
  it. Spring injects the implementation at run time: name it as likely when there is one.
- `maps`: a JPA `@Entity` and its table (`how: parsed` with `@Table(name)`, `pattern` when the table is the entity
  name by default).
- `serves`: a controller and the endpoints its request mappings declare (class prefix + method path); a JAX-RS
  resource (`@Path` on the class + `@Path` on the method, verb from `@GET`/`@POST`/…; a method with `@Path` and no
  verb is a sub-resource locator: `ANY`); a `@WebServlet` and each of its url patterns (`ANY`, pattern as written,
  `*.do` included); a `@ServerEndpoint("/path")` class (`endpoint:WS /path`). `@ApplicationPath` is not prefixed: the server adds it at deployment.
- `reads`: a message-driven bean and the destination its `activationConfig` names (`destinationLookup`, else
  `destination`, in either order of `propertyName` / `propertyValue`, else `mappedName`; commented-out properties are
  ignored). A destination given by a constant or an expression is `unresolved` (`reads`). A bean that names none gets it from `ejb-jar.xml` or an IBM binding file (the
  `javaee-xml` plug-in).
- `depends_on` (server dependency): a class and each IBM type it imports (an on-demand import gives the package)
  or writes fully qualified (a type, or a static call such as `com.ibm.websphere.cache.DynamicCacheAccessor.get…()`:
  cut after the type name), under `com.ibm.websphere.`, `com.ibm.ws.`, `com.ibm.wsspi.`, `com.ibm.ejs.`,
  `com.ibm.etools.`, `com.ibm.ejb.`. One edge per class and target, citing the first use. These classes are the
  replatform list: each one must lose the IBM API before the code runs outside WebSphere.
- `looks_up` (server dependency): a class and each JNDI name it looks up: `lookup("…")` on a `Context` /
  `InitialContext`, a `static final String` constant passed to it (`how: resolved-literal`), `@Resource` / `@EJB`
  (`lookup`, else `mappedName`, `name`, `beanName`, written as a string). JNDI names lose a leading
  `java:comp/env/` (the name the descriptor's `resource-ref` uses); `java:global/`, `java:app/`, `java:module/` and
  plain names stay as written. The `javaee-xml` plug-in gives the same `library:jndi:` node its declaration and the
  server name it is bound to.
- `writes` (dispatcher page): `request.getRequestDispatcher("<path>")` and `response.sendRedirect("<path>")` give
  `writes screen:<path>` when the path is a `.jsp`, `.jspf` or `.xhtml` page: a string literal (`how: parsed`) or a
  `static final String` constant (`resolved-literal`). The path is cut at `?` / `#`, a leading `/` added when
  missing; there is no module prefix (the plug-in cannot know the web root). A path with no extension is a servlet:
  `transfers endpoint:ANY <path>` (the endpoint a page link reaches). `unresolved` (`writes`): a path computed at run
  time ("page chosen at run time"); a URL with a scheme or starting with `//` ("redirect outside the application");
  a `.faces` / `.jsf` / `/faces/…` URL ("page reached through the FacesServlet mapping": the mapping is in web.xml,
  not mapped to its `.xhtml` page here); any other extension ("target is not a JSP or Facelets page"). The
  expression is the URL as written.

## Entry points (`declared`, with this reason)

`main method`, `web controller (Spring MVC)` (`@Controller`, `@RestController`), `configuration (Spring)`
(`@Configuration`, `@SpringBootApplication`), `scheduled method (Spring)` (`@Scheduled`), `message listener
(Spring)` (`@EventListener`, `@KafkaListener`, `@JmsListener`, `@RabbitListener`, `@SqsListener`). Services,
repositories and components are reached through the classes that use them.

Java EE: `servlet (Java EE)` (`@WebServlet`, or a supertype chain reaching `HttpServlet` / `GenericServlet`, through
the application's own base classes too; an abstract class never), `servlet filter (Java EE)` (`@WebFilter` or
implements the servlet `Filter`), `servlet listener (Java EE)` (`@WebListener` or a servlet `*Listener` interface),
`REST application (JAX-RS)` (`@ApplicationPath` or extends the JAX-RS `Application`), `REST resource (JAX-RS)`
(`@Path` on the class), `message-driven bean (EJB)` (`@MessageDriven` or implements `MessageDrivenBean`), `EJB
timer` (`@Schedule`, `@Schedules`, `@Timeout`, or implements `TimedObject`), `remote session bean (EJB)` (a
`@Stateless`/`@Stateful`/`@Singleton` bean with `@Remote` on itself or on an interface it implements), `startup
bean (EJB)` (`@Singleton` + `@Startup`), `EJB 2.x bean` (implements `SessionBean` or `EntityBean`; which of its
methods clients reach is in `ejb-jar.xml`). `@Singleton`, `@Startup` and `@Timeout` count only when they are the EJB ones (imported from `javax.ejb` /
`jakarta.ejb`, or written so): `javax.inject.Singleton` and MicroProfile's `@Timeout` are not EJB. `JSF backing bean (JSF)` (`@ManagedBean` from `javax.faces.bean` / `jakarta.faces.bean`, or `@Named` from `javax.inject` / `jakarta.inject` with a CDI or JSF scope: `RequestScoped`, `SessionScoped`, `ApplicationScoped`, `ViewScoped`, `ConversationScoped`, `FlowScoped`; a `@Named` without a scope or another `ManagedBean` is not one) and `WebSocket endpoint (Java EE)` (`@ServerEndpoint`). An interface is
never a servlet, filter or listener entry. Local session beans are reached through the classes that inject them
(`@EJB`, `@Inject` fields give `calls` by declared type). A servlet declared only in `web.xml` is an entry both ways:
by its supertype here, and through the `endpoint` the `javaee-xml` plug-in says `runs` it.

## Test code (`test`, with this reason)

`test sources (src/test)` (any type in a test source folder, helpers included) or `test class (@Test)` (a type
with JUnit/TestNG test methods or a Spring test annotation, wherever it lives). codemap leaves test code out of
`entry_points`, `unreached` and `crud_matrix` unless `tests: true`; a class only tests use is then unreached. Tests
are not converted as application code: they tell what behavior the converted code must keep.

## Data and CRUD letters

- SQL in string literals: `SELECT` → `R`, `INSERT` → `C`, `UPDATE` → `U`, `DELETE` → `D` (`how: pattern`).
- Spring Data repositories (`... extends JpaRepository<Entity, Id>` and the other Spring Data bases): each
  declared method by its name (`findBy…`/`countBy…`/`existsBy…` → `R`, `deleteBy…` → `D`) or by its `@Query`
  (JPQL names entities, mapped to their tables; `nativeQuery = true` is SQL).
- A call on a repository gives the calling class the access: `save` → `C` and `U` (Spring Data inserts or
  updates), `delete…` → `D`, `find…`/`get…`/`count…`/`exists…` → `R`.
- `EntityManager`: `persist` → `C`, `merge` → `U`, `remove` → `D`, `find`/`getReference` → `R`, `createQuery`
  (JPQL) by its verb.
- `unresolved`: `Class.forName` with a name computed at run time; SQL whose table is concatenated at run time; a
  JNDI lookup whose name is computed at run time (`looks_up`); a dispatcher / redirect page computed at run time,
  outside the application, reached through the FacesServlet mapping or not a page (`writes`).

## Coverage (say it under the first CRUD table)

- Extracted: SQL literals, JPA entities and Spring Data repositories, EntityManager calls, Spring MVC endpoints,
  Java EE entry points, JAX-RS and servlet endpoints, message-driven bean destinations, IBM API uses, JNDI lookups,
  EJB container transactions.
- Not extracted yet: writes through JPA cascades (a table saved only through another entity has no row), named
  queries (`@NamedQuery`), which code sends JMS messages, CDI producers, EJB 2.x home lookups resolved to the bean
  they reach (the lookup is a `looks_up` edge; the bean is in `ejb-jar.xml`), Spring XML configuration, build
  files. When a table
  is mapped (`maps`) but has no CRUD row, say it may be written through a cascade.

## The transformation model (plug-in kinds)

The plug-in describes each type in the shared model vocabulary (`model` facts; codemap's `export_model` writes
them as unit documents). Every Java object variable is a reference: `named` types carry `by: "reference"` and
`nullable: true` (primitives are `nullable: false`), so assigning one never copies the object. `String` is `text`
(immutable, UTF-16), `BigDecimal` is `decimal` with `storage: object` (precision and scale only when `@Digits` or
`@Column(precision, scale)` give them), `Optional<T>` is a `ref` to T with `nullable: true`, `List`/`Set`/`Map`
are `collection`s, `Predicate`/`Function`/`Supplier`/... are `function` types. Routine ids are
`cls:<fqn>#<name>(<parameter types without generics or packages>)`. Calls name the routine they reach:
`static` for constructors, `super.`, static, private and final methods; `virtual` for overridable methods of a
class (candidates: the method and every override in the folder); `interface` when the receiver's type is an
interface (candidates: every implementation in the folder; none for a Spring Data repository, whose
implementation Spring generates). Calls to a method a type inherits from a library type name that library type
(`library:...`) with no candidates. Each call's `args` lists the full text of every argument, in order (`[]` for none),
while `expr` is the call text cut at 160 characters.
Each routine also states `locals` (`name`, `type` as for fields and params, `init` the initialiser text on one line or
null, `line`; for-each variables, catch parameters and try-with-resources resources included; a `var` takes the type
of a constructor call or cast, else `{"t": "unknown"}`; `assigned` lists the right-hand sides of later assignments,
the first initialiser staying in `init`) and `writes_fields` (`field`, `line`, `rhs`: each `this.x = ..`, `x = ..`,
`x += ..`, `x++` on a field of the routine's own class that no local or parameter shadows; inherited fields are not
listed). Calls on library objects are not listed; what they mean shows as `behavior`
(BigDecimal rounding, `Math.*Exact`), `raises`, `resources`, `transactions` or `concurrency`.

`behavior.overflow`: `wrap` when the routine does `+`, `-`, `*` (or `+=`, ...) on `int`/`long` values: Java
silently wraps on overflow, and an `int * int` overflows before it is widened to `long`; a converted routine
must give the same results (use the target's 32/64-bit wrapping arithmetic or prove the range). `exception` for
`Math.addExact` and the other `*Exact` methods (`ArithmeticException`). `behavior.rounding`: the
`RoundingMode` (or legacy `BigDecimal.ROUND_*`) the routine passes to `setScale`, `divide`, `round` or a
`MathContext`; modes with no shared value (`HALF_DOWN`, `UP`, `CEILING`, `FLOOR`) are listed in coverage.

### `java.class`

A class (shared kind `type`, `category: class`). Single inheritance (`extends`, one id), several interfaces
(`implements`). Instances live on the heap and are shared by reference; there is no destructor (garbage
collection), so cleanup a converter must keep is in `resources` (try-with-resources) or explicit `close()` calls.
Every non-static, non-private, non-final method can be overridden (calls are `virtual`). A nested class
(`enclosing` set) that is not `static` holds a hidden reference to its outer instance and can read its fields.
Spring stereotypes (`@Service`, `@Component`, `@Repository`, `@Controller`) mean the framework creates one
shared instance (a singleton) and injects it into the constructors or `@Autowired` fields that ask for its type:
convert them as long-lived services wired at start-up, not objects created per call. A JPA `@Entity` class is a
row of its table (`maps` edge): fields are columns, `@Id` the key, relationships (`@OneToMany`, ...) loaded by
the persistence layer, often lazily.

### `java.interface`

An interface (`category: interface`, `abstract: true`): a contract with no state. Its methods are `public` and
`abstract` unless `default` (a body shared by implementors) or `static`. A call through an interface is
`interface` dispatch; its `candidates` are the folder's implementations. A Spring Data repository interface
(`... extends JpaRepository<Entity, Id>`) has no implementation in the source: Spring derives queries from
method names (`findByLastName` → `SELECT ... WHERE last_name = ?`) or `@Query`; the `stores` on its routines and
callers say which table and CRUD letter. Convert it as a data-access interface plus an implementation.

### `java.enum`

An enum (`category: enum`, `final: true`): a fixed set of instances created once, compared by identity (`==`).
Each constant is a field with `lang_kind` `java.enum-constant`; constructor arguments are in `initial`. Enums
have `name()`, `ordinal()` (the declaration order, 0-based), `values()` and `valueOf(String)` (throws
`IllegalArgumentException` for an unknown name); a `switch` on an enum without a `default` is common. Keep the
declaration order when it can be observed (ordinal, `values()`, `compareTo`, persistence with
`@Enumerated(ORDINAL)`).

### `java.enum-constant`

One constant of an enum (shared kind `field`, `static`, `final`, `nullable: false`). `initial` holds its
constructor arguments. A constant with its own class body overrides methods for that constant only; the model
keeps that body in the enum's source and lists it in coverage.

### `java.record`

A record (`category: record`, `final: true`): an immutable data carrier. Its components are fields
(`java.record-component`); Java generates the canonical constructor, one public accessor per component
(`x()`, not `getX()`), and `equals`/`hashCode`/`toString` over all components (value equality). Those implicit
members are not listed as routines; a compact constructor (`java.constructor` with the components as
parameters) validates or normalises the values before they are assigned.

### `java.record-component`

A component of a record (shared kind `field`, `private`, `final`), with its accessor of the same name.

### `java.annotation`

An annotation type (`@interface`, `category: annotation`): metadata read by the compiler or by frameworks at run
time (reflection). Its elements are listed as abstract routines with no parameters. It has no behavior itself:
find what reads it (Spring, JPA, validation) before converting; often it maps to an attribute, decorator or
configuration in the target.

### `java.method`

A method (shared kind `routine`, `kind: method`). Parameters are passed by value, but an object parameter is a
reference: the routine can change the caller's object (never the caller's variable). `throws` and every
`throw` in the body (including `orElseThrow(() -> new X(...))`) are in `raises`; checked exceptions (not
subclasses of `RuntimeException`) must be declared or caught, unchecked ones propagate silently; `handles` lists
`catch` clauses. `overrides` names the supertype method it replaces (`@Override`, or the same signature in a
supertype of the folder). `synchronized` is in `concurrency` (one thread at a time per instance, or per class for
a static method). `@Transactional` (on the method, or on the class for its public methods) is in
`transactions`: one transaction around the call that commits on return and rolls back on an unchecked exception;
`readOnly`, `propagation`, `rollbackFor` are in `note`. It works through a Spring proxy: a call from another
method of the same object does not start a transaction. EJB business methods (public instance methods of a
`@Stateless`/`@Stateful`/`@Singleton`/`@MessageDriven` bean) have container-managed transactions unless the bean
says `@TransactionManagement(BEAN)`: `@TransactionAttribute(<type>)` on the method, else `(on the class)`, else
`EJB default (container-managed)` = `REQUIRED` (lifecycle and interceptor methods such as `@PostConstruct`,
`@PreDestroy`, `@AroundInvoke` get none); `effect` says what the type does (`REQUIRED`, `REQUIRES_NEW`,
`MANDATORY`, `SUPPORTS`, `NOT_SUPPORTED`, `NEVER`), and `note` says a `container-transaction` in `ejb-jar.xml`
may override it (the `javaee-xml` plug-in's `transaction` definitions). The container applies it only to calls
through the bean's interface, not to a call from another method of the same bean. `@Async` runs the method on another thread. Long
methods carry `split_points`: lines where a top-level statement starts. Returning `Optional<T>` means "maybe a value"
(`ref`, `nullable: true`); `null` returns are possible for any object type.

### `java.constructor`

A constructor (`kind: constructor`, returns `void`): creates and initialises one instance. Its first statement may
call `super(...)` (the superclass constructor, a `static` call, `library:` when the superclass is a library type)
or `this(...)`; without one, the superclass's no-argument constructor runs first. Field initialisers run after
`super(...)` and before the rest of the body. `writes` lists the fields it assigns. An enum's constructor is
always `private`.

### `java.initializer`

A `static { ... }` block (`<clinit>`: runs once when the class is first used, before any static method or field
access) or an instance initializer block (`<init>`: runs before each constructor body), shared kind `routine`
with `kind: block`. Keep its effects in the target's static/module initialisation or constructor.
