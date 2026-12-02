# Web pages (codemap plug-in `webpages`)

How to read what this plug-in extracted from server-side web pages: JSF Facelets (`.xhtml`) and JSP (`.jsp`,
`.jspf`). Served by codemap's `guides` tool. The Java side (the backing beans' fields, methods and Bean Validation
annotations) is the `java` plug-in's: read its guide. `faces-config.xml` navigation rules are `javaee-xml`'s.

## Kinds

| kind | id | what it is |
|---|---|---|
| `screen` | `screen:/register.xhtml` | a web page, `layout: "page"`, `tech: "jsf"` or `"jsp"`; the id is the page's web path (from the folder holding `WEB-INF`; with several web roots the module folder comes first, `screen:/shop-web/index.xhtml`). Every page in the source is a screen, `docs/` included; static `.html` files are not |

## The page document

Read it field by field; every entry has `evidence` (refs to the lines it came from), so quote them rather than
paraphrase.

- `path`, `title` (the literal `<title>`), `tech`, `lang_kind` (`jsf.page` / `jsp.page`).
- `includes`: `{path, evidence}` for a template, `ui:include`, `jsp:include` or `<%@ include %>`; `"static": true`
  when it is a file of the source that is not a page (`/header.html`).
- `beans`: the EL roots the page uses, `{name, class, evidence}`. `class` is `cls:<fqn>` (the id of the Java class)
  when the name resolves, else `null`. A name comes from `@ManagedBean(name=...)`, `@Named(...)` (default: the class
  name with a lower-case first letter), `faces-config.xml` `<managed-bean>`, or a JSP `jsp:useBean` (its class is
  resolved only when the class is in the source).
- `forms`: `{id, fields, commands, evidence}`; a JSP form also has `method`, `to`, `params`. Inputs outside any
  `<form>` are in a form with `id: null`, and so are the page starts: `f:viewParam` (a field with `view_param:
  true`, bound to the bean property the URL parameter sets), `f:viewAction` and an `f:event type="preRenderView"`
  listener (commands with `on_load: true`, run when the page loads).
  - `fields`: `{id, name, component, binding, required, checks, options, label, rendered}`. `component` is the tag's
    local name (`inputText`, `selectOneRadio`, ...; JSP and JSF 2.2 pass-through markup, a plain element with a
    `jsf:` attribute: `input:text`, `select`, `textarea`, `input:hidden`).
    `checks` are `required`, `length`, `longRange`, `doubleRange`, `regex`, `validator`, `maxlength`, `size`.
    A component-library field (PrimeFaces `p:calendar`, RichFaces `rich:calendar`, BootsFaces `b:inputText`, ...)
    also has `library` (`primefaces`, `richfaces`, `icefaces`, `bootsfaces`, `omnifaces`) and `kind` (`text`,
    `textarea`, `number`, `masked`, `password`, `date`, `select-one`, `select-many`, `checkbox`, `autocomplete`,
    `color`, `richtext`, `file`, `hidden`); an autocomplete's `completeMethod` is an option `{binding, complete:
    true}`. A tag of no known library that a form binds to a bean property with `required` or a validator child is a
    field with `library: "unknown"` and no `kind`.
  - `commands`: `{id, component, label, action, outcome, immediate, rendered}`. `action` is `{text, bean, method,
    args}` for a method (`#{tradeapp.register}`), else the literal outcome as `{text}`; `to` is `screen:<path>` when
    that literal names an existing page (`"tradehome"` -> `/tradehome.xhtml`) or a Faces Flow node (then `flow` names
    the flow); `listener` is the `actionListener` method. A library command has `library` and `kind` (`button`,
    `link`, `menuitem`, `remote`); a tag of no known library with an `action` or `actionListener` EL is a command with
    `library: "unknown"`. `dialog: true`: the command opens a dialog from code (a PrimeFaces `dialogReturn` ajax
    event on it); where the dialog goes is `unresolved`.
- `outputs`: values shown outside tables (`h:outputText`, JSTL `c:out`, EL written as text), `{binding | text,
  rendered}`.
- `tables`: `{id, value, var, columns: [{header, value, commands}]}`; `var` is a local name, not a bean. Library
  tables (`p:dataTable`, `rich:dataTable`, `b:dataTable`, ...) are read the same; a column's `header` comes from a
  header facet or its `headerText` / `header` / `label`, its `value` from its first shown value or its own `value`.
