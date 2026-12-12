# Working on this codebase

For changing the library itself. If you only want to **read or edit a flow**,
you want [LLM-GUIDE.md](LLM-GUIDE.md) instead — it is self-sufficient and you do
not need anything here.

Counts and figures live in [STATS.md](STATS.md), generated from the data.

---

## 1. The shape of the project

```
tools/upgrade.ts              an APK        -> all of the below, in order
tools/generate_schema.py      APK sources  -> src/data/schema.json, catalog.json, format.json
tools/generate_exprtable.py   APK sources  -> src/data/exprtable.json
tools/generate_required.py    APK sources  -> src/data/required.json
tools/mine-conventions.ts     a flow corpus-> src/data/conventions.json
tools/generate-stats.ts       the above    -> docs/STATS.md

src/flo/binary.ts    varints, Java modified UTF-8
src/flo/codec.ts     .flo reader/writer, driven by schema.json
src/flo/model.ts     object graph <-> blocks + connections, validateModel
src/flo/expr.ts      expression nodes -> Automate source
src/flo/exprparse.ts Automate source -> expression nodes
src/flo/blocks.ts    ports, categories, field kinds, captions
src/flo/lint.ts      will this flow work on a device?
src/flo/json.ts      lossy readable projection
src/ui/              React editor

tools/explain-flow.ts     npm run explain — what does this flow do?
tools/lint-flow.ts        npm run lint
tools/blocks.ts           npm run blocks — find a block type
tools/fetch-community.ts  build a corpus from the community site
tools/audit-corpus.ts     npm run audit — what do we still get wrong?
tools/diff_schema.py      what changed between two Automate releases?
tools/bisect-gates.ts     which version gate makes an old flow unreadable?
```

**Nothing about the format is hand-written.** `src/data/*.json` is generated;
never edit it. Fix the generator and re-run.

---

## 2. The invariant everything rests on

Opening a `.flo` and saving it untouched must reproduce the file **byte for
byte**, through both the codec and the editor's own load/save path.

That is the only real proof the schema is right. The format has hundreds of
optional, version-gated fields; a reader that misunderstands one would quietly
drop or corrupt it, and nothing else would notice. Two tests enforce it:

```bash
FLO_FIXTURES=/dir/with/flo/files npm test
```

### What it does *not* prove

Round-tripping only tests files that came **from** Automate. The moment we
*author* a graph, it says nothing — and every bug that reached a device lived in
exactly that gap. §5 is about closing it.

---

## 3. Regenerating for a new Automate release

You need the APK for this. It is LlamaLab's, so this repo does not carry it and
none of the generated files depend on you having it — `src/data/*.json` is
committed, and that is what the library reads. Get the APK off a device (any
file manager can share an installed app) or from APKMirror.

```bash
npm run upgrade -- /path/to/automate.apk
```

That decompiles it, regenerates all four data files plus BLOCKS.md and
STATS.md, and prints what the release changed. It stops at the first failure
rather than leaving the data half-updated. Pass a jadx output directory instead
of the APK to skip the decompile.

