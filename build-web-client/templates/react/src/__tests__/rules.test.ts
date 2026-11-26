// The validators of every rule kind, with the rule's message (generic: the rules here are made up).
import { describe, expect, it } from 'vitest';
import {
  applies, checkRule, date, decimal, length, numeric, oneOf, pattern, range, required, ruleValue, rulesFor, serverOnly,
  validate, type Cond, type Rule, type Test,
} from '../runtime/rules';

const rule = (test: Test, extra: Partial<Rule> = {}): Rule => ({
  field: 'f', screen: null, kind: 'k', origin: 'program', operations: [], chain: null, message: 'the message', test, ...extra,
});

describe('rule kinds', () => {
  const cases: [string, Test, string[], string[]][] = [
    ['required', required(), ['', '   '], ['a']],
    ['numeric', numeric(), ['', 'a1', '1.5', '-1'], ['0', '42']],
    ['numeric allow_blank', numeric(true), ['x'], ['', '7']],
    // the program's class test on a 4-position field as typed: a shorter number is padded with spaces, no number
    ['numeric size', numeric(false, 4), ['24', ' 024', '0024 ', '', 'x024'], ['0024', '2024']],
    ['length', length(3, 2), ['abcd', 'a'], ['ab', 'abc']],
    ['decimal', decimal(5, 2), ['1234', '1.234', 'x', '.', '-1.5', '1,000', '$1'], ['123.45', '0', '.5', ' 1.5 ']],
    ['decimal signed', decimal(5, 2, false, true), ['- 1', '1-', '+-1'], ['-1.5', '+123.45']],
    ['decimal numval signed', decimal(5, 2, false, true, 'numval'), ['1CR', '$1', '-1-'], [' - 1.5 ', '1.5-', '+1']],
    ['decimal numval-c signed', decimal(12, 2, false, true, 'numval-c'),
      ['12,34x.5', '$-1', '-1-', '1.234', '12345678901', 'CR'],
      ['-$1,000.50', '$ 1,234.56 CR', '1,500.00-', ' + 1,500.00', '1db', '.5', '9999999999.99']],
    ['decimal numval-c unsigned', decimal(12, 2, false, false, 'numval-c'), ['-1', '1CR'], ['$1,000.50']],
    // P9: the program's currency sign and decimal point (SPECIAL-NAMES): with DECIMAL-POINT IS COMMA the point
    // separates the thousands, and only in the whole part
    ['decimal numval-c comma point', decimal(12, 2, false, false, 'numval-c', 'EUR', ','),
      ['1,234.56', '$1', '1.234,5.6', '1,23.4', '1,234'], ['1.234,56', 'EUR 1.234,56', '1234,5', ',5']],
    ['decimal comma point', decimal(5, 2, false, true, null, '$', ','), ['1.5', '1.234,5'], ['-1,5', '123,45']],
    ['date', date('YYYY-MM-DD'), ['2024-02-30', '2024/01/01', 'x'], ['2024-02-29']],
    ['date CCYYMMDD', date('CCYYMMDD'), ['20230229'], ['20240229']],
    ['date MM/DD/YY', date('MM/DD/YY'), ['13/01/24'], ['12/31/24']],
    ['in', oneOf(['A', 'B']), ['C', ''], ['A', 'B ']],
    ['in allow_blank', oneOf(['A'], true), ['C'], ['', 'A']],
    ['range', range(1, 6), ['0', '7', 'x', ''], ['1', '6', '03']],
    ['pattern', pattern('[A-Z]{2}\\d'), ['ab1', 'AB12'], ['AB1']],
    ['custom', serverOnly(), [], ['', 'anything']],
  ];
  for (const [name, test, bad, good] of cases) {
    it(`${name} gives its message on a refused value and none on an accepted one`, () => {
      for (const v of bad) expect(checkRule(rule(test), v), `${name} ${JSON.stringify(v)}`).toBe('the message');
      for (const v of good) expect(checkRule(rule(test), v), `${name} ${JSON.stringify(v)}`).toBeNull();
    });
  }
});

describe('a date the program checks itself', () => {
  const messages = { day_31: 'no 31st', february_30: 'no Feb 30', february_29: 'not leap' };
  const d = rule(date('YYYYMMDD', false, messages), { message: 'the date service refuses it' });
  it('gives the program message of each failure kind it names, else the rule message', () => {
    expect(checkRule(d, '20240631')).toBe('no 31st');
    expect(checkRule(d, '20240230')).toBe('no Feb 30');
    expect(checkRule(d, '20230229')).toBe('not leap');
    expect(checkRule(d, '19000229')).toBe('not leap');
    expect(checkRule(d, '20240229')).toBeNull();
    expect(checkRule(d, '20240001')).toBe('the date service refuses it');
    expect(checkRule(rule(date('YYYYMMDD')), '20240631')).toBe('the message');
  });
  it('checks a date typed apart from its parts, a short part as its number', () => {
    const parts = rule(date('YYYYMMDD', false, messages), { field: 'y', parts: ['y', 'm', 'd'], params: { format: 'YYYYMMDD' } });
    const fields = (y: string, m: string, dd: string) => ({ fields: { y, m, d: dd }, rows: {} });
    const all = new Set(['y', 'm', 'd']);
    expect(validate([parts], fields('2024', '2', '30'), all, 0)).toEqual({ y: 'no Feb 30' });
    expect(validate([parts], fields('2024', '2', '9'), all, 0)).toEqual({});
    expect(ruleValue(parts, { y: '2024', m: '2', d: '9' })).toBe('20240209');
  });
});

