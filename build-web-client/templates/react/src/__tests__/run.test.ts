// Running an entry (generic: the entry and operation here are made up).
import { describe, expect, it } from 'vitest';
import type { Entry, Key, Operation } from '../runtime/model';
import type { Form } from '../runtime/model';
import {
  applyResult, badBytes, buildInput, confirmText, emptyKeys, emptyState, fieldErrors, fromBase64, menuChoice, shownText,
  toBase64,
} from '../runtime/run';

const op: Operation = {
  operation: 'things.update', operation_id: 'things_update', method: 'PUT', path: '/things/{key}', kind: 'update',
  sign_on: false, session_header: false, cursor: true, version: true, response: ['message', 'name', 'rows', 'next_cursor'],
  params: [
    { in: 'path', name: 'key', request: 'kin', password: false, required: true, bytes: false, cobol: null },
    { in: 'body', name: 'thing_name', request: 'nm', password: false, required: false, bytes: false, cobol: null },
  ],
  response_bytes: [], next: 'elsewhere', next_when: [], not_available: [], confirm: null, key_from: null, job: null,
};
const entry: Entry = {
  name: 'update', kind: 'edit', operation: 'things.update', screen: 's', label: 'Update',
  params: [
    { in: 'path', name: 'key', request: 'kin', password: false, required: true, bytes: false, cobol: null, field: 'kin' },
    { in: 'body', name: 'thing_name', request: 'nm', password: false, required: false, bytes: false, cobol: null, field: 'nm' },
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

describe('what a response puts back (slice 2)', () => {
  it('shows the information line as returned, beside the message', () => {
    const lined = { ...op, response: [...op.response, 'info_message'] };
    const { state } = applyResult(entry, lined, emptyState(), { message: null, info_message: 'Shown above' });
    expect([state.message, state.info]).toEqual([null, 'Shown above']);
  });

  it('shows bytes as text, a NUL as a blank, and sends them back as they came unless edited', () => {
    const bytes = { ...op, response_bytes: ['name'] };
    const { state } = applyResult(entry, bytes, emptyState(), { name: toBase64('A\u0000\u0000') });
    expect(state.fields.nm).toBe('A  ');
    const body = (s: typeof state) => buildInput(entry, op, { ...s, fields: { ...s.fields, kin: 'K' } }, null).body;
    expect(body(state)!.thing_name).toBe('A\u0000\u0000');
    expect(body({ ...state, fields: { ...state.fields, nm: 'AB ' } })!.thing_name).toBe('AB ');
  });
});

describe('refusing what the call cannot send', () => {
  it('an empty route key is refused before any call', () => {
    expect(emptyKeys(entry, { ...emptyState(), fields: { kin: '  ' } })).toEqual({ kin: 'Required' });
    expect(emptyKeys(entry, { ...emptyState(), fields: { kin: 'K' } })).toEqual({});
  });
});

describe('a menu option', () => {
  const menu = {
    name: 'm', title: 'M', kind: 'menu', resource: null, sections: [], screens: [], entries: {}, default_entry: null,
    navigation: [{ label: 'A', option: '1', to: 'a', entry: null }, { label: 'B', option: '2', to: 'b', entry: 'e' }],
    unavailable: [{ option: '3', label: 'C' }],
  } as unknown as Form;
  const may = (f: string) => f !== 'b';
  it('opens the item it names', () => expect(menuChoice(menu, '01', may)).toEqual({ to: '/a', error: null }));
  it('says when the role may not open it', () =>
    expect(menuChoice(menu, '2', may)).toEqual({ to: null, error: 'Option 2 is not offered to you.' }));
  it('says when it is not available, with its label only', () =>
    expect(menuChoice(menu, '3', may)).toEqual({ to: null, error: 'Option 3 (C) is not available.' }));
  it('says when there is no such option', () =>
    expect(menuChoice(menu, '9', may)).toEqual({ to: null, error: 'There is no option 9.' }));
});

describe('values on the wire (R40)', () => {
  const bytesOp: Operation = { ...op, response: ['note', 'qty'], response_bytes: ['note'] };
  const bytesEntry: Entry = {
    ...entry,
    params: [
      { in: 'path', name: 'key', request: 'kin', password: false, required: true, bytes: false, cobol: null, field: 'kin' },
      { in: 'body', name: 'qty', request: 'q', password: false, required: false, bytes: false,
        cobol: { numeric: true, digits: 4, scale: 0, signed: false }, field: 'q' },
      { in: 'body', name: 'note', request: 'n', password: false, required: false, bytes: true, cobol: null, field: 'n' },
    ],
    fill: { note: ['n'], qty: ['q'] }, rows: null,
  };

  it('sends a number as the text typed (leading zeros, empty, not a number) and bytes as base64', () => {
    for (const typed of ['0012', '', 'abc']) {
      const state = { ...emptyState(), fields: { kin: 'K1', q: typed, n: '\u0001A\u00ffB' } };
      expect(buildInput(bytesEntry, bytesOp, state, null).body).toEqual({ qty: typed, note: btoa('\u0001A\u00ffB') });
    }
  });

  it('decodes a bytes response field and keeps a number as returned', () => {
    const { state } = applyResult(bytesEntry, bytesOp, emptyState(), { note: btoa('\u0001A\u00ffB'), qty: '0012' });
    expect(state.fields).toEqual({ n: '\u0001A\u00ffB', q: '0012' });
  });

  it('round-trips bytes and refuses a character of more than one byte on the form', () => {
    expect(fromBase64(toBase64('\u0000\u00e9z'))).toBe('\u0000\u00e9z');
    expect(badBytes(bytesEntry, { ...emptyState(), fields: { n: 'caf\u00e9' } })).toEqual({});
    expect(badBytes(bytesEntry, { ...emptyState(), fields: { n: 'snow \u2603' } })).toEqual({
      n: 'Only characters of one byte (latin-1)' });
  });
});

describe("the program's confirmation (D3)", () => {
  const asking: Operation = { ...op, confirm: { message: 'm1', text: 'Print the {KIND} report?' } };
  const choosing: Entry = { ...entry, confirm_values: [{ placeholder: 'KIND', cases: [
    { when: { field: 'a', test: 'filled' }, literal: 'Alpha' },
    { when: { field: 'b', test: 'equals', value: 'Y' }, literal: 'Beta' }] }] };

  it('names what was typed: the first case that holds', () => {
    expect(confirmText(choosing, asking, { a: 'x', b: 'Y' })).toBe('Print the Alpha report?');
    expect(confirmText(choosing, asking, { a: ' ', b: 'Y' })).toBe('Print the Beta report?');
  });
  it('shows no text it cannot fill', () => {
    expect(confirmText(choosing, asking, { a: '', b: 'N' })).toBeNull();
    expect(confirmText(entry, asking, {})).toBeNull();
    expect(confirmText(entry, { ...op, confirm: { message: null, text: 'Save?' } }, {})).toBe('Save?');
    expect(confirmText(entry, op, {})).toBeNull();
  });
});

describe('a program text that names a terminal key (P23)', () => {
  const key = (aid: string, label: string): Key => ({ aid, label, does: 'submit', target: null, then: null });
  const keys = [key('ENTER', 'Continue'), key('PF5', 'Store'), key('PF13', 'Drop')];

  it("shows the key as the label of the button bound to it on the form", () => {
    expect(shownText('Press PF5 key to store your changes ...', keys)).toBe("Press 'Store' to store your changes ...");
    expect(shownText('Checked.Press F5 to store', keys)).toBe("Checked.Press 'Store' to store");
    expect(shownText('PF13=drop it', keys)).toBe("'Drop'=drop it");
  });

  it('keeps a key no button of the form is bound to, and text that names no key, as written', () => {
    expect(shownText('Press PF7 to go on', keys)).toBe('Press PF7 to go on');
    expect(shownText('Record F5X1 or PF55 or OFF5 kept', keys)).toBe('Record F5X1 or PF55 or OFF5 kept');
    expect(shownText('Press ENTER to go on', keys)).toBe('Press ENTER to go on');
  });
});
