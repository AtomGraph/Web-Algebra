# Web Algebra Formal Semantics

This document is the normative specification of Web Algebra: its type system, its
JSON serialization, its evaluation semantics, and the catalog of core operations.
The Python implementation in this repository and the test suite under `tests/`
conform to it; where the two disagree, this document wins and the code is wrong.

The LinkedDataHub-specific `ldh-*` operations are a product extension and are
described in the informative Appendix A. A sibling implementation (REST-VKG,
Java) serializes the same algebra as XML under the namespace
`https://w3id.org/atomgraph/web-algebra`; this document specifies the abstract
algebra and its JSON serialization.

## 1. Type System

### 1.1 Abstract types

```
URI         = URI reference
Literal     = literal value with optional datatype IRI or language tag
BNode       = blank node
Term        = URI + Literal + BNode
Graph       = RDF graph (set of triples)
Result      = SPARQL SELECT result: a variable list and an ordered sequence
              of Bindings. Result values are materialized — they hold their
              rows and may be iterated any number of times
Binding     = one solution row: a partial mapping from variable names to Terms
Sequence α  = ordered list of values of type α; flat, as in XDM — a sequence
              is never an item of a sequence
Position    = Literal with datatype xsd:integer and value ≥ 1 (XSLT-style
              1-based index; also the name of the focus-accessor operation,
              §4.1 — context disambiguates)
Unit        = the empty sequence, written (): the value of an operation
              executed for its effect
Context     = the current iteration item (see §3.5); one of
              Binding + Term + Graph + JSON value
Focus       = Context × Position × Position — the dynamic context of an
              iteration: (item, position, size), exactly XSLT's focus (§3.5)
Environment = stack of variable scopes; each scope maps names to values
Operation   = an unevaluated operation form (see quoting, §3.3)
```

### 1.2 Concrete Python types

```python
URI         = rdflib.URIRef
Literal     = rdflib.Literal
BNode       = rdflib.BNode
Term        = Union[rdflib.URIRef, rdflib.Literal, rdflib.BNode]
Graph       = rdflib.Graph
Result      = rdflib.query.Result          # typically web_algebra.json_result.JSONResult
Binding     = rdflib.query.ResultRow       # or Dict[str, Term] via Bindings
Sequence    = list
Unit        = None                            # concatenates as the empty sequence
Environment = list[dict[str, Any]]         # the "variable stack"
```

## 2. Document Model (JSON serialization)

### 2.1 Documents

A Web Algebra document is a JSON document in one of two shapes:

1. **A single form** — most commonly an operation call object.
2. **A program** — a JSON array of forms, evaluated in order (§3.2, *sequence
   form*).

### 2.2 Forms

Every JSON value in (the program of) a document is a **form**. The kind of a
form is decided *syntactically*, by the first matching rule:

| # | Syntax | Form kind |
|---|--------|-----------|
| 1 | object with an `@op` member | **operation call** |
| 2 | object whose only member is `@id` | **URI reference** |
| 3 | object with any of `@context`, `@graph`, `@id`, `@type` | **RDF data** (JSON-LD) |
| 4 | any other object | **generic object** |
| 5 | array | **sequence** |
| 6 | string, number, boolean | **scalar** |
| 7 | null | invalid (`TypeError`) |

**Operation call.** `{"@op": Name, "args": {key: form, ...}}`. `Name` must be a
registered operation name (§4, Appendix A); otherwise the document is invalid
(`ValueError`). `args` may be omitted when the operation takes no arguments.
Argument keys are operation-specific and normative (§4); a missing required
argument raises `KeyError`.

**URI reference.** `{"@id": form}` — an object with *exactly one* member named
`@id` — evaluates to a `URI`. The inner form may be a string or any form that
evaluates to a Term; the URI is its lexical form. This is deliberately the
JSON-LD node-reference syntax: a bare node reference carries no triples, so
reusing it as the URI form is unambiguous. It replaces the verbose
`{"@op": "URI", "args": {"input": ...}}` cast in the common case:

```json
{"@op": "GET", "args": {"url": {"@id": "https://dbpedia.org/resource/London"}}}
```

Inside an *RDF data* form, `@id` keeps its JSON-LD meaning and is **not**
subject to this rule (rule 3 wins because the discrimination happens on the
enclosing document, whose other members mark it as data).

**RDF data.** An object carrying any of the four reserved JSON-LD keys
`@context`, `@graph`, `@id`, `@type` is RDF data (a JSON-LD document or
fragment), not a structure to evaluate. These are JSON-LD reserved terms with
no meaning in non-RDF JSON; this list is normative and closed. Within an RDF
data form, embedded operation-call objects ("holes", e.g. an `@id` computed at
runtime) are evaluated in place and replaced by their results; every other
value is left untouched, and the form as a whole remains a JSON structure. It
is parsed into a `Graph` only by the consuming operation, which supplies the
correct base IRI (§2.3).

**Generic object.** Evaluated member-wise: each value is evaluated as a form,
keys are preserved. This is how, e.g., SPARQL JSON term objects (§2.4) with
computed values are written.

**Sequence.** Evaluated element-wise, in order, in a fresh variable scope
(§3.4). The value is the concatenation of the element values (§3.2). At
document top level this is the *program* shape.

**Scalar.** Coerced to a Term:

| JSON | Term |
|------|------|
| string | `Literal` with datatype `xsd:string` |
| integer | `Literal` with datatype `xsd:integer` |
| number parsed as floating-point (e.g. `1.5`, `1.0`, `1e3`) | `Literal` with datatype `xsd:double` |
| boolean | `Literal` with datatype `xsd:boolean` |

A plain string is *always* a string literal, never a URI; URIs are written
with the URI reference form or produced by `URI`/`ResolveURI`. `null` is not a
valid form.

### 2.3 Base IRI

