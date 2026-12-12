import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseFlo, writeFlo } from '../src/flo/codec';
import { fromModel, toModel, validateModel } from '../src/flo/model';
import { lintFlow } from '../src/flo/lint';

const directory = join(__dirname, '..', 'Sample AI generated flows');
const samples = readdirSync(directory).filter(name => name.endsWith('.flo'));

describe('curated downloadable samples', () => {
  it.each(samples)('%s remains readable without losing fields or connections', name => {
    const original = new Uint8Array(readFileSync(join(directory, name)));
    expect(writeFlo(parseFlo(original))).toEqual(original);
    const model = toModel(original);
    expect(fromModel(model)).toEqual(original);
    expect(validateModel(model)).toEqual([]);
    expect(lintFlow(model)).toEqual([]);

    const reached = new Set<string>();
    const visit = (id: string) => {
      if (reached.has(id)) return;
      reached.add(id);
      for (const edge of model.connections) if (edge.from === id) visit(edge.to);
    };
    for (const block of model.blocks) {
      if (block.entry?.name === 'FlowBeginning') visit(block.id);
    }
    expect([...reached].sort()).toEqual(model.blocks.map(block => block.id).sort());
    for (let i = 0; i < model.blocks.length; i++) {
      for (let j = i + 1; j < model.blocks.length; j++) {
        const a = model.blocks[i], b = model.blocks[j];
        expect(Math.abs(a.x - b.x) >= 8 || Math.abs(a.y - b.y) >= 6,
          `${name}: native block footprints ${a.id}/${b.id} overlap`).toBe(true);
      }
    }
  });
});
