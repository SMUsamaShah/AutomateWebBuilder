import { describe, expect, it } from 'vitest';
import { catalog, createBlock, emptyModel, fromModel, toModel } from '../src/flo/model';
import { fieldKind } from '../src/flo/blocks';
import { parseExpression } from '../src/flo/exprparse';
import { renderExpression } from '../src/flo/expr';

const fields = [
  ['BluetoothDeviceScan', 'filters', '[]'],
  ['DialogWeb', 'alias', '"test-key"'],
  ['InspectLayout', 'strict', '1'],
  ['Interact', 'strict', '1'],
] as const;

describe('Automate 1.54 arguments', () => {
  it.each(fields)('%s.%s survives a new-format save and respects older formats', (name, field, source) => {
    const type = Object.values(catalog).find(entry => entry.name === name)!.id;
    expect(fieldKind(type, field)).toBe('expression');
    const model = emptyModel();
    const block = createBlock(model, type, 0, 6);
    block.raw[field] = parseExpression(source);

    model.version = 115;
    const bytes = fromModel(model);
    const loaded = toModel(bytes);
    expect(renderExpression(loaded.blocks.find(b => b.id === block.id)!.raw[field])).toBe(source);
    expect(Buffer.from(fromModel(loaded))).toEqual(Buffer.from(bytes));

    model.version = 114;
    const old = toModel(fromModel(model));
    expect(old.blocks.find(b => b.id === block.id)!.raw[field]).toBeUndefined();
    expect(old.version).toBe(114);
  });
});