RDF data forms may contain relative IRIs. The consuming operation — the one
that turns the JSON-LD into a `Graph` — resolves them against its *target*
URI (e.g. `PUT`'s `url`), by parsing with that URI as base. There is no
document-global base IRI. Fragment references like `#service` therefore
resolve against the document being written, which is the intended semantics.
A data argument that has no target — the `graph` of `SELECT`, `CONSTRUCT` and
`DESCRIBE` (§4.3) — is parsed with no base, so its IRIs must be absolute. The
XML serialization's inline RDF/XML follows the same rule.

### 2.4 SPARQL JSON term form

Where an operation expects a Term argument (noted in its catalog entry), the
SPARQL 1.1 Query Results JSON term object is accepted:

```json
{"type": "uri" | "literal" | "bnode", "value": "...",
 "datatype": "...IRI...", "xml:lang": "..."}
```

`datatype` and `xml:lang` are optional and only meaningful for `literal`. An
unknown `type` raises `ValueError`. This is a generic-object form whose
member values may themselves be computed by nested operation calls.

## 3. Evaluation Semantics

Evaluation follows XSLT/XPath, applied to RDF. Values form flat, XDM-style
sequences; iteration establishes XSLT's focus; variables live in XSLT's
scopes; `ForEach` is `xsl:for-each` — unordered, with the `xsl:result-document`
rule for the updates it contains — and `Iterate` is `xsl:iterate`. SPARQL
contributes the data model the sequences hold — terms, graphs, result rows —
and the term-level function library (§4.2), which is itself XPath's. SPARQL's
own algebra (join, union, filter over solution mappings) is not re-created as
operations; it stays inside query strings.

### 3.1 Values

Evaluation maps forms to values in the domain

```
Value  = Term + Graph + Result + Binding + Unit + Sequence Value
       + Object + Data

Object = JSON object whose member values are Values — the result of a
         generic-object form (members are evaluated, so its scalars have
         been coerced to Terms)
Data   = JSON-LD structure whose evaluated hole positions hold Terms and
         whose remaining content is raw, uncoerced JSON — the result of an
         RDF data form
```

Sequences are flat (§1.1): constructing one concatenates, so a sequence-valued
element contributes its items and `Unit` — the empty sequence — contributes
none, exactly as `()` vanishes in an XPath sequence. A `Result` is a value in
its own right, not a sequence; concatenation never dissolves it into its rows
(`Bindings` does that, explicitly).

Note the two closures differ deliberately: a generic object's members are
forms and evaluate (§3.2), while an RDF data form's non-hole content is data
for a JSON-LD parser and must stay untouched. A `Data` value becomes a
`Graph` only at an operation boundary, parsed with that operation's base IRI
(§2.3); an `Object` value becomes a Term only where an operation's catalog
entry accepts the SPARQL JSON term form (§2.4).

### 3.2 Evaluation rules

Evaluation is **eager and depth-first**: when an operation call is evaluated,
its argument forms are evaluated first, in document order, and the operation
is then applied to the resulting values. The exceptions are **quoted
operands** (§3.3).

- *Operation call*: evaluate non-quoted arguments (document order), apply the
  operation, yield its result.
- *URI reference*: evaluate the inner form; yield `URIRef` of its lexical
  form.
- *RDF data*: walk the structure; evaluate embedded operation calls in place;
  yield the resulting JSON structure.
- *Generic object*: evaluate each member value; yield the object.
- *Sequence*: push a fresh variable scope; evaluate elements in order; pop the
  scope; yield the concatenation of the element values (§3.1). Elements are
  evaluated for both value and effect — an element that is an effectful
  operation call (§3.6) executes even if its value is never consumed, and a
  `Variable` leaves no item, as `xsl:variable` leaves none in a sequence
  constructor.
- *Scalar*: yield the coerced Term (§2.2).

### 3.3 Quoted operands

Some operations receive an *unevaluated* form — they are special forms in the
Lisp sense, and their quoted operands are evaluated under a different regime
(later, repeatedly, or in a different context). Quoted operands are marked
**quoted** in the catalog. They are exactly:

| Operation | Operand | Evaluation regime |
|-----------|---------|-------------------|
| `ForEach` | `operation` | once per iteration item, under the focus *(item, position, size)* |
| `Iterate` | `operation` | once per loop iteration, in the loop's environment |
| `Iterate` | `next-iteration` member values | after each iteration's body, in the iteration's environment |

All other arguments of all operations are eagerly evaluated. An operation not
in this table never sees an unevaluated form.

### 3.4 Variable environment

The environment is a stack of scopes.

- **Binding**: `Variable` binds a name to a value in the *current* (innermost)
  scope, creating one if the stack is empty. Rebinding a name in the same
  scope overwrites it.
- **Lookup**: `Value` with a `$`-prefixed name searches scopes innermost to
  outermost; a miss raises `ValueError`.
- **Scope creation**: a fresh scope is pushed for the duration of
  (a) every sequence form, and (b) every `ForEach` iteration. Consequently a
  variable bound in a program step is visible to *subsequent* steps of the
  same program and to forms nested within them, and ceases to exist after the
  sequence ends; a variable bound inside a `ForEach` iteration does not leak
  into the next iteration.

The `$` sigil belongs to the reference syntax of `Value`, not to the variable
name: `Variable` binds `name`, `Value` reads `$name`. Because the sigil
decides the lookup domain, variable and context lookups never shadow each
other.

### 3.5 Focus

The **focus** is the dynamic context of an iteration — the triple
*(item, position, size)*, exactly XSLT's dynamic-context triple. It is
established *only* by `ForEach`, which evaluates its quoted `operation` once
per item with the focus *(item i, i, n)* where *n* is the number of items;
within any evaluation of the operand, 1 ≤ position ≤ size. A nested `ForEach`
shadows the outer focus for the extent of its own operand. Outside any
iteration there is no focus, and operations that require one raise
`ValueError`.

The focus accessors, named after their XSLT/XPath counterparts:

- `Current` yields the focus item itself (XSLT `current()`).
- `Position` yields the item's 1-based position as an `xsd:integer` Literal
  (XPath `fn:position()`).
- `Last` yields the iteration size as an `xsd:integer` Literal (XPath
  `fn:last()`).
- `Value` with an unprefixed name looks the name up *in* the focus item.
  The item shapes are **closed**: a `Binding` (SPARQL row) yields the term
  bound to that variable name; a mapping (e.g. a JSON object item) yields
  the member value. A miss — a name the item does not have, including a
  variable that a `Binding` leaves unbound (an `OPTIONAL` that did not
  match) — or any other item shape, raises `ValueError`.

### 3.6 Effects and ordering

Operations are marked in the catalog as **pure** (no observable effect),
**query** (reads external state: HTTP GET, SPARQL query), or **update**
(writes external state: HTTP POST/PUT/PATCH). `SPARQLString` calls an external
LLM service and is additionally **non-deterministic**, as is `StrUUID`.
`Now` is fixed within one evaluation of a document and differs between
evaluations (§4.2).

Ordering guarantees:

- Argument evaluation is depth-first in document order (§3.2); an operation's
  effects happen after all its arguments' effects.
- Sequence elements evaluate in order: all effects of element *n* happen
  before any effect of element *n+1*.
- `ForEach` yields its result sequence in item order. Whether iterations
  execute sequentially or concurrently is implementation-defined, so effects
  *across* iterations are **unordered** (within one iteration, sequence
  ordering applies). The ordered constructs are the sequence form and
  `Iterate`, as the operations of one SPARQL Update request are.
- Updates inside a `ForEach` are allowed under the rule of XSLT's
  `xsl:result-document`: two iterations updating the same URI are an error
  (`ValueError`, §3.7), as two result documents with one `href` are
  (XTDE1490). The URI compared is the one the write reports (§4.4). Within one
  iteration the sequence form orders the writes, so a document may be created
  and then added to. The error is raised when the second write is reported,
  so that write has been performed, as the second result document has been
  when XTDE1490 is raised. An update made inside a nested `ForEach` counts
  for every enclosing iteration it runs in. The rule is stated on targets, not
  methods: two appends to one graph would commute as set unions, but the
  algebra cannot see how a server applies a write (an LDH container answers a
  `POST` by creating a child; a block append reads a position before it
  writes), so it does not assume that any two writes commute.
- A query effect inside a `ForEach` that reads a URI another iteration of the
  same `ForEach` updates has an implementation-dependent outcome: it may see
  the resource before or after that update. This is XSLT's XTRE1500 (reading
  a resource that the same transformation writes), and like it the case is
  not detected. A program whose result depends on it is not portable; to
  read what a write produced, order the read after the write in one
  iteration, or after the `ForEach` in the enclosing sequence.
- `Iterate` is strictly sequential by definition: iteration *k+1*'s
  parameters are computed from iteration *k*'s environment.

There are no transactions: if evaluation fails midway, effects already
performed are not rolled back.

### 3.7 Errors

Failures raise Python exceptions per this table (normative):

| Condition | Exception |
|-----------|-----------|
| unknown operation name in `@op` | `ValueError` |
| `null` form | `TypeError` |
| missing required argument key | `KeyError` |
| argument or operand of the wrong type (any layer) | `TypeError` |
| unknown variable in `$name` lookup | `ValueError` |
| focus-item lookup miss, or no focus established | `ValueError` |
| two iterations of one `ForEach` updating the same URI (§3.6) | `ValueError` |
| a write (`POST`, `PUT`, `PATCH`, and the `ldh-*` updates) answered outside 2xx (§4.4) | `ValueError` |
| `SPARQLString` produced no query of the declared shape, or one of its `context` values is empty (§4.3) | `ValueError` |
| `bindings` of a schema operation without a `subject` variable, or with no rows (§4.6) | `ValueError` |
| `Filter` position < 1 or > length | `ValueError` |
| regular-expression errors in `Replace` — invalid pattern or flags, zero-length-matching pattern, invalid replacement (XPath `err:FORX000*`) | `ValueError` |
| unknown `type` in SPARQL JSON term form | `ValueError` |
| blank node where SPARQL syntax forbids it (`Values` data) | `ValueError` |
| non-RDF response to a Linked Data or SPARQL operation — unsupported media type, missing `Content-Type`, or a body that does not parse as the negotiated format (§4.3–4.4) | `ValueError` |
| HTTP/SPARQL transport failure: no response, or a read (`GET`, a SPARQL query) answered outside 2xx | `urllib.error.HTTPError` / `URLError`, unwrapped |

Type checking is strict: operations validate their inputs and raise `TypeError`
*before* performing any effect. No implicit casting is performed between Term
kinds; the only implicit conversion anywhere is scalar coercion (§2.2) and
string-compatibility (§4.2).

Interpreter-level failures (unknown operation, invalid form, unresolved
variable, missing focus) are raised as `WebAlgebraError` subclasses that
*also* inherit the built-in class tabulated above, so the contract here holds
while a caller may `except WebAlgebraError` to distinguish an ill-formed
document from an unrelated bug. Per-operation argument-type validation stays
plain `TypeError`. Transport failures are the deliberate exception: they
propagate unwrapped as noted, never wrapped.

### 3.8 Formal definition

This section is the definition; §§3.2–3.7 restate it in prose, and on any
disagreement this section wins.

**Abstract syntax.** Forms `e` (concrete syntax per §2.2):

```
e ::= s                          scalar: string | integer | double | boolean
    | {"@id": e}                 URI reference
    | {k₁: e₁, …, kₙ: eₙ}        generic object (no reserved keys)
    | data                       RDF data form (JSON-LD object; may contain
                                 operation-call holes)
    | [e₁, …, eₙ]                sequence
    | op(k₁: e₁, …, kₙ: eₙ)      operation call, op a catalog name; operands
                                 marked ⟨quoted⟩ in the catalog are taken as
                                 unevaluated forms
```

**Semantic domains.**