- `links`: `{label, to, params}`. `to` is `screen:<path>` for a page (`*.faces`, `*.jsf`, `/faces/*` follow the
  FacesServlet mapping of `web.xml`), `endpoint:ANY <path>` for a servlet (JSP `app?action=home` -> `endpoint:ANY
  /app`, `params {"action": "home"}`), the web path with `"static": true` for a static file of the source, else the
  text as written. `"computed": true` marks a JSP target built with `<%= %>`. A URL starting with
  `#{request.contextPath}` (or `facesContext.externalContext.requestContextPath`, `${pageContext.request.contextPath}`)
  is a web path of the application. Library links (`p:link`, `p:button`, a `p:menuitem` with only an `outcome` or
  `url`) carry `library`.
- `messages`, and `other`: tags the plug-in does not model, so nothing is silent; `coverage` counts them. A library
  layout container (`p:panel`, `p:panelGrid`, `p:tabView`, `p:dialog`, `rich:panel`, ...) is transparent: what is
  inside it is read, and the container is in `other` only when nothing inside it is modelled. Non-visual library
  tags (`p:ajax`, `p:tooltip`, ...) are counted as mapped and not listed. A label tag with no `for`
  (`<p:outputLabel value="#{b.x}"/>`) is a shown value, in `outputs`.

## Component libraries

The table is `libraries.json`: PrimeFaces (`http://primefaces.org/ui`, `primefaces`), RichFaces
(`http://richfaces.org/a4j`, `http://richfaces.org/rich`), ICEfaces (`http://www.icesoft.com/icefaces/component`,
ACE `http://www.icefaces.org/icefaces/components`), BootsFaces (`http://bootsfaces.net/ui`), OmniFaces
(`http://omnifaces.org/ui`, `omnifaces`). Tags are matched by namespace URI and local name, never by prefix.

## Faces Flows

A flow is read from `<id>/<id>-flow.xml` (even empty), a `flow-definition` in `faces-config.xml`, or the literal
arguments of a `FlowBuilder` (`@FlowDefinition`) in a `.java` file. A page belongs to flow `<id>` when it is in the
`/<id>/` folder or is one of its view nodes. A literal outcome of a command or link leads, in this order: inside the
page's flow, to a view node's page, a flow-return's `from-outcome` (an EL one is `unresolved`, "outcome computed at
run time"), a flow-call's flow start, a flow navigation case; anywhere, a flow id enters that flow at its start node
(`start-node`, else `/<id>/<id>.xhtml`); else JSF 2 implicit navigation. Switch and method-call nodes are not read.
- A binding is the EL text as written plus `bean` and `property` (or `method` and `args`) only when it is one plain
  bean path. Anything else (`#{a.b + 1}`, a function) keeps the text, and `paths` lists the plain paths inside it.
- `rendered`: the condition text when the element is conditional.

## Edges

- `cls:<bean class> reads screen:<page>`: an input of the page is bound to the bean (the bean receives the value).
- `cls:<bean class> writes screen:<page>`: a value the page shows comes from the bean (`outputText`, table value,
  column, `selectItems`, JSP `${bean.x}`). Evidence: every element holding a binding of that bean (one edge per
  bean and page). These are the `R` / `W` of the page in a unit; the document's `fields` vs `outputs` tells which
  input or value.
- `screen:<page> transfers screen:<page>` or `endpoint:ANY <path>`: a link, an `h:link` outcome, a literal
  command outcome that names an existing page (JSF 2 implicit navigation), a JSP form target. A link to a static
  file or an absolute URL has no edge.
- A command bound to a method (`#{tradeapp.register}`) has no edge here: its destinations are the `faces-config.xml`
  cases (`javaee-xml`) and the literals the method returns (the `java` plug-in).

## Unresolved

On the page's `screen` id: type `reads`, "EL root names no bean" (the name is neither a bean of the source, a JSP
`useBean`, a loop `var` nor an implicit object such as `request`, `param`, `facesContext`); type `transfers`, "link
to a page not in the source" (a path with an extension or folder that is neither a page nor a static file; an outcome
word such as `success` is not, `faces-config.xml` resolves it); type `transfers`, "outcome computed at run time"
(JSF) or "target computed at run time" (JSP `<%= %>`, or an EL outcome that is not a bean method); type
`transfers`, "dialog opened by code" (a command with `dialog: true`; the dialog's page is named in Java code). A name that no
scan can see (a bean in a jar, an attribute a servlet sets) is reported, not guessed.
