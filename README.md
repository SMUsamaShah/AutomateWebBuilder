# Automate Web Builder

![screenshot.png](screenshot.png)

Automate Web Builder is a browser-based editor for [LlamaLab Automate](https://llamalab.com/automate/) `.flo` files. Open a flow, inspect or edit it on a desktop-sized canvas, and save it again. Automate can open the saved file normally.

The editor is useful when building a flow on a phone is easy but editing one is awkward: blocks are small and expression fields are narrow. It draws the same flowchart on a larger screen and can also represent the flow as JSON for AI-assisted editing.

> This is an independent project, not an official LlamaLab product. It reads and writes Automate's `.flo` format; it does not execute flows.

**Try it online: [xosh.org/AutomateWebBuilder](https://xosh.org/AutomateWebBuilder/)** — nothing to install. Files are read and written in your browser; nothing is uploaded.

## What it does

- **Reads and writes `.flo` files.** The codec is generated from Automate's own read/write methods and follows the rules for each format version, including files produced by older Automate releases.
- **Understands every block type.** Blocks retain Automate's title, summary, icon, and documentation link. Search them or browse them by category.
- **Renders the flowchart.** The grid, block shapes, connection routes, and connector colours match the app: IN, OK, YES, NO, FAIL, DO, and NEW.
- **Edits expressions.** Fields show real Automate expression source, for example `"Do you want to run BigOS " ++ versionbigos ++ " Setup?"`. The parser writes the text back into the flow while preserving lists, maps, and operator trees.
- **Exchanges JSON.** Export a flow for an AI agent to read or rewrite, then import the result.
- **Resizes the workspace.** Drag a divider to resize a panel; double-click it to restore the default width. The editor remembers panel sizes.

## Round-trip safety

A `.flo` file that is opened and saved without edits must be byte-for-byte identical to the original. The test suite calls this a **round trip**.

This does not mean edited files remain byte-identical: changing a block necessarily changes bytes. It does mean that fields the editor did not change are written back exactly as they arrived.

That guarantee matters because the format contains hundreds of optional fields, each present only for particular format-version ranges. If the reader gets one field wrong, saving can silently drop it or damage the file. A byte-for-byte comparison exposes that kind of loss even when the editor screen looks fine.

The tests run two checks against real flows:

- Open and save without edits; the bytes must match exactly.
- Change one thing; only that thing may differ. Every other block must retain its type, position, arguments, and connections.

For example, moving a block changes its coordinates, while the editor writes the rest of the file—including fields it has no screen for—back exactly as it arrived.

## Where the format data comes from

The format data comes from `com.llamalab.automate` 1.54.0-play. A decompiler produced
the app's Java source. The `w0` and `S` methods read and write each block. A script
reads those methods and writes the format data. Nobody typed the format data by
hand.

The tests also run against a set of real community flows. These flows cover most
format versions that Automate has used. Every one is byte-identical after a round
trip, through the codec and through the editor.

Run this command to test your own flows:

```bash
FLO_FIXTURES=/path/to/your/flows npm test
```

## Getting started

You can run this project in three ways. The first way needs the least work.

### 1. One HTML file

Build `automate-web-builder.html`, or download it from a release. Then open it in a
browser. The file holds the whole editor. It needs no server, no Node and no
network. It works from a disk or a USB stick.

```bash
npm run build:single     # writes dist/automate-web-builder.html
```

Every release has this file attached, so you can download it without a clone of the
repository.

### 2. A static site

Run `npm run build`. It writes plain HTML, JavaScript and CSS into `dist/`. Put that
folder on GitHub Pages, on Netlify, or on any web server. There is no server
program.

This project publishes its own site that way. `.github/workflows/pages.yml` runs on
each push. It checks the types, runs the tests and builds both editions. A push to
the default branch then deploys to GitHub Pages. A push to any other branch, and
every pull request, stops after the checks.

`.github/workflows/ci.yml` runs the same checks and keeps the result as a workflow
artifact. Push a `v*` tag, and `.github/workflows/release.yml` publishes a GitHub
release. That release holds the single HTML file and a zip of the static site.

### 3. Development

```bash
npm install
npm run dev
```

Node is a build tool only. It compiles the TypeScript and bundles the app. The
editor itself does not need Node. It never uploads a flow. The browser reads and
writes every file.

### Block icons

The block icons come from LlamaLab's icon font. This project does not include that
font. Without it, the editor draws the first letters of each block name. The rest of
the editor behaves the same.

Use your own copy of the APK to get the real icons:

```bash
node scripts/extract-apk-assets.mjs path/to/automate.apk
npm run dev          # or npm run build:single, which embeds the font
```

The editor checks at run time whether the font loaded. The icon characters sit in a
private area of Unicode. Without the font, they draw as blank space.

## Use the editor

Drag a block from the list on the left onto the canvas. Click a block to select
it. The panel on the right shows its arguments.

To connect two blocks, do one of these:

- Press an output port (OK, YES, NO, FAIL, DO or NEW) and drag to the target
  block. Drop anywhere on that block, or a little outside it. You do not need to
  hit its IN dot.
- Click an output port. It grows a ring. Then click the target block.

A drop that lands too far from a block does not throw the gesture away. The port
keeps its ring, so you can click the target to finish.

To remove a connection, click the output port that it leaves from. To cancel a
port that waits for a target, click that port again, or click the empty canvas.

Drag the canvas to pan it. Use the wheel to zoom. The ⤢ button fits the whole
flow on the screen.

## Edit a flow with an AI agent

Give the agent [docs/LLM-GUIDE.md](docs/LLM-GUIDE.md). With that guide, an agent can
add blocks, move connections and change expressions. The guide is complete on its
own, so the agent does not need to read the source. `tests/guide.test.ts` runs every
example in the guide. An example that stops working fails a test.

[examples/](examples/) builds whole flows from nothing with the same API.
`examples/app-usage-today.ts` writes a flow that asks an Android TV over ADB how long
an app ran today. It also shows how the `Subroutine` block makes a function that you
can reuse.

[Sample AI generated flows](Sample%20AI%20generated%20flows/) contains importable
Pixel Watch battery popup reminders and a bedtime inactivity screen lock. Each
has a ready-to-paste description and setup notes.

**Flow descriptions are separate from `.flo` files.** Downloading/importing a
bare file does not carry its description. Paste the supplied description into
Automate's flow Properties, or supply it as Android share/import text. See
[flow descriptions](docs/FLOW-DESCRIPTIONS.md) for the exact metadata fields and
why adding a description property to the binary model does not work.

[docs/BLOCKS.md](docs/BLOCKS.md) lists every block type. You can also search from the
command line:

```bash
npm run blocks -- wifi           # find a block by what it does
npm run blocks -- --id 1046      # show its ports and arguments
```

Read an existing flow first:

```bash
npm run explain -- path/to/flow.flo          # what it does, step by step
npm run explain -- path/to/flow.flo --json   # the same, as JSON
npm run lint -- path/to/flow.flo             # what can fail on a device
```

## Faults that only show on the device

A `.flo` file can be correct and still fail on the phone. Two faults from this
project did that. A dialog with no "Show window" flag showed a notification instead
of a window, and the flow stopped. An argument that Automate checks at run time was
empty, so the block failed the moment it ran. Both files parsed, passed validation
and round-tripped byte for byte.

The editor now reports these faults while you work. It shows a count in the tool bar,
a dot on the block, and the reason under the field. `npm run lint` reports the same
from the command line.

The rules come from two separate sources. The first source is Automate's own run-time
checks, which a script reads from the decompiled app. The second source is a set of
community flows by several hundred authors. Each report carries its own evidence:

```
error   #7 App kill: packageName is required — the app throws
        RequiredArgumentNullException, and all 464 real blocks of this type set it
warning #4 Dialog choice?: startActivity is unset, but 2328 of 2333 real blocks
        of this type set it
```

The linter reports no errors on the flows in the test set. Those flows work, so any
report on them would be a false alarm.

Build your own set of flows and check this project against it:

```bash
# Largest flows first. The limit per author stops one person from changing the
# counts too much.
npx tsx tools/fetch-community.ts corpus --max 900 --min-statements 30
npm run audit -- corpus
npx tsx tools/mine-conventions.ts corpus > src/data/conventions.json
```

`npm test` and `npm run audit` do different jobs. The test suite needs flows that it
can pass. The audit takes flows from other people, and it lists the files that this
project cannot read.

When a file fails, the error names the block where the reader lost its place. Parsing
stops at the first block whose statement id and grid position cannot be real. The
error then lists the objects that the reader read before that block. This error found
three broken block layouts. Each one had damaged every flow that used it.

## The JSON form

**Export JSON** writes the flow as a flat document:

```json
{
  "format": "automate-web-builder/flow@1",
  "version": 112,
  "blocks": [
    {
      "id": "71",
      "type": "Delay",
      "typeId": 1046,
      "title": "Delay",
      "x": -35, "y": 51,
      "args": { "duration": "3" },
      "next": { "onComplete": "2" }
    }
  ]
}
```

Ask an agent to change it. Then use **Import JSON** and save the flow as `.flo`.

Import loses some detail on purpose. Blocks, positions, connections and simple
argument values survive. An argument that was a complex expression tree comes back as
a text value. For real edits, use the model API from the guide above, not the JSON
form. A round trip through `.flo` never loses anything.

## How it works

```
tools/generate_schema.py      APK sources  -> src/data/schema.json + catalog.json
tools/generate_exprtable.py   APK sources  -> src/data/exprtable.json

src/flo/binary.ts   varints, modified UTF-8
src/flo/codec.ts    .flo reader and writer, driven by schema.json
src/flo/model.ts    object graph <-> blocks and connections
src/flo/expr.ts     expression tree -> Automate expression source
src/flo/blocks.ts   ports, categories, block captions
src/flo/lint.ts     what can fail on a device
src/flo/json.ts     the JSON form
src/ui/             the React editor

tools/explain-flow.ts   npm run explain, what a flow does
tools/diff_schema.py    what changed between two Automate releases
docs/LLM-GUIDE.md       give this to an AI agent instead of the source
docs/INTERNALS.md       how to change this project
examples/               flows built from nothing with the model API
```

The APK is not in this repository. It belongs to LlamaLab. You do not need it.
`src/data/*.json` holds the format data, this repository carries those files, and the
library reads them. To use this project, or to build a flow with it, you never need
the APK.

You need the APK only to support a newer Automate release. Then decompile it with
[jadx](https://github.com/skylot/jadx) and point the scripts at the output.
`tools/diff_schema.py` shows what the release changed.
[docs/INTERNALS.md](docs/INTERNALS.md) has the full procedure.

### The `.flo` format

```
"LAFl"                 magic
u16                    format version
zig-zag varint         next free statement id
uvarint                statement count
statements[]           object graph, depth first
```

The format version is not the app version. It is one `u16` at byte 4 of the file,
and it counts changes to the file layout only. Automate raises it when a block
starts to save a new field. See [STATS.md](docs/STATS.md) for the generated format
figures.

### Files from a newer Automate

Such a file is not refused on its version number. Most releases change a few
block types and leave the rest alone, so a newer file often holds nothing new.

The editor reads the file, writes it back, and compares the two. Equal bytes mean
every field was accounted for, and the file opens. A field this build does not
know would leave bytes unread and throw the stream out of step, so the copy could
not match. Then the editor refuses the file and names the version, because saving
it would lose whatever it did not understand.

An object is a zig-zag varint type id and then that type's payload. A `0` means null.
A negative id points back to an object that the file already holds. This is how the
app stores a graph without recursion that never ends. Strings use Java modified
UTF-8. From v35 the string length is a varint.

Each type has a fixed field order. Rules for each format version control which fields
appear. This is why a script generates the schema. There are several hundred types,
and each one has its own history of versions.

## Expression fields

An expression field shows Automate expression source. The editor compiles your text
back into the flow when you confirm the field. To confirm, click away or press
Ctrl+Enter or Cmd+Enter. To go back to the old value, press Esc.

Three rules keep this safe:

- What you type does not reach the flow until you confirm it. A redraw cannot
  overwrite your text.
- The editor refuses text that it cannot parse. It shows the character offset and
  keeps the previous value.
- A reformat changes nothing. Spaces and line breaks between tokens carry no meaning,
  so you can lay a long value over several lines. If your new text means the same
  expression, the editor keeps the original value and the saved file does not change.

## Limits

- A few block types carry an Android `Parcel` payload. Tasker plug-ins and pinned
  shortcuts are the common ones. This project keeps the payload as it is, but you
  cannot edit it here.
- Edit a string that has `{expression}` holes, and the display flags for each hole
  reset. The rest of the value stays.
- There is no undo. Press Esc to go back on a field that you have not confirmed. For
  anything else, open the file again.

## Contributing

The most useful bug report has the `.flo` file that caused the fault. A file that
fails to load, or that does not round-trip, helps the most. Run
`FLO_FIXTURES=... npm test` first. A file that fails that test is the bug.

`npm test` does not open a browser, so it cannot test the canvas. `npm run test:ui`
does. It needs a build and a Chromium binary:

```bash
npm install --no-save playwright-core
npm run build
npm run test:ui          # set CHROME=/path/to/chromium if it cannot find one
```

To support a new Automate release, read [docs/INTERNALS.md](docs/INTERNALS.md). The
short version: run the generators again, read the schema diff, and check that the
round-trip tests still pass.

## Licence

The code is MIT. Automate, the `.flo` format and the icon font belong to LlamaLab.