```
v ∈ Value                        §3.1
v ⧺ w                            sequence concatenation, XDM-style: a sequence
                                 operand contributes its items, () none; the
                                 result is flat (§3.1)
ρ ∈ Env    = Scope*              stack of scopes; Scope = Name ⇀ Value
φ ∈ Focus⊥ = (Value × ℕ⁺ × ℕ⁺) + ⊥    (item, position, size), or absent
σ ∈ World                        external web state (graphs behind URIs,
                                 endpoint contents); opaque
τ ∈ DateTime                     the evaluation's current dateTime: taken
                                 when evaluation of a document begins and
                                 constant throughout it (XPath's dynamic
                                 context component *current dateTime*)
```

Each catalog operation `op` that is not treated by a rule below is a plain
operator with an interpretation

```
δ_op : Value* × World → (Value × World) + Err
```

*Pure* operations neither read nor write the World; *query* operations read
it; *update* operations read and write it; `StrUUID` and `SPARQLString` are
relations rather than functions (non-determinism, §3.6). `Now` is the one
operation that reads τ; since τ is constant for an evaluation, it is left out
of the judgments below.

**Judgments.**

```
ρ, φ ⊢ ⟨e, σ⟩ ⇓ ⟨v, ρ′, σ′⟩      e evaluates to v
ρ, φ ⊢ ⟨e, σ⟩ ⇓ err E            e fails with E (per the §3.7 table)
```

The environment is threaded in *and out* because `Variable` writes into the
innermost scope; since binding only ever targets the innermost scope, popping
a scope restores the environment that surrounded it. Error propagation is
left-to-right: the first failing premise's error is the conclusion of the
rule (propagation rules are omitted below).

**Rules.**

```
(SCALAR)     ─────────────────────────────────────
             ρ, φ ⊢ ⟨s, σ⟩ ⇓ ⟨coerce(s), ρ, σ⟩          coerce per §2.2
                                                        (null: err TypeError)

             ρ, φ ⊢ ⟨e, σ⟩ ⇓ ⟨t, ρ′, σ′⟩      t ∈ Term
(URI-REF)    ─────────────────────────────────────
             ρ, φ ⊢ ⟨{"@id": e}, σ⟩ ⇓ ⟨uri(lex(t)), ρ′, σ′⟩

             ρᵢ₋₁, φ ⊢ ⟨eᵢ, σᵢ₋₁⟩ ⇓ ⟨vᵢ, ρᵢ, σᵢ⟩      (i = 1…n, document order)
(OBJ)        ─────────────────────────────────────
             ρ₀, φ ⊢ ⟨{k₁:e₁,…,kₙ:eₙ}, σ₀⟩ ⇓ ⟨{k₁:v₁,…,kₙ:vₙ}, ρₙ, σₙ⟩

(DATA)       as (OBJ), but only operation-call holes are evaluated (threaded
             in document order); all other members are left untouched and the
             value is the resulting JSON structure

             ρ₀ = ρ·∅      ρᵢ₋₁, φ ⊢ ⟨eᵢ, σᵢ₋₁⟩ ⇓ ⟨vᵢ, ρᵢ, σᵢ⟩      (i = 1…n)
(SEQ)        ─────────────────────────────────────
             ρ, φ ⊢ ⟨[e₁,…,eₙ], σ₀⟩ ⇓ ⟨v₁ ⧺ … ⧺ vₙ, pop(ρₙ), σₙ⟩

             op has no quoted operands
             ρᵢ₋₁, φ ⊢ ⟨eᵢ, σᵢ₋₁⟩ ⇓ ⟨vᵢ, ρᵢ, σᵢ⟩      (i = 1…n, document order)
             δ_op(v₁,…,vₙ, σₙ) = (v, σ′)
(CALL)       ─────────────────────────────────────
             ρ₀, φ ⊢ ⟨op(k₁:e₁,…,kₙ:eₙ), σ₀⟩ ⇓ ⟨v, ρₙ, σ′⟩

             ρ, φ ⊢ ⟨e, σ⟩ ⇓ ⟨v, ρ′, σ′⟩
(VARIABLE)   ─────────────────────────────────────
             ρ, φ ⊢ ⟨Variable(name: x, value: e), σ⟩
                 ⇓ ⟨unit, bind(ρ′, x, v), σ′⟩
             bind writes x ↦ v into the innermost scope (pushing one onto an
             empty stack); rebinding overwrites

(VALUE-VAR)  ρ, φ ⊢ ⟨Value(name: $x), σ⟩ ⇓ ⟨lookup(ρ, x), ρ, σ⟩
             lookup searches scopes innermost→outermost; miss: err ValueError

(VALUE-CTX)  φ = (c, i, n)
             ρ, φ ⊢ ⟨Value(name: x), σ⟩ ⇓ ⟨member(c, x), ρ, σ⟩
             member per §3.5, defined only for c ∈ Binding + mapping;
             φ = ⊥, other item shapes, or miss: err ValueError

(CURRENT)    φ = (c, i, n)   ⇒   ρ, φ ⊢ ⟨Current(), σ⟩ ⇓ ⟨c, ρ, σ⟩
(POSITION)   φ = (c, i, n)   ⇒   ρ, φ ⊢ ⟨Position(), σ⟩ ⇓ ⟨int(i), ρ, σ⟩
(LAST)       φ = (c, i, n)   ⇒   ρ, φ ⊢ ⟨Last(), σ⟩ ⇓ ⟨int(n), ρ, σ⟩
             each: φ = ⊥ ⇒ err ValueError; int(·) is an xsd:integer Literal

             ρ, φ ⊢ ⟨e_sel, σ⟩ ⇓ ⟨C, ρ′, σ₀⟩      items(C) = c₁ … cₙ
             ρ′·∅, (cᵢ, i, n) ⊢ ⟨q, σᵢ₋₁⟩ ⇓ ⟨wᵢ, _, σᵢ⟩      (i = 1…n)
(FOREACH)    ─────────────────────────────────────
             ρ, φ ⊢ ⟨ForEach(select: e_sel, operation: q⟨quoted⟩), σ⟩
                 ⇓ ⟨w₁ ⧺ … ⧺ wₙ, ρ′, σₙ⟩
             items(Sequence) = its elements; items(Result) = its rows in
             result order; other C: err TypeError. If q is an array
             [q₁,…,q_m], the premise evaluates it as a sequence within the
             iteration's scope and wᵢ is its value (SEQ).

             ρ, φ ⊢ params member forms (document order) ⇓ P, ρ′, σ₀   (eager)
             loop(ρ′·{P}, σ₀, 1) = ⟨w₁ ⧺ … ⧺ w_m, σ′⟩
(ITERATE)    ─────────────────────────────────────
             ρ, φ ⊢ ⟨Iterate(params, operation: q⟨quoted⟩,
                            next-iteration: N⟨quoted⟩, break: b), σ⟩
                 ⇓ ⟨w₁ ⧺ … ⧺ w_m, ρ′, σ′⟩

             where loop(ρ_it, σ, k) is defined by:
               1. ρ_it·∅, φ ⊢ ⟨q, σ⟩ ⇓ ⟨w, ρ_b, σ₁⟩   (array operand as in FOREACH)
               2. if N is absent or k = CAP: ⟨w, σ₁⟩
               3. ρ_b, φ ⊢ N's member forms in document order ⇓ v₁ … vⱼ, σ₂
                  (each binding nᵢ ↦ vᵢ before the next evaluates)
               4. ρ_it ← ρ_it with each nᵢ ↦ vᵢ rebound in the loop scope;
                  the body scope is dropped
               5. if b holds of ρ_it: ⟨w, σ₂⟩
               6. else ⟨W, σ″⟩ = loop(ρ_it, σ₂, k+1); ⟨w ⧺ W, σ″⟩
             CAP = 1000 (normative). b holds iff the lexical form of the
             named loop variable equals (resp. differs from) the eagerly
             evaluated comparison value; a missing variable compares as "".
```

**Metatheory.** Because forms are finite terms, there is no recursion,
`ForEach` iterates a *computed, finite* sequence, and `Iterate` is bounded
by its normative iteration cap, every evaluation terminates provided every
δ_op does (structural induction on forms, with (FOREACH) measured by the
size of `items(C)` and (ITERATE) by `CAP − k`). Evaluation is deterministic
up to the declared non-deterministic operators, τ, and the World's own behavior. In
(FOREACH), each iteration's environment writes are confined to its fresh
scope and results are concatenated in item order, so evaluating iterations
concurrently is observationally equivalent to evaluating them in sequence
for programs in which no iteration updates a resource that another iteration
updates or reads. §3.6 makes the first condition a rule, by making the same
target updated twice an error. The second is left to the program, as XSLT
leaves XTRE1500: a read of a resource that another iteration updates is
implementation-dependent, and the equivalence holds only for programs whose
result does not depend on it.

## 4. Operation Catalog (normative)

