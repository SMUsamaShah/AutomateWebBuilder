# Flow descriptions and import metadata

The description shown on Automate's flow details screen is separate from the
`.flo` block graph. A bare `.flo` download/import therefore has a blank
description, even if its author supplied a description elsewhere.

## What goes where

| Text | Storage or import source |
| --- | --- |
| Flow description | Automate's flow database; Android `Intent.EXTRA_TEXT` on import |
| Flow title | `Intent.EXTRA_SUBJECT`, otherwise the imported filename |
| Entry-point label | Serialized `FlowBeginning.title` field |

The binary's header holds the format version, next statement ID and statement
count, followed by the block graph. It has no description field. `FlowModel`
therefore has no description setter. Adding an arbitrary property does not save
it; appending text produces a file this project's strict reader rejects.

## Include a description with a repository sample

Keep these together:

```text
Example.flo
Example.description.txt
```

Use plain text for the sidecar: explain what the flow does, required setup,
how to start or stop it, and material limits. Use the README for longer technical
notes. Avoid including personal device addresses or account identifiers.

To show that text in Automate after a normal download:

1. Import the `.flo` file.
2. Open the flow editor and its flow **Properties**.
3. Paste the sidecar text into **Description** and save.

The app does not discover a sidecar automatically. A README or sidecar is a
distribution convention, not an additional part of Automate's binary format.

## Android share/import with a description

An Android integration can deliver the description at import time through the
sharing intent. Use a readable content URI for the file and grant temporary
read access, for example:

```java
Intent intent = new Intent(Intent.ACTION_SEND)
    .setType("application/vnd.com.llamalab.automate.flow")
    .setPackage("com.llamalab.automate")
    .putExtra(Intent.EXTRA_STREAM, sharedContentUri)
    .putExtra(Intent.EXTRA_SUBJECT, "Example")
    .putExtra(Intent.EXTRA_TEXT, description)
    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
startActivity(intent);
```

`sharedContentUri` must come from a provider that makes the file available to
Automate. Passing only a filename or an inaccessible private path is insufficient.
The description travels in `EXTRA_TEXT`; it is not encoded in the file.

## Verification and limits

Verified against Automate 1.54.0-play's import/export implementation:

- `FlowExportActivity.onItemClick` puts the selected flow title and description
  in `android.intent.extra.SUBJECT` and `android.intent.extra.TEXT`.
- `FlowImportActivity` decodes the graph into the flow data column, derives a
  title from subject/filename, and separately copies `EXTRA_TEXT` into the
  description column.
- `FlowEditActivity` saves title, description and notification channel as flow
  properties separately from serialized block data.

This is implementation-derived format documentation, not an official format
specification. Do not redistribute the APK or its decompiled source.

The native **Content update** block explicitly refuses Automate's own provider,
so samples should not try to set their description by updating that provider.
Use Properties or an import/share intent rather than adding runtime metadata
workarounds to otherwise simple flows.