describe('when rules run (R13)', () => {
  const map = rule(length(2), { origin: 'map', operations: null, message: 'map' });
  const always = rule(required(), { message: 'always' });
  const onX = rule(required(), { operations: ['r.x'], message: 'x' });
  const elsewhere = rule(required(), { screen: 'other', message: 'elsewhere' });
  const all = [map, always, onX, elsewhere];

  it('a program rule runs before the operations it lists only', () => {
    expect(rulesFor(all, { screen: 's', operation: 'r.x' })).toEqual([map, always, onX]);
    expect(rulesFor(all, { screen: 's', operation: 'r.y' })).toEqual([map, always]);
    expect(rulesFor(all, { screen: 's', operation: null })).toEqual([map, always]);
  });
  it('while typing, the rules of the screen operations run', () => {
    expect(rulesFor(all, { screen: 's', screenOperations: ['r.x'] })).toEqual([map, always, onX]);
    expect(rulesFor(all, { screen: 's', screenOperations: [] })).toEqual([map, always]);
  });
  it('a rule of another screen does not run', () => {
    expect(rulesFor(all, { screen: 'other', operation: 'r.y' })).toContain(elsewhere);
  });
});

describe('validate', () => {
  const values = (fields: Record<string, string>, rows: Record<string, Record<string, string>> = {}) => ({ fields, rows });

  it('gives the first failing rule of each field', () => {
    const rules = [rule(required(), { message: 'empty' }), rule(numeric(), { message: 'digits' })];
    expect(validate(rules, values({ f: '' }), new Set(['f']), 0)).toEqual({ f: 'empty' });
    expect(validate(rules, values({ f: 'a' }), new Set(['f']), 0)).toEqual({ f: 'digits' });
  });
  it('shows only the first failure of a first-failure chain', () => {
    const rules = [
      rule(required(), { field: 'a', chain: 'p', message: 'a empty' }),
      rule(required(), { field: 'b', chain: 'p', message: 'b empty' }),
      rule(required(), { field: 'c', message: 'c empty' }),
    ];
    expect(validate(rules, values({}), new Set(['a', 'b', 'c']), 0)).toEqual({ a: 'a empty', c: 'c empty' });
  });
  it('checks each row of a list column and skips fields not typed on the screen', () => {
    const rules = [rule(oneOf(['U'], true), { field: 'pick', message: 'bad' }), rule(required(), { field: 'gone' })];
    expect(validate(rules, values({}, { pick: { 0: '', 1: 'X' } }), new Set(['pick']), 2)).toEqual({ 'pick.1': 'bad' });
  });
});

describe('a rule that runs only when other inputs hold something (P14)', () => {
  const when = [{ field: 'kind', test: 'filled' }, { field: 'other', test: 'blank' }, { field: 'pick', test: 'equals', value: 'C' }] as Cond[];
  const r = rule(required(), { field: 'f', when, message: 'f is needed' } as Partial<Rule>);
  const values = (fields: Record<string, string>) => ({ fields, rows: {} });
  const all = new Set(['f', 'kind', 'other', 'pick']);

  it('runs when every condition holds, and not otherwise', () => {
    expect(applies(r, { kind: 'x', other: ' ', pick: 'C ' })).toBe(true);
    expect(applies(r, { kind: '', other: '', pick: 'C' })).toBe(false);
    expect(applies(r, { kind: 'x', other: 'y', pick: 'C' })).toBe(false);
    expect(applies(r, { kind: 'x', other: '', pick: ' C' })).toBe(false);
    expect(applies(rule(required()), {})).toBe(true);
    expect(validate([r], values({ f: '', kind: 'x', other: '', pick: 'C' }), all, 0)).toEqual({ f: 'f is needed' });
    expect(validate([r], values({ f: '', kind: '', other: '', pick: 'C' }), all, 0)).toEqual({});
  });
  it('a rule left out by its condition does not stop its chain', () => {
    const skipped = rule(required(), { field: 'a', chain: 'p', when: [{ field: 'kind', test: 'filled' }] as Cond[], message: 'a' } as Partial<Rule>);
    const next = rule(required(), { field: 'b', chain: 'p', message: 'b' });
    expect(validate([skipped, next], values({ kind: '' }), new Set(['a', 'b', 'kind']), 0)).toEqual({ b: 'b' });
  });
});

describe("the program's notation (P9)", () => {
  it('a decimal rule with a comma decimal point accepts 1.234,56', () => {
    const r = rule(decimal(12, 2, false, false, 'numval-c', '$', ','));
    expect(checkRule(r, '1.234,56')).toBeNull();
    expect(checkRule(r, '$1.234,56')).toBeNull();
    expect(checkRule(r, '1,234.56')).toBe('the message');        // the other notation's point is no point here
    expect(checkRule(r, '1.234,5.6')).toBe('the message');       // no grouping separator after the point
  });
});