Catalog entry conventions: the *Abstract* signature is in the type language of
§1.1; *JSON args* lists the argument keys of the JSON serialization with their
expected value types after evaluation; ⟨quoted⟩ marks quoted operands (§3.3).
`Maybe τ` marks optional arguments. Effects per §3.6 are noted when not pure.

**Names.** An operation's name is in PascalCase: each word capitalized, an
acronym (URI, UUID, SPARQL, XHTML) kept whole — `ForEach`, `ResolveURI`,
`SPARQLString`. An operation named after a SPARQL or XPath function takes that
function's name in PascalCase: `STR` → `Str`, `ENCODE_FOR_URI` →
`EncodeForURI`, `STRUUID` → `StrUUID`, `NOW` → `Now`. Upper case is kept only
for the names of protocol operations, as the protocols spell them: the HTTP
methods (`GET`, `POST`, `PUT`, `PATCH`) and the SPARQL query forms (`SELECT`,
`CONSTRUCT`, `DESCRIBE`). An extension family's operations carry the family's
prefix (Appendix A) before a PascalCase name. A deprecated alias, where the
catalog lists one, names the same operation and is accepted wherever the name
is.

### 4.1 Control flow, variables, context

**ForEach** — evaluate an operation once per item of a sequence or per row of
a SPARQL result; establishes the focus *(item, position, size)* (§3.5).
```
Abstract: (Sequence α + Result) × Operation⟨quoted⟩ → Sequence β
Python:   execute_json only (interpreter-level special form)
JSON:     select: Sequence α + Result · operation⟨quoted⟩: form or array of forms
```
- Iterates a `Sequence` item-by-item, a `Result` row-by-row in result order.
  Any other `select` value raises `TypeError`.
- Each iteration runs in a fresh variable scope under the focus
  *(item i, i, n)*.
- If `operation` is an array, its forms evaluate in order within the
  iteration's scope and the iteration's value is the array's value as a
  sequence form: the concatenation of its element values (§3.2).
- The result is the concatenation of the iteration values in item order
  (§3.1): a sequence-valued iteration contributes its items and a Unit-valued
  one (`None`) contributes nothing, exactly as `xsl:for-each` builds its
  result sequence.

**Iterate** — stateful iteration with parameter passing between iterations,
inspired by XSLT 3.0's `xsl:iterate`; shared with the REST-VKG (XML)
serialization.
```
Abstract: (Name ⇀ Value) × Operation⟨quoted⟩
          × Maybe (Name ⇀ Operation⟨quoted⟩) × Maybe Break → Sequence β
Python:   execute_json only (interpreter-level special form)
JSON:     params: Maybe object of name → form (eager)
          · operation⟨quoted⟩: form or array of forms
          · next-iteration⟨quoted⟩: Maybe object of name → form
          · break: Maybe {name: String, equals: form}
                   or {name: String, not-equals: form}
```
- `params` members are evaluated once, eagerly, in the enclosing environment
  and bound as variables in a fresh loop scope (read via `$name`).
- Each iteration evaluates `operation` in a fresh scope inside the loop scope
  (array operands as in `ForEach`: the concatenation of the element values).
  The result is the concatenation of the iteration values, in order (§3.1).
- After the body, each `next-iteration` member is evaluated *in the
  iteration's environment* — the loop parameters plus any bindings the body
  made — in document order, each visible to the ones after it; the results
  rebind the loop parameters for the next iteration. Without
  `next-iteration`, exactly one iteration runs.
- `break` is tested after the parameters are rebound: the lexical form of
  the named loop variable is compared with the eagerly evaluated `equals`
  (or `not-equals`) value; a missing variable compares as the empty string.
  Exactly one of `equals`/`not-equals` is required (`ValueError` otherwise).
  This is the structured form of the XML serialization's
  `test="$name = 'literal'"` / `!=` condition.
- The iteration count is bounded by a **normative cap of 1000**; reaching it
  stops the loop (it is not an error), which keeps `Iterate` — and the
  algebra — terminating.
- `Iterate` does not establish a focus; the enclosing focus, if any, remains
  visible to the body.

**Filter** — selection by position from a sequence, or by name from a row,
XPath-style.
```
Abstract: (Sequence α + Result + Binding) × (Position + Literal) → α
Python:   def execute(self, input_data: Any, expression: Any) -> Any
JSON:     input: Sequence α + Result + Binding · expression: Position or Literal
```
- With a `Position`, like a positional predicate (`$seq[2]`): 1-based; a
  `Result` input is treated as its row sequence (yields a `Binding`).
  Position < 1 or > length raises `ValueError`.
- With a string Literal on a `Binding`, like the lookup operator (`$row?url`):
  yields the term bound to that variable name, given bare or with either of
  SPARQL's variable sigils (`?url`, `$url`); a miss raises `ValueError`, as
  the focus lookup of §3.5 does.
- Any other pairing — a Literal on a sequence or result, a Position on a
  Binding, an expression that is neither integer nor string — raises
  `TypeError`. `Filter(Filter(PUT(…), 1), "url")` is the URI a write reports
  (§4.4).

**Bindings** — project a SPARQL result to its row sequence.
```
Abstract: Result → Sequence Binding
Python:   def execute(self, table: Result) -> List[Dict[str, Node]]
JSON:     table: Result
```
- Order-preserving; an empty result yields the empty sequence.

**Variable** — bind a name in the current scope (like `xsl:variable`).
```
Abstract: String × Any → Unit
Python:   def execute(self, name: str, value: Any, variable_stack: list) -> None
JSON:     name: String (plain JSON string, not a form) · value: any form
```
- Binds in the innermost scope (§3.4). Returns Unit — the empty sequence — and
  so contributes no item wherever it stands (§3.1), as `xsl:variable` does;
  the Python layer's `None` is that value.

**Value** — read a variable (`$name`) or a focus-item member (`name`). §3.4–3.5.
```
Abstract: String → Any
Python:   def execute(self, name: str, context: Any, variable_stack: list) -> Any
JSON:     name: String (plain JSON string; `$` prefix selects variable lookup)
```
- Returns the value as-is, with no atomization or string conversion — the
  semantics of `xsl:sequence`, not `xsl:value-of` (which is expressible as
  `Str(Value(...))`).
- Focus-item lookup is defined for `Binding` and mapping items only (§3.5).

**Current** — the focus item itself, per XSLT `current()`.
```
Abstract: () → Context
Python:   def execute(self, current_item: Any) -> Any
JSON:     (no arguments)
```
- Raises `ValueError` when no focus is established (§3.5).

**Position** — the 1-based position of the focus item, per XPath
`fn:position()`.
```
Abstract: () → Literal
Python:   def execute(self, focus: Focus) -> Literal
JSON:     (no arguments)
```
- An `xsd:integer` Literal; within a focus, 1 ≤ position ≤ size. Raises
  `ValueError` when no focus is established (§3.5).

**Last** — the size of the iterated sequence, per XPath `fn:last()`.
```
Abstract: () → Literal
Python:   def execute(self, focus: Focus) -> Literal
JSON:     (no arguments)
```
- An `xsd:integer` Literal. Raises `ValueError` when no focus is established
  (§3.5).

### 4.2 String and term operations

Operations in this section are named after SPARQL 1.1 / XPath F&O functions
and follow those definitions exactly — including their signatures (e.g.
`simple literal STR(literal ltrl)` / `simple literal STR(IRI rsrc)`); the
summaries below are paraphrases, and where they fall short the W3C text is
normative. A SPARQL *simple literal* is materialized as an rdflib `Literal`
with no datatype and no language tag — exactly as rdflib's own SPARQL engine
does — and under RDF 1.1 denotes the same value as the corresponding
`xsd:string` literal.

String-compatibility rule: where an operation is documented as accepting a
*string-compatible* Literal it accepts `xsd:string` literals, language-tagged
literals, and plain literals; any other Term raises `TypeError` (use `Str` to
cast explicitly).

**Str** — the lexical form of a Term, per SPARQL 1.1 `STR()`:
`simple literal STR(literal ltrl)` / `simple literal STR(IRI rsrc)`.
```
Abstract: (URI + Literal) → Literal
Python:   def execute(self, term: Node) -> Literal
JSON:     input: URI + Literal
```
- Returns the lexical form of a Literal, or the codepoint representation of a
  URI, as a **simple literal**. As in SPARQL, the language tag is **not**
  carried over. A `BNode` raises `TypeError` (a SPARQL type error), as does
  any non-Term.

**Concat** — per SPARQL 1.1 `CONCAT()`:
`string literal CONCAT(string literal ltrl1 ... string literal ltrln)`.
```
Abstract: Sequence Literal → Literal
Python:   def execute(self, inputs: List[Literal]) -> Literal
JSON:     inputs: array of string-compatible Literal forms
```
- `inputs` is a sequence form (§2.2): an element whose value is a sequence
  contributes its items, as in XPath, where sequences do not nest —
  `inputs: [ForEach(…), ", "]` concatenates every value of the `ForEach` and
  the separator, like `fn:string-join(($values, ", "))`.
