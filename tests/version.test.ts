/**
 * Files newer than this build's rules.
 *
 * Automate raises the format version when a release changes what a block
 * writes, and most releases touch a handful of block types. A file from a newer
 * release is therefore usually built entirely from parts this build already
 * knows, and refusing it on the version number alone locks people out of files
 * this code can read perfectly well.
 *
 * The test for "can read it" is the same one the whole project rests on: read
 * the file, write it back, and compare the bytes. A field this build knows
 * nothing about leaves bytes unread and throws the stream out of step, so the
 * copy cannot match.
 */

import { describe, expect, it } from 'vitest';
import { fromModel, toModel } from '../src/flo/model';
import { CURRENT_VERSION } from '../src/flo/codec';
import { buildFlow } from '../examples/app-usage-today';

const original = fromModel(buildFlow());

/** A version past this build's rules, whatever they are today. */
const AHEAD = CURRENT_VERSION + 2;

/** The same bytes, relabelled — what a newer Automate writes for such a flow. */
function atVersion(v: number): Uint8Array {
  const copy = new Uint8Array(original);
  new DataView(copy.buffer, copy.byteOffset).setUint16(4, v);
  return copy;
}

describe('a file newer than this build', () => {
  it('opens when everything in it is understood', () => {
    const model = toModel(atVersion(AHEAD));
    expect(model.blocks.length).toBe(buildFlow().blocks.length);
    expect(model.aheadOfBuild).toEqual({ version: AHEAD, known: CURRENT_VERSION });
  });

  it('saves back at its own version, not downgraded to ours', () => {
    // Writing our version into a file the phone made at a newer one is a silent
    // downgrade, and the phone would then read it under the wrong rules.
    const out = fromModel(toModel(atVersion(AHEAD)));
    expect(new DataView(out.buffer, out.byteOffset).getUint16(4)).toBe(AHEAD);
    expect(Buffer.compare(Buffer.from(out), Buffer.from(atVersion(AHEAD)))).toBe(0);
  });

  it('is refused when it carries something this build cannot account for', () => {
    const extra = new Uint8Array(original.length + 1);
    extra.set(atVersion(AHEAD));
    expect(() => toModel(extra)).toThrow(new RegExp(`format v${AHEAD}`));
    expect(() => toModel(extra)).toThrow(/regenerat/i);
  });

  it('names the version in the failure, so the cause is not a guess', () => {
    const extra = new Uint8Array(original.length + 1);
    extra.set(atVersion(AHEAD));
    let message = '';
    try {
      toModel(extra);
    } catch (err) {
      message = (err as Error).message;
    }
    expect(message).toContain(`v${AHEAD}`);
    expect(message).toContain(`v${CURRENT_VERSION}`);
    expect(message).toContain('INTERNALS.md');
  });

  it('says nothing about versions for a file this build knows', () => {
    const model = toModel(original);
    expect(model.version).toBe(CURRENT_VERSION);
    expect(model.aheadOfBuild).toBeUndefined();
  });

  it('still rejects a file that is not a flow at all', () => {
    const junk = new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8]);
    expect(() => toModel(junk)).toThrow(/bad magic/);
  });
});
