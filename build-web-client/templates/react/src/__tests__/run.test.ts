// Running an entry (generic: the entry and operation here are made up).
import { describe, expect, it } from 'vitest';
import type { Entry, Operation } from '../runtime/model';
import { applyResult, buildInput, emptyState, fieldErrors } from '../runtime/run';

const op: Operation = {
  operation: 'things.update', operation_id: 'things_update', method: 'PUT', path: '/things/{key}', kind: 'update',
  sign_on: false, session_header: false, cursor: true, version: true, response: ['message', 'name', 'rows', 'next_cursor'],
  params: [
    { in: 'path', name: 'key', request: 'kin', password: false },
    { in: 'body', name: 'thing_name', request: 'nm', password: false },
  ],
  next: 'elsewhere', next_when: [], not_available: [],
};
const entry: Entry = {
  name: 'update', kind: 'edit', operation: 'things.update', screen: 's', label: 'Update',
  params: [
    { in: 'path', name: 'key', request: 'kin', password: false, field: 'kin' },
    { in: 'body', name: 'thing_name', request: 'nm', password: false, field: 'nm' },
  ],
  fill: { name: ['nm', 'nm2'] }, rows: { list: 'rows', columns: { name: 'col' } }, message: true, notes: [],
};

describe('an entry run', () => {
  it('takes each API input from its form field, the cursor and the version token', () => {
    const state = { ...emptyState(), fields: { kin: 'K1', nm: 'Ann' }, version: 'v1' };
    expect(buildInput(entry, op, state, 'c1')).toEqual({
      path: { key: 'K1' }, query: { cursor: 'c1' }, body: { thing_name: 'Ann', version: 'v1' },
    });
  });

  it('puts the response back: fields, rows, message as returned, cursors, and the static next', () => {
    const { state, next } = applyResult(entry, op, emptyState(), {
      message: 'Done ...', name: 'Bob', rows: [{ name: 'x' }], next_cursor: 'n2',
    });
    expect(state.fields).toEqual({ nm: 'Bob', nm2: 'Bob' });
    expect(state.rows).toEqual([{ col: 'x' }]);
    expect(state.message).toBe('Done ...');
    expect(state.cursor).toEqual({ next: 'n2', previous: null });
    expect(next).toBe('elsewhere');
  });

  it('a conditional next is the response one (null: stays)', () => {
    const cond = { ...op, response: [...op.response, 'next'] };
    expect(applyResult(entry, cond, emptyState(), { next: 'there' }).next).toBe('there');
    expect(applyResult(entry, cond, emptyState(), { next: null }).next).toBeNull();
  });

  it('places field messages of a refusal next to their fields', () => {
    expect(fieldErrors(entry, { thing_name: 'too long', other: 'bad' })).toEqual({
      placed: { nm: 'too long' }, rest: ['other: bad'],
    });
  });
});