- Result kind per SPARQL: if all inputs are typed `xsd:string`, so is the
  result; if all inputs carry the *same* language tag, the result carries it
  too; in all other cases (including the empty input sequence) the result is
  a simple literal.

**Replace** — per SPARQL 1.1 `REPLACE()` / XPath `fn:replace`:
`string literal REPLACE(string literal arg, simple literal pattern,
simple literal replacement [, simple literal flags])`.
```
Abstract: Literal × Literal × Literal × Maybe Literal → Literal
Python:   def execute(self, input_str, pattern, replacement, flags=None) -> Literal
JSON:     input: string-compatible Literal · pattern · replacement · flags:
          language-tag-free string Literals (simple literals)
```
- Per the signature, `pattern`, `replacement` and `flags` are simple
  literals: a language-tagged value there raises `TypeError`. `input` may be
  any string literal.
- Pattern and `flags` (`s`, `m`, `i`, `x`, `q`) per XPath `fn:replace`. In the
  replacement string, `$N` references capture group *N*, `\$` is a literal
  dollar, and `\\` is a literal backslash; any other use of `\` or `$` is an
  error.
- Per the SPARQL string-function convention, the result is a string literal
  of the same kind as `arg` (its datatype and language tag are carried over).
- Errors (`ValueError`, mirroring XPath `err:FORX000*`): invalid flags, an
  invalid pattern, a pattern that matches the zero-length string, or an
  invalid replacement string.

**EncodeForURI** — percent-encode a string for use inside a URI, per SPARQL
`ENCODE_FOR_URI` / XPath `fn:encode-for-uri`.
```
Abstract: Literal → Literal
Python:   def execute(self, input_str: Literal) -> Literal
JSON:     input: string-compatible Literal
```
- Every character except the RFC 3986 unreserved set
  (`A–Z a–z 0–9 - . _ ~`) is percent-encoded (UTF-8). Per the signature
  `simple literal ENCODE_FOR_URI(string literal ltrl)`, the result is a
  simple literal.

**StrUUID** — fresh UUID string, per SPARQL `STRUUID()`. Non-deterministic.
`STRUUID` is a deprecated alias.
```
Abstract: () → Literal
Python:   def execute(self) -> Literal
JSON:     (no arguments)
```
- A simple literal (per the signature `simple literal STRUUID()`) holding an
  RFC 4122 version-4 UUID in lowercase hyphenated form. Successive
  invocations differ.

**Now** — the current date and time, per SPARQL `NOW()` and XPath
`fn:current-dateTime()`.
```
Abstract: () → Literal
Python:   def execute(self) -> Literal
JSON:     (no arguments)
```
- An `xsd:dateTime` literal with a timezone: τ, the time at which evaluation
  of the document began (§3.8).
- Every `Now` in one evaluation returns the same value, wherever it occurs:
  in successive elements of a sequence, in every `ForEach` and `Iterate`
  iteration, before and after any update. SPARQL requires this of one query
  execution, and XPath of one execution scope.
- Separate evaluations, such as two runs of a program or two MCP tool calls,
  each have their own τ. Outside any evaluation (a direct `execute()` call),
  τ is the time of the call.

**URI** — cast a Term to a URI, like SPARQL `URI()`/`IRI()`.
```
Abstract: (URI + Literal) → URI
Python:   def execute(self, term: Node) -> URIRef
JSON:     input: URI + Literal
```
- A URI input is returned as-is; a Literal yields the URI of its lexical
  form. A `BNode` raises `TypeError` (a blank node has no IRI). The lexical
  form is *not* validated against RFC 3986; garbage in, garbage out.

**ResolveURI** — RFC 3986 reference resolution.
```
Abstract: URI × Literal → URI
Python:   def execute(self, base: URIRef, relative: Literal) -> URIRef
JSON:     base: URI · relative: string-compatible Literal
```
- RFC 3986 §5.2 reference resolution, for a base of any scheme: the
  algorithm of §5.2.2, path merging per §5.2.3 and dot-segment removal per
  §5.2.4. If `relative` is itself an absolute URI, the result is `relative`
  with its dot segments removed. The scheme of the base is never dropped:
  `urn:a:b` with `#f` is `urn:a:b#f`, with `c` is `urn:c`, and
  `tag:ex.org,2024:a/b` with `c` is `tag:ex.org,2024:a/c`. (Libraries that
  resolve only a fixed list of hierarchical schemes, such as Python's
  `urljoin`, return `relative` unchanged for the others and do not conform.)

### 4.3 SPARQL operations

`SELECT`, `CONSTRUCT` and `DESCRIBE` run a query over a dataset given either
as `endpoint` — the URI of a SPARQL endpoint — or as `graph` — a `Graph` in
hand: the output of `GET`, `Merge` or an extraction, or an RDF data form. A
SPARQL query runs over a dataset wherever it lives, as `xsl:apply-templates`
runs over a tree in hand as readily as over `doc()`. Exactly one of the two is
given: neither raises `KeyError`, both `TypeError`. With `graph` the operation
is *pure* and local; with `endpoint` it is a *query* effect, and the response
format is negotiated transparently (SPARQL Results for `SELECT`, an RDF
serialization for `CONSTRUCT`/`DESCRIBE`) — a response that does not parse as
the negotiated format raises `ValueError` (§3.7).

Each operation takes a query of its own form: `SELECT` a `SELECT` query,
`CONSTRUCT` a `CONSTRUCT` query, `DESCRIBE` a `DESCRIBE` query. A query that
does not parse, or is of another form, raises `ValueError`, before any
network I/O. An `endpoint` is used as given, a query string of its own
included (`…/sparql?default-graph-uri=…`): the query is sent as one more
parameter of the SPARQL 1.1 Protocol request.

**SELECT** — execute a SPARQL SELECT query over an endpoint or a graph.
```
Abstract: (URI + Graph) × Literal → Result
Python:   def execute(self, source: URIRef | Graph, query: Literal) -> Result
JSON:     endpoint: URI or graph: Graph (exactly one)
          · query: string Literal (simple or xsd:string)
```
- Types are validated before any network I/O.

**CONSTRUCT** — execute a SPARQL CONSTRUCT query over an endpoint or a graph.
```
Abstract: (URI + Graph) × Literal → Graph
Python:   def execute(self, source: URIRef | Graph, query: Literal) -> Graph
JSON:     endpoint: URI or graph: Graph (exactly one)
          · query: string Literal (simple or xsd:string)
```

**DESCRIBE** — execute a SPARQL DESCRIBE query over an endpoint or a graph.
```
Abstract: (URI + Graph) × Literal → Graph
Python:   def execute(self, source: URIRef | Graph, query: Literal) -> Graph
JSON:     endpoint: URI or graph: Graph (exactly one)
          · query: string Literal (simple or xsd:string)
```
- What a description contains is the query processor's choice, as SPARQL 1.1
  §16.4 leaves it.

In the JSON serialization, `graph` takes a `Graph` value or an RDF data form;
the form is parsed with no base IRI, so its IRIs must be absolute (§2.3).

