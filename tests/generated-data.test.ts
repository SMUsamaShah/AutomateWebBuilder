/**
 * Invariants of the generated data.
 *
 * These exist because of what happened regenerating from Automate 1.53: the
 * decompiler renamed almost everything, the generators matched by name, and
 * the damage showed up far downstream. The catalog lost every block layout —
 * which reduced decisions to a single OK port and broke connection loading —
 * and the first test to notice was one about a guide example.
 *
 * Each check below is one line of defence at the point the data is produced,
 * so a generator that half-works fails here with the reason, not three files
 * away with a symptom.
 */

import { describe, expect, it } from 'vitest';
import { schema, CURRENT_VERSION, SOURCE_APP_VERSION } from '../src/flo/codec';
import { catalog } from '../src/flo/catalog';
import { outputPorts, hasInputPort } from '../src/flo/blocks';
import type { SchemaEntry } from '../src/flo/types';

const entries = Object.entries(schema) as Array<[string, SchemaEntry]>;
const blocks = Object.entries(catalog);

describe('generated schema', () => {
  it('understood every registered type', () => {
    // `manual` means the extractor gave up and no hand-written spec covered
    // it. Such a type has no field list, so any flow using it fails to load.
    const unparsed = entries.filter(([, r]) => r.kind === 'manual').map(([id]) => id);
    expect(unparsed).toEqual([]);
  });

  it('starts every block with the three positional fields', () => {
    // Their names in the app are obfuscated and move every release, so the
    // generator renames them. If that stops happening, model.ts reads
    // undefined for every block's id and position.
    //
    // Only blocks: ids above 1000 also cover fibers and background tasks,
    // which are not on the flowchart and carry no position. One task
    // (BluetoothScoTask) inherits its parent block's annotations and so lands
    // in the catalog without a layout; it has been there since 1.51.
    for (const [id, entry] of blocks) {
      if (!entry.layout) continue;
      const ops = schema[id]?.ops;
      if (!ops) continue;
      expect(ops.slice(0, 3).map((o) => o.f), `${id} ${entry.name}`).toEqual(['_id', '_x', '_y']);
    }
  });

  it('leaves no decompiler prefix in a field name', () => {
    // `f16218X` is jadx's numbering, not Automate's. It changes on every
    // decompile, so anything matching it would drift again next release.
    const leaked = entries.flatMap(([id, rec]) =>
      (rec.ops ?? []).filter((o) => /^f\d/.test(o.f)).map((o) => `${id}.${o.f}`),
    );
    expect(leaked).toEqual([]);
  });

  it('uses only the stable cast names', () => {
    // The app's own type names went from InterfaceC1504s0 to InterfaceC1700x0
    // between two releases. The codec asks which kind a field is, so the
    // generator records the kind.
    const casts = new Set(entries.flatMap(([, r]) => (r.ops ?? []).map((o) => o.cast)));
    casts.delete(undefined);
    expect([...casts].sort()).toEqual([
      'expression',
      'java.lang.Integer',
      'statement',
      'variable',
      'variable[]',
    ]);
  });

  it('never names two wire slots the same within one type', () => {
    // A version-gated pair legitimately repeats a name — same field, two
    // windows. Two slots that overlap in version would silently share storage.
    for (const [id, rec] of entries) {
      const windows = new Map<string, Array<[number, number]>>();
      for (const op of rec.ops ?? []) {
        const lo = op.min ?? 0;
        const hi = op.max ?? Number.MAX_SAFE_INTEGER;
        for (const [plo, phi] of windows.get(op.f) ?? []) {
          expect(
            lo > phi || hi < plo,
            `type ${id}: ${op.f} appears twice covering version ${Math.max(lo, plo)}`,
          ).toBe(true);
        }
        windows.set(op.f, [...(windows.get(op.f) ?? []), [lo, hi]]);
      }
    }
  });
});

describe('generated catalog', () => {
  it('gives every block a title and a layout', () => {
    // Both come from resource annotations. 1.53 writes them as symbolic
    // references where 1.51 inlined integers; reading only integers left the
    // layout undefined on all 420 blocks and the ports unusable.
    const untitled = blocks.filter(([, e]) => !e.title).map(([id]) => id);
    const unlaid = blocks.filter(([, e]) => !e.layout).map(([id, e]) => `${id} ${e.name}`);
    expect(untitled).toEqual([]);
    // One internal statement has no block layout of its own; anything more
    // than that means the annotation reading has broken again.
    expect(unlaid.length).toBeLessThanOrEqual(1);
  });

  it('places every port on a side of the block', () => {
    const loose = blocks.flatMap(([id, e]) =>
      (e.ports ?? []).filter((p) => !p.conn).map((p) => `${id}.${p.field}`),
    );
    expect(loose).toEqual([]);
  });

  it('still distinguishes a decision from an action', () => {
    // The symptom when layouts go missing: every decision collapses to one
    // OK port, so YES/NO connections cannot be drawn or loaded.
    const decision = outputPorts(1052).map((p) => p.label); // Dialog choice?
    const action = outputPorts(1046).map((p) => p.label); // Delay
    expect(decision).toEqual(['YES', 'NO']);
    expect(action).toEqual(['OK']);
    expect(hasInputPort(1046)).toBe(true);
    expect(hasInputPort(1072)).toBe(false); // Flow beginning
  });
});

describe('format version', () => {
  it('comes from the APK, not from a hand edit', () => {
    expect(CURRENT_VERSION).toBeGreaterThanOrEqual(114);
    expect(SOURCE_APP_VERSION).toMatch(/^\d+\.\d+/);
  });

  it('is at least as new as the newest field gate', () => {
    // A gate above the accepted version would mean fields this build knows
    // about can never be read, which says the version was read wrong.
    const newest = Math.max(
      0,
      ...entries.flatMap(([, r]) => (r.ops ?? []).map((o) => o.min ?? 0)),
    );
    expect(CURRENT_VERSION).toBeGreaterThanOrEqual(newest);
  });
});