It needs [jadx](https://github.com/skylot/jadx) on PATH (or `JADX=/path/to/jadx`).
It runs jadx with `--show-bad-code`: jadx stubs out a few methods it cannot
restructure, and a stub parses into a layout that is confidently wrong.

### Then prove it

The upgrade command changes data. It does not tell you the data is right, and
nothing in it can. That takes real flows:

```bash
npx tsx tools/fetch-community.ts corpus --max 400 --min-statements 25
npm run audit -- corpus        # what this build cannot read, and why
FLO_FIXTURES=corpus npm test   # byte-exact round trip on the rest
```

The fetch takes about ten minutes. What you are looking for:

- **The audit is clean on flows written by the new release.** Old versions
  failing is the standing legacy gap ([§6](#6-known-gaps)), not a regression.
- **`npm test` passes**, including `tests/generated-data.test.ts` — the
  invariants of the generated data itself, which catch a generator that
  half-works at the point it produces the data rather than three files away.

`FLO_FIXTURES` wants flows that all parse; the corpus deliberately contains
some that do not. Filter it first if the round-trip tests complain about files
the audit already reported.

### What made 1.51 → 1.53 expensive, and why it should not repeat

Almost every obfuscated name moved: the registry `Q3.g` → `R3.g`, expressions
`K3` → `L3`, values `I3` → `J3`, annotations `@E3` → `@F3`, the read method
`z0()` → `o0()`, the decoder's version field, and the interfaces a field is
cast to. On top of that jadx renumbers its own synthetic names, so `K3.C1036d`
became `L3.C1039d` and the field `f15575X` became `f16218X` — same Java field.

The generators matched all of it by name and broke on every one. They no longer
match on any obfuscated name — see "Nothing is matched by an obfuscated name"
under *What is generated, and from what* below.

### Reading the diff

`diff_schema.py` classifies changes by how much attention they need.

- **New object types** — a release added blocks or functions. Nothing to do: the
  generated catalog already carries titles, icons, ports and fields, so they
  appear in the palette automatically.
- **Changed fields on existing types** — the case to be careful about. A new
  field gated at a newer format version is normal. A field that changed *shape*,
  or moved, means old and new files are read differently; the round-trip tests
  are what confirm the generator got it right.
- **Removed types** — rare. Check no flow you care about still uses them.
- **A raised format version** — nothing to do. It is read from the APK into
  `src/data/format.json`, and `CURRENT_VERSION` comes from there.

### Why the format version matters

Every `.flo` records the version it was written in, and the editor preserves it:
loading an old flow and saving it writes the same version again, which is what
keeps round-tripping old files byte-exact. `CURRENT_VERSION` is only used for
flows created from scratch.

A newer release may add fields to existing blocks, and a reader that does not
know about them would desynchronise mid-stream and silently misread the rest.
The app refuses such a file outright, throwing `InvalidVersionException`.

This codec does not, because the version number over-states the problem. A
release changes a few block types; a file that uses none of them holds nothing
new, and refusing it on the number alone locks people out of files this code
reads correctly. `CURRENT_VERSION` is the rule set, not a ceiling.

So `parseFlo` reads the file and then re-encodes it. Identical bytes mean every
field was accounted for — an unknown field would have left bytes unread and
thrown the stream out of step, and the copy could not have matched. The flow
then carries `aheadOfBuild`, which the editor reports. A mismatch, or a parse
failure, is refused with the version named in the message.

This is the same standard as the round-trip tests, applied per file at read time
rather than to a fixed corpus. It is evidence, not a guess, but it is not proof:
regenerate the schema when you have the newer APK.

### What is generated, and from what

| Output | Generator | Source |
| --- | --- | --- |
| `src/data/format.json` | `tools/generate_schema.py` | the version check in the app's flow reader |
| `src/data/schema.json` | `tools/generate_schema.py` | each type's read method, including version gates |
| `src/data/catalog.json` | `tools/generate_schema.py` | the block annotations, `strings.xml`, `integers.xml`, `layout/block_*.xml` |
| `src/data/exprtable.json` | `tools/generate_exprtable.py` | each expression node's to-source method |
| `src/data/required.json` | `tools/generate_required.py` | `Required…Exception` guards in the app's runtime code |
| `src/data/conventions.json` | `tools/mine-conventions.ts` | a corpus of real flows |
| `docs/BLOCKS.md` | `npm run blocks -- --write-index` | the generated catalog |
| `docs/STATS.md` | `npm run docs:stats` | all of the above |
| `public/fonts/AutomateIcons.ttf` | `scripts/extract-apk-assets.mjs` | the APK (not redistributed) |

The generators read decompiled Java as text. That sounds fragile, but it is
deliberately narrow: they recognise only the handful of mechanical shapes the
app's serialization code actually uses, and fail loudly rather than guessing.
Decompiler quirks already handled: `this` aliased to a local, virtual dispatch
through hook methods overridden by subclasses, and reads whose values are
discarded but still occupy bytes.

A decompiler can also duplicate a shared read tail into a version branch while
losing the jump around it. The extractor rejects fields whose read windows
overlap, allowing the existing checked manual spec to take over. A type without
such a fallback remains unresolved instead of producing a corrupt schema.

#### Nothing is matched by an obfuscated name

Those move between releases. Every one is found by what it *is*:

| What | How it is found |
| --- | --- |
| the type registry | the file that lists `Delay`, `Interact` and `FlowBeginning` |
| the decoder class | it throws `InvalidVersionException` and reads an unsigned short |
| the read method | the one method taking the decoder |
| the version field | what the version check stores before it throws |
| the annotation package | the doc annotation on a block that must carry one |
| the variadic base | the first ancestor of `Max` whose read is the variadic shape |
| the accepted format version | the version check's own argument |
| everything else | its wire type id, which the file format fixes |

Two things are then renamed on the way out, so nothing downstream depends on a
name the decompiler chose: the positional fields become `_id`/`_x`/`_y`, and a
field's cast becomes `statement`/`expression`/`variable`. jadx's numeric prefix
is stripped from the rest. `tests/generated-data.test.ts` enforces all of it.

Add a lookup by name and it will break on the next release.

### The manual-spec trap

`MANUAL_SPECS` in `generate_schema.py` is a **fallback** for classes the
extractor cannot parse. A wrong entry therefore sits unused and correct-looking
until the day extraction fails and it gets picked up.

That happened. `MotionGesture`'s spec claimed it extends `IntermittentDecision`;
it extends `Action`. Two ports and a continuity were read where the file holds
one port, so every flow containing the block desynchronised from that point on,
at every format version. The generator now refuses a spec whose claimed
superclass the class does not have — keep that check working.

---

## 4. The corpus

Byte-exactness needs files that came from Automate, and the conventions half of
the linter needs a lot of them from a lot of people.

```bash
npx tsx tools/fetch-community.ts corpus --max 900 --min-statements 30
npx tsx tools/fetch-community.ts corpus --max 500 --max-data-version 111  # old formats
npm run audit -- corpus
npx tsx tools/mine-conventions.ts corpus > src/data/conventions.json
npm run docs:stats
```

The corpus is **not** committed — other people's flows, and `.gitignore`
excludes private `*.flo` files and `corpus/`. Only the owner-approved examples
in `Sample AI generated flows/` are tracked.

Selection matters more than volume. The catalogue holds tens of thousands of
flows; the fetcher ranks by statement count, because one large flow exercises
far more of the block vocabulary than thirty small ones, and caps flows per
author so one prolific person's near-identical flows cannot turn a corpus
statistic into a statistic about their habits.

### `npm run audit` vs `npm test`

They are opposites on purpose. The test suite needs a corpus it **passes**;
`audit-corpus.ts` is meant to be pointed at flows written by strangers and to
come back with a **list**. Failures there are the backlog, not a broken build.

When a flow will not open, the error names the block that lost its place:
parsing stops at the first block whose statement id and grid position cannot be
real, and reports the objects read just before it (`FloDecodeError.trail`). A
desync otherwise only surfaces where the stream happens to run out, arbitrarily
far from the fault, with a trail that is just a march through whatever type ids
the noise decoded to.

---

## 5. The linter

<a id="the-linter"></a>

`validateModel()` asks *will Automate load this file?* — argument types, ports,
dangling connections. All derivable from the format.

`lintFlow()` asks *will it then work?* Nothing in the format can answer that, so
its rules come from two places, and neither is trustworthy alone:

- **`generate_required.py`** reads the app's own runtime guards — the
  `Required…Exception` sites. It follows `extends` (`AdbShellCommand` inherits
  its `alias` check from `AdbAction`) and scans every method, not just `p1`
  (`AdbShellCommand`'s own `command` check lives in the virtual hook `q`). That
  over-approximates: some guards sit on paths only certain configurations take.
- **`mine-conventions.ts`** counts how often real flows set each field. It
  cannot tell a convention from one author's habit, and says nothing about why.

`lintFlow` combines them. A field the app checks that *all* real blocks set is
an **error**; one the corpus sometimes leaves empty, or has never seen, is a
**warning** carrying its own counts.

### Calibration is load-bearing

`CONVENTION_RATIO` (0.95, in `src/flo/lint.ts` and mirrored in
`mine-conventions.ts`) decides what is worth mentioning. It has already been
wrong once: at 0.98, tripling the corpus took `startActivity` on `Dialog
message` from 243/246 to 1540/1597 — 96.4% — and the rule that motivated the
entire linter silently switched itself off. Its test still passed, because
`Dialog choice` sits higher and satisfied the assertion alone.

Two lessons worth keeping: a threshold near real data needs a test that names
each case rather than any case, and **the corpus should report 0 errors** —
flows that work must stay silent, or the signal is worthless.

Some false positives are inherent. Statistics cannot distinguish "deliberately
assigns null" from "nobody filled this in". That is why findings are advice,
carry their evidence, and never block a save.

---

## 6. Testing

```bash
npm test                                   # unit + generated-doc checks
FLO_FIXTURES=/dir/with/flos npm test       # adds the fidelity suite
npm run audit -- corpus                    # the backlog, not a build gate
```

| Test | Guards |
| --- | --- |
| `roundtrip` | byte-exactness, through codec and model |
| `variables` | one node per variable name (see below) |
| `expr`, `exprparse` | every expression in every fixture renders and re-parses |
| `guide` | the code examples in LLM-GUIDE.md actually run |
| `stats` | `docs/STATS.md` matches the data |
| `lint` | the promotion rule, and silence on real flows |
| `example-app-usage` | the worked example in `examples/` |

`tests/guide.test.ts` executing the guide's examples is why that document can be
handed over without a warning about staleness. Keep it that way: an example
added to the guide should be added there too.

---

## 7. Things that cost a day, so they are written down

**A variable is its node, not its name.** Automate gives each distinct `I3.l`
instance a slot index at load time and addresses variables by that index; the
name is only ever displayed. Two nodes spelled `host` are two unrelated
variables. `variableRef()` and `parseExpression()` mint a fresh node per call,
so `fromModel()` merges them by name on save. Do not defeat that.

**`createBlock` leaves fields null, which is not always a sensible default.** A
`Dialog…` block with `startActivity` unset posts a notification and pauses the
fiber until someone taps it. The file is valid; the flow just hangs. This is the
class of bug `lintFlow` exists for.

**A desync is reported nowhere near its cause.** See §4.

**Strings escape `{`.** It opens an interpolation hole, so an unescaped one turns
a literal into a template — and the corpus is full of HTML and JavaScript.
Interpolation holes can also contain nested strings, whose braces are text.

**Real expression trees are deep.** The corpus has trees 139 levels deep; a
render limit below that silently truncates a field to a marker the user can then
save over the original.

**Non-ASCII identifiers exist.** Variables named in Korean round-trip fine and
must lex.

---

## 8. House rules

- Never hand-edit `src/data/*.json` or `docs/STATS.md` / `docs/BLOCKS.md`.
- Never commit private/community `.flo` files or `public/fonts/AutomateIcons.ttf`.
  The curated examples in `Sample AI generated flows/` are the sole flow-file
  exception and need matching descriptions and setup notes.
- Quote no derived number in prose. Link to [STATS.md](STATS.md).