**Binding restriction.** `Substitute` and `Values` give variables of a SPARQL
query or update values without replacing them, after A. Seaborne's
*[Substitution](https://afs.github.io/substitute.html)*: a variable stays a
variable, and its bindings are restricted to the given values, so the result
still projects it, a `CONSTRUCT` template or an update template still uses it,
and every solution carries it. For a query or update `Q`, variables `V` and
rows `R` (one row for `Substitute`; a `Result`'s rows for `Values`):

1. *Renaming.* In every subquery (`{ SELECT … }`) of `Q` that does not project
   a variable of `V` — explicitly, or by `SELECT *` over a pattern that
   mentions it — that variable is renamed to a fresh variable throughout the
   subquery, so the subquery stays independent of the values.
2. *Occurrence.* Only the variables of `V` that occur in `Q` after renaming
   are restricted; if none occurs, `Q` is returned unchanged.
3. *Assignment.* A restricted variable that `Q` assigns — with `AS` (in
   `BIND`, a `SELECT` expression or `GROUP BY`) or in a `VALUES` block —
   raises `ValueError`: its value is given, and cannot be assigned again.
4. *Restriction.* Every group graph pattern of `Q` — the `WHERE` clause and
   every group within it, including those of `OPTIONAL`, `MINUS`, `UNION`,
   `GRAPH`, `SERVICE`, `EXISTS` and `NOT EXISTS` — gets the inline data
   `VALUES (?v₁ … ?vₙ) { (t₁ … tₙ) … }` of the restricted variables as its first
   element; a group that consists of a subquery is restricted in the
   subquery's own `WHERE` clause instead. The data is thereby joined with
   every basic graph pattern, path and `GRAPH` pattern of `Q`, as the note's
   `Replace` joins it, and also with a group that has none of its own (a
   `BIND` of a free variable, a group beginning with `OPTIONAL`), so the
   values are in every solution.

The result is the text of `Q` with those blocks inserted and those variables
renamed; nothing else changes. A query or update that does not parse raises
`ValueError`. A `CONSTRUCT WHERE { P }` or `DELETE WHERE { P }`, whose
pattern is also its template and so cannot hold `VALUES`, is first written in
its equivalent long form, `CONSTRUCT { P } WHERE { P }` or
`DELETE { P } WHERE { P }`. Terms are
written in SPARQL syntax: a URI as `<iri>` — one containing a character that a
SPARQL `IRIREF` excludes (space, `<`, `>`, `"`, `{`, `}`, `|`, `^`, `` ` ``,
`\`, or a control character) raises `ValueError` — and a Literal as a quoted
string in which every character SPARQL `ECHAR` names is escaped (`\t`, `\b`,
`\n`, `\r`, `\f`, `\"`, `\\`), followed by its language tag or
`^^<datatype>` (a simple literal has neither). A variable missing from a row
is `UNDEF`. A table with no rows is written `FILTER(1 = 0)`, which has the same
meaning in every group (an empty table joins with nothing) and which every
SPARQL processor evaluates, as an empty `VALUES` block is not. A `DESCRIBE`
without a `WHERE` clause (`DESCRIBE ?x`) is first given one, `WHERE { }`, so
that it has a group to restrict.

**Substitute** — restrict one SPARQL variable to a Term.
```
Abstract: Literal × Literal × (URI + Literal) → Literal
Python:   def execute(self, query, var, binding_value) -> Literal
JSON:     query: Literal (a SPARQL query or update) · var: Literal (variable
          name, with or without `?`/`$`) · binding: URI + Literal (Term or
          SPARQL JSON term form, §2.4)
```
- Binding restriction (above) of `var` to the one-row table `{ var ↦ binding }`.
  `SELECT ?city ?label WHERE { ?city rdfs:label ?label }` with `city` ↦ `<C>`
  is `SELECT ?city ?label WHERE { VALUES (?city) { (<C>) } ?city rdfs:label
  ?label }`: still valid, and its rows still carry `?city`.
- A `BNode` value raises `TypeError`: a blank-node label in a query is a fresh
  variable, not a reference.
- `Substitute` is `Values` over a one-row, one-column table: the two apply
  the same binding restriction, and `Values` is the general form (several
  variables, many rows, `UNDEF`). Both are kept, `Substitute` as the common
  single-variable case; they may be merged into one operation later.

**Values** — restrict SPARQL variables to the rows of a result set.
```
Abstract: Literal × Result × Maybe (Sequence Literal) → Literal
Python:   def execute(self, query: Literal, data: Result,
                      vars: Optional[List[str]] = None) -> Literal
JSON:     query: Literal (a SPARQL query or update) · data: Result
          · vars: Maybe (array of string Literals)
```
- Binding restriction (above) of the data's variables to its rows: the
  set-valued counterpart of `Substitute`, which lets one query be constrained
  by, or batched over, the results of another. Columns default to the
  result's variables; `vars` selects and orders them (names given with or
  without `?`). A row that does not bind a column has `UNDEF` there. A blank
  node in the data raises `ValueError` (forbidden in `VALUES`).

**SPARQLString** — write a SPARQL query for an endpoint from a natural-language
question, via an LLM. *Non-deterministic*; external service call. It is the
`xsl:evaluate` of the algebra: the query is a string computed at run time, and
`projection` is that instruction's `as`, the shape the result must have.
```
Abstract: URI × Literal × Maybe (Sequence Literal) × Maybe (Sequence Value)
          → Literal
Python:   def execute(self, endpoint: URIRef, question: Literal,
                      projection: Optional[List[Literal]] = None,
                      context: Optional[List[Any]] = None) -> Literal
JSON:     endpoint: URI · question: string-compatible Literal
          · projection: Maybe (array of string Literals — variable names,
            given bare or with `?`/`$`)
          · context: Maybe (array of forms)
```
- The result is a simple literal holding a SPARQL 1.1 query that parses. When
  `projection` is given, the query is a `SELECT` that projects every named
  variable, named exactly so (it may project others as well), because the
  program reads those names from its rows.
- `context` is a sequence form (§2.2), evaluated eagerly like any argument;
  an element whose value is a sequence contributes its items. The values (a
  `Result`'s rows, a `Graph`) are shown to the model as what the endpoint
  holds, cut to a prompt-sized excerpt, before it writes the query. This is
  how a program explores an endpoint it does not know (a predicate
  inventory, a label lookup) with ordinary operations that are visible in
  the program. An empty value (a `Result` with no rows, an empty `Graph`) is
  an error (`ValueError`), raised before the model is called: what the
  exploration assumed does not match the endpoint, and the query cannot be
  written from it.
- An answer that does not parse, or does not have the declared projection,
  goes back to the model with the reason, a bounded number of times, before
  the operation fails with `ValueError`. The implementation may also put the
  query's `WHERE` pattern to `endpoint` as an `ASK` — the pattern alone, with
  the query's `FROM`/`FROM NAMED` but without its projection, grouping,
  `HAVING`, ordering, `LIMIT`/`OFFSET` or trailing `VALUES` — and send a query
  whose pattern matches nothing back too. That read decides the string and is never returned; the
  rows are `SELECT`'s. Because an empty answer can be the true one, a query
  that still matches nothing after the last attempt is returned.
- The generated query text is not otherwise specified.

### 4.4 Linked Data (HTTP) operations

The Linked Data operations are RDF-specific and **symmetric**: they read and
write RDF graphs. Content negotiation is handled transparently by the
implementation — RDF media types are requested and offered; the concrete
serializations on the wire are implementation detail and never visible in
the algebra. A response that is not an RDF representation — an unsupported
media type, a missing `Content-Type`, or a body that does not parse as its
declared RDF type — raises `ValueError` (§3.7).

`POST`, `PUT` and `PATCH` return a single-row `Result` with variables
`status` (`xsd:integer` HTTP status) and `url`. `url` is the URI of the
resource that the write produced: the response's `Location` when it has one,
otherwise the request URI. A relative `Location` is resolved against the
request URI (RFC 3986 §5).
A response outside the 2xx range is an error (`ValueError`, §3.7), as an
`xsl:result-document` that cannot be written is: the status and the server's
reason are reported, and nothing after the write runs. Transport failures
propagate per §3.7. A `303 See Other` answered to a write reports success,
as in the Post/Redirect/Get pattern: the write was made and `Location` names
its result, which is the `url` reported and is not dereferenced. Any other
redirect (3xx) answered to a write is an error and is not followed: the body
was written against the request URI, so resending it to another URI writes a
different resource from the one the program named (a document's own triples
would describe the old URI). A `GET` follows redirects.

Some servers apply a write as read-modify-write and require a write to an
existing resource to be conditional (`428 Precondition Required` without
one). For them, the implementation reads the resource's entity tag with
`HEAD`, sending the same `Accept` as the write since the tag names a
negotiated variant, and sends it as `If-Match`. A resource whose `HEAD` is
not answered 2xx — it does not exist, or the server will not say (a server
may answer a missing resource `403` rather than `404`) — or that has no tag,
is written unconditionally. The tag is read
immediately before the write, not when the program last read the resource,
so this satisfies the server's precondition but does not protect against
lost updates. A write that another client makes between the `HEAD` and the
write is answered `412`, which is an error like any other non-2xx answer.
This is transport, like content negotiation, and not visible in the algebra.

The reported `url` is reached by lookup, `Filter(Filter(PUT(…), 1), "url")` —
the first row, then its `url` (§4.1). Where the written document is wanted as
a graph, `ForEach(select: PUT(…), operation: GET(url: Value(name: url)))`
makes the row the focus and dereferences it, as `xsl:for-each` over a single
item is used to make it the context item.

**GET** — dereference a URI to an RDF graph. *Query* effect.
```
Abstract: URI → Graph
Python:   def execute(self, url: URIRef) -> Graph
JSON:     url: URI
```

**POST** — append RDF data to a resource. *Update* effect.
```
Abstract: URI × Graph → Result
Python:   def execute(self, url: URIRef, data: Graph) -> Result
JSON:     url: URI · data: Graph or RDF data form (parsed with base = url)
```

**PUT** — replace a resource's RDF representation. *Update* effect.
```
Abstract: URI × Graph → Result
Python:   def execute(self, url: URIRef, data: Graph) -> Result
JSON:     url: URI · data: Graph or RDF data form (parsed with base = url)
```

**PATCH** — apply a SPARQL Update to a resource. *Update* effect.
```
Abstract: URI × Literal → Result
Python:   def execute(self, url: URIRef, update: Literal) -> Result
JSON:     url: URI · update: Literal (SPARQL Update string)
```

### 4.5 Graph operations

**Merge** — union of graphs.
```
Abstract: Sequence Graph → Graph
Python:   def execute(self, graphs: List[Graph]) -> Graph
JSON:     graphs: array of Graph or RDF data forms
```
- Set union of triples: duplicate triples collapse. Blank-node labels are
  taken as-is (this is graph union, not RDF merge — graphs sharing a label
  will coalesce on it). Input order is irrelevant to the result.

### 4.6 Schema operations

All take `endpoint`, the URI of a **SPARQL endpoint**, query the instance
data there, and return an ontology `Graph`. *Query* effect.

```
Abstract: URI × Maybe Result → Graph
Python:   def execute(self, endpoint: URIRef,
                      bindings: Optional[Result] = None) -> Graph
JSON:     endpoint: URI · bindings: Maybe Result
```

- Without `bindings`, an extraction describes the whole endpoint. With
  `bindings`, it describes only the subjects in the result's `subject`
  column, which are put into the extraction query as a `VALUES` block (§4.3
  `Values`). This is how a program says "these": the instances of a class, a
  sample of them, or whatever an exploration found. It keeps the extraction
  usable against a public endpoint, and as a `SPARQLString` context (§4.3).
- `bindings` that do not bind the variable `subject`, or that have no rows,
  raise `ValueError`. A non-`Result` raises `TypeError`.
- The extractions read the default graph and every named graph, since an
  endpoint (LinkedDataHub's, for one) may keep each document in a named graph
  of its own. If an endpoint refuses `GRAPH` in a query, the implementation
  queries the default graph only. This is transport.
- Inferences are closed-world over the triples present.

**ExtractClasses** — classes present in the data (`owl:Class` candidates),
from `rdf:type` usage.

**ExtractDatatypeProperties** — `owl:DatatypeProperty` candidates from
literal-valued predicates, with `rdfs:domain` when the subjects share one
class, `rdfs:range` from the literal datatypes, and a
`owl:maxQualifiedCardinality 1` restriction on the domain when no subject
has more than one value.

**ExtractObjectProperties** — `owl:ObjectProperty` candidates from IRI- and
blank-node-valued predicates, with `rdfs:domain` when the subjects share one
class and `rdfs:range` from a sampled object's class. It infers
`owl:FunctionalProperty` when no subject has more than one object for the
property.

**ExtractOntology** — the union of the three extractions above (classes plus
datatype and object properties) as one graph, each scoped by the same
`bindings`.

### 4.7 Reconciliation

**Reconcile** — the entities a reconciliation service offers for a name, as
a `Result`. *Query* effect.
```
Abstract: URI × Literal × Maybe Literal × Maybe Literal → Result
Python:   def execute(self, endpoint: URIRef, query: Literal,
                      type: Literal | None = None, limit: Literal | None = None) -> Result
JSON:     endpoint: URI · query: string Literal · type: Maybe string Literal
          · limit: Maybe xsd:integer Literal
```

The service at `endpoint` speaks the W3C Entity Reconciliation Service API
(https://www.w3.org/community/reports/reconciliation/CG-FINAL-specs-0.2-20230410/),
a JSON protocol, as SPARQL is spoken to an endpoint by `SELECT`: Wikidata's
service (`https://wikidata-reconciliation.wmcloud.org/en/api`) is one
`endpoint` of many. The service's manifest — a `GET` of `endpoint` — gives the
`identifierSpace` its candidate ids are local to; a manifest without one
raises `ValueError`. The query is sent as the protocol's `queries` form field,
with `type` (one of the service's type ids, Wikidata's `Q515` for a city)
restricting the candidates and `limit` capping how many come back.

The `Result` has the variables `entity`, `name`, `description`, `score` and
`match`, and one row per candidate in the service's order, best first:
`entity` is the candidate's id resolved against the identifier space (RFC
3986), `name` its name, `description` its description when the service gives
one (unbound otherwise), `score` an `xsd:decimal` and `match` an
`xsd:boolean`, whether the service takes the candidate as the match. A name
nothing reconciles to is the empty `Result`. A response that is not JSON
raises `ValueError`; an answer outside 2xx propagates as the transport failure
it is (§3.7), as a `GET`'s does. What the chosen entity says is a `GET` of its
`entity` away, as a row of `SELECT` is dereferenced (§4.4).

## 5. Conformance notes

- The JSON serialization here and the XML serialization used by REST-VKG are
  two concrete syntaxes of the same abstract algebra. They share operation
  names and abstract signatures, and both implement the whole catalog of §4.
  The XML serialization spells the sequence form as a `Sequence` element,
  since XML has no arrays. Both accept `STRUUID` as a deprecated alias of
  `StrUUID`.
- Extension families (Appendix A) are named differently in the two
  serializations, since JSON has no namespaces: a family's XML namespace and
  prefix correspond to a fixed JSON name prefix, given in the family's
  appendix. The XML executor dispatches on the expanded name, and argument
  elements stay in the algebra's namespace.
- What the XML serialization still owes the spec (each item observed by
  running REST-VKG's executor):
  - An operation finds a named argument among all its descendants, not its
    children, in most core operations (`GET`, `POST`, `PUT`, `PATCH`, `Str`,
    `URI`, `EncodeForURI`, `ResolveURI`, `Replace`, `Substitute`, `Values`,
    `Bindings`, the `Extract*` `endpoint`, and `Iterate`'s `next-iteration`,
    `break` and next parameters). An argument that contains a nested
    operation with an argument of the same name, or an omitted argument, is
    read from the nested operation: a `PUT` whose `url` holds a `POST` sends
    the `POST`'s graph.
  - Text arguments are whitespace-trimmed, so `" "` is `""` (a `Concat`
    separator, a `Replace` replacement).
  - The variable environment is threaded only inside sequence constructors
    (`Sequence`, and the `operation` of `ForEach` and `Iterate`), not across
    the operands of a call (§3.8 CALL, OBJ). A `Variable` written as an
    operand is an error (`Unit` is not a term), and a `Sequence` operand is
    an error even with one item.
  - `Iterate` collapses a parameter's value: a `Result` to the lexical form of
    its first row's first bound value as a string (an IRI becomes a string
    literal, a datatype is lost), an empty `Result` or empty sequence to
    `""`, a one-item sequence to that item; two or more items are an error.
    The algebra binds the value as it is, and `Str(Filter(Filter(…, 1),
    "name"))` expresses the collapse. A parameter named `totalLimit` stops the
    loop once its graph items hold that many distinct subjects, which no
    parameter means in the algebra.
  - `Concat`, `EncodeForURI` and every argument of `Replace` accept literals
    of any datatype, and `ResolveURI` accepts a literal `base` and a
    non-string `relative`; per §4.2 these are type errors.
  - `Replace` uses Java's regular-expression dialect and replacement syntax
    (`${name}`, possessive quantifiers, `\p{javaLowerCase}`), not XPath's.
  - `ResolveURI` resolves with `java.net.URI.resolve`, which departs from
    RFC 3986 §5 for an empty reference, a query-only reference and dot
    segments above the root.
  - `Value` with a bare name that misses the focus item falls back to the
    variables, with a deprecation warning (§3.4 keeps the two domains apart).
  - `SELECT` reads an `endpoint` holding an operation as a graph and fails,
    and `SPARQLString` reads its `endpoint` as text without evaluating it, so
    neither takes a computed endpoint (`CONSTRUCT` and `DESCRIBE` do).
  - `Substitute` replaces variables with terms instead of restricting them
    (§4.3 binding restriction), and `Values` appends a trailing `VALUES`; its
    textual replacement also leaves newlines unescaped, ignores a name given
    with `?`, and applies bindings one after another.
  - A write reports a relative `Location` unresolved.
  - `ldh-AddFile` reports a non-2xx answer as a row rather than an error, and
    its `url` is the document, not the uploaded file (Appendix A).
- An XML text argument has no integer/string distinction, so a `Filter`
  expression that reads as an integer is a position. A variable whose name
  is all digits, which SPARQL allows, is looked up there as `?1`.
- MCP exposure (`mcp_run`) is an interface adapter, not part of the algebra;
  its plain-JSON conversions are implementation detail.

---

## Appendix A — LinkedDataHub extension operations (informative)

The `ldh-*` operations target a LinkedDataHub instance and compose the core
operations above (mostly `PUT`/`POST`/`PATCH` with LDH vocabularies). The
update operations return the single-row `Result` of §4.4 (`status`, `url`),
so they compose exactly as `PUT` does, and are subject to the same rules
(§3.6, §4.4); `ldh-List` *(query)* returns a `Result` with one row per child
document, variables `child` (URI) and `thing` (`Maybe URI`, its
`foaf:primaryTopic`). All are *update* effects unless noted.

They are an extension family, as `ixsl:` extends XSLT:

| Family | XML namespace | XML prefix | JSON name prefix |
|--------|---------------|------------|------------------|
| LinkedDataHub | `https://w3id.org/atomgraph/web-algebra/linkeddatahub` | `waldh` | `ldh-` |

In XML, an operation of the family is an element in the family's namespace
whose local name is the JSON name without the prefix (`waldh:CreateItem` is
`ldh-CreateItem`). Its argument elements are in the algebra's namespace, as
every argument is: arguments are the algebra's structure, and the family
names only what is done with them. JSON has no namespaces, so the name prefix
stands for the namespace there. A prefixed name such as `waldh:CreateItem`
cannot serve instead: the JSON operation names are also the names of the
operations' MCP tools, and an MCP tool name allows only ASCII letters, digits,
`_`, `-` and `.`. The two spellings denote the same operations.

| Operation | JSON args (`Maybe` = optional) |
|-----------|--------------------------------|
| `ldh-CreateContainer` | `parent: URI · title: Literal · slug: Maybe Literal · description: Maybe Literal · children_view: Maybe Literal (xsd:boolean) · primary_topic: Maybe Literal · if_absent: Maybe Literal (xsd:boolean)` |
| `ldh-CreateItem` | `container: URI · title: Literal · slug: Maybe Literal · description: Maybe Literal · primary_topic: Maybe Literal · if_absent: Maybe Literal (xsd:boolean)` |
| `ldh-List` *(query)* | `url: URI · endpoint: URI` (or `base: Literal`, from which `endpoint` = `base` + `sparql`) |
| `ldh-AddFile` | `url: URI · file: Literal (path) · title: Literal · description: Maybe Literal · content_type: Maybe Literal` |
| `ldh-AddGenericService` | `url: URI · endpoint: URI · title: Literal · description/fragment: Maybe Literal · graph_store: Maybe URI · auth_user/auth_pwd: Maybe Literal` |
| `ldh-AddResultSetChart` | `url: URI · query: URI · title: Literal · chart_type: URI · category_var_name: Literal · series_var_name: Literal + Sequence Literal · description/fragment: Maybe Literal` |
| `ldh-AddSelect` | `url: URI · query: Literal · title: Literal · description/fragment: Maybe Literal · service: Maybe URI` |
| `ldh-AddConstruct` | `url: URI · query: Literal · title: Literal · description/fragment: Maybe Literal · service: Maybe URI` |
| `ldh-AddView` | `url: URI · query: URI · title: Literal · description/fragment: Maybe Literal · mode: Maybe URI · show_when_empty: Maybe Literal (xsd:boolean)` |
| `ldh-AddObjectBlock` | `url: URI · value: URI · title/description/fragment: Maybe Literal · mode: Maybe URI · graph: Maybe URI` |
| `ldh-AddXHTMLBlock` | `url: URI · value: Literal (XHTML) · title/description/fragment: Maybe Literal` |
| `ldh-RemoveBlock` | `url: URI · block: Maybe URI` |
| `ldh-GenerateOntologyViews` *(pure)* | `ontology: Graph · base_uri: URI · service_uri: URI` |
| `ldh-GenerateClassContainers` | `ontology: Graph · parent_container: URI · endpoint: URI · service_uri: URI` |
| `ldh-GeneratePortal` | `endpoint: URI · ontology_namespace: URI · parent_container: URI` |

`ldh-CreateContainer` and `ldh-CreateItem` write the document at the parent's
URI extended by `slug` and `/`; without a `slug` the segment is a fresh
lowercase UUID, as in the LinkedDataHub CLI. They only create: the write is
a `PUT` with `If-None-Match: *` and no `If-Match` (§4.4), as LinkedDataHub's
CLI create commands and its client's create forms send it, so a server
refuses it `412` where a document already exists and leaves that document as
it is. The refusal is the operation's error (§3.7), unless `if_absent` is
true: then the existing document is the result, as an existing directory is
for `mkdir -p` — the single row of §4.4 with `status` 412 and the document's
`url`. Nothing was written, so that `url` is not reported to an enclosing
`ForEach` as a write (§3.6). Replacing a document is `PUT`'s.

What the operations write is what LinkedDataHub's CLI writes for the same
inputs (its `rdf` module), so a document made either way is the same:

- `ldh-CreateContainer` gives the container its first content block,
  `rdf:_1`, an `ldh:Object` of `ldh:ChildrenView`, unless `children_view` is
  false: then it has no content, which `ldh-AddObjectBlock` and
  `ldh-AddXHTMLBlock` append as to any document.
- `primary_topic` (`ldh-CreateContainer`, `ldh-CreateItem`) is a URI
  reference resolved against the document's URI (RFC 3986), written as the
  document's one `foaf:primaryTopic` — `#this` names the conventional
  fragment.
- `ldh-AddObjectBlock`'s `graph` is the block's `ldh:graph`: the document
  that describes `value`, read in its place.
- `ldh-AddResultSetChart` writes one `ldh:seriesVarName` per name of
  `series_var_name`, a name or a sequence of names.
- `ldh-AddView`'s `show_when_empty` is the view's `ldh:showWhenEmpty`
  (LinkedDataHub shows an empty view unless it is `false`).

A `fragment` names the resource an operation creates in the document,
`url#fragment`; it is given with or without the leading `#`. Without one the
resource is a blank node.

`ldh-AddSelect` and `ldh-AddConstruct` record a stored query (`sp:Select`,
`sp:Construct`) in the document. Two differences between the serializations
are forced by the XML one running as a service: its `AddFile` takes `file`
as a URL that the server fetches, since a local path would let a submitted
program upload any file the server can read; and it leaves out the
`Generate*` operations, which only the JSON serialization has.

`ldh-AddFile` uploads the file's bytes and appends its description to `url`.
Its `url` is the uploaded file's URI, not the document's: the resource the
document describes, after the upload, with `foaf:sha1` equal to the hex SHA-1
of the bytes (LinkedDataHub stores them at `uploads/{sha1}` resolved against
the application's base URI, which a client cannot assume to be the origin).
That is the URI an `ldh-AddObjectBlock` places. A document that does not
describe the upload after a 2xx answer raises `ValueError`. LinkedDataHub appends an upload rather than
rewriting the document, and asks no `If-Match` of it.

`ldh-GenerateOntologyViews` *(pure)* builds, from its arguments alone, the
views of the object properties of `ontology`, for writing into the
application's namespace ontology, where
LinkedDataHub's client looks them up: a view is shown on a resource whose
type is a class the view names with `ldh:appliesTo` (LinkedDataHub 6.8.0;
earlier versions ignore it). Their queries read the resource shown as
`$about`, the variable the client binds. For an `owl:ObjectProperty` `p` with
local name `n` (suffixed `_` and the first 6 hex digits of the SHA-1 of `p`'s
URI where two properties share one), with `B` = `base_uri` and
`S` = `service_uri`:

- If `p` has an `rdfs:domain` that is a URI and is not an
  `owl:FunctionalProperty`:
  `B#n_View`, an `ldh:View` (`dct:title` `n`, `ac:mode`
  `ac:TableMode`, `ldh:showWhenEmpty` `false`, `ldh:appliesTo` every
  `rdfs:domain` of `p` that is a URI) whose `spin:query` is
  `B#n_Query`, an `sp:Select`
  (`dct:title` `Select n`, `ldh:service` `S`) with `sp:text`
  `SELECT DISTINCT ?related WHERE { GRAPH ?g { $about <p> ?related } }`.
- If `p` has an `rdfs:range` that is a URI and is not an
  `owl:InverseFunctionalProperty`:
  `B#n_InverseView`, an `ldh:View` (`dct:title`
  `n (inverse)`, `ac:mode` `ac:TableMode`, `ldh:showWhenEmpty` `false`,
  `ldh:appliesTo` every `rdfs:range` of `p` that is a URI) whose
  `spin:query` is
  `B#n_InverseQuery`, an `sp:Select` (`dct:title` `Select n (inverse)`,
  `ldh:service` `S`) with `sp:text`
  `SELECT DISTINCT ?related WHERE { GRAPH ?g { ?related <p> $about } }`.
- For every `p` given a view, its `rdfs:domain` and `rdfs:range` triples in
  `ontology`, the declarations the views' classes come from.

A domain or range that is not a URI, such as an `owl:unionOf` class
expression, names no class: its members are not read, and the view applies
to the URIs alone. A view is hidden while its query matches nothing (`ldh:showWhenEmpty`
`false`), so a resource shows only the relationships it has. A property with
neither a domain nor a range that is a URI gets no view: the client could not show one. `ldh-GeneratePortal` writes an `sd:Service` for `endpoint` at
`ontology_namespace#Service` (`ldh-AddGenericService`), extracts the ontology
of `endpoint`, `POST`s its views (with that service) to `ontology_namespace`,
and generates the class containers under `parent_container`.
