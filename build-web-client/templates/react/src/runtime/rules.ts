// The data-entry validators (design/screens.json rules): one check per rule kind, which rules run when (a program
// rule runs only before the operations it lists, R13), and the form's first-failure chains.
/** true: accepted; false: refused with the rule's message; a text: refused with that message (a date rule's
 * failure kind, the program's own words for it). */
export type Test = (value: string) => boolean | string;

/** A condition on an input of the form (P14, the shape of D3's `when`): `filled` not blank, `blank` spaces or
 * nothing, `equals` holds `value` (trailing spaces aside, as COBOL compares a field with a shorter literal). */
export type Cond = { field: string; test: 'filled' | 'blank' | 'equals'; value?: string };

export function holds(c: Cond, fields: Record<string, string>): boolean {
  const v = fields[c.field] ?? '';
  if (c.test === 'filled') return v.trim() !== '';
  if (c.test === 'blank') return v.trim() === '';
  return v.replace(/ +$/, '') === (c.value ?? '').replace(/ +$/, '');
}

export type Rule = {
  field: string;
  screen: string | null;
  kind: string;
  origin: 'map' | 'program';
  operations: string[] | null;
  chain: string | null;
  /** the design's ids of the rule (a list filter names the rules that check it by id) */
  ids?: string[];
  /** the form fields whose values, in order, make the value checked (a date typed apart); null: the field's own */
  parts?: string[] | null;
  /** the design's params of the rule (what it accepts) */
  params?: Record<string, unknown>;
  /** P14: the conditions on the form's other inputs under which the program runs the check (every one holds);
   * null or absent: always */
  when?: Cond[] | null;
  message: string;
  test: Test;
};

const blank = (v: string) => v.trim() === '';

export const required = (): Test => (v) => !blank(v);

/** Digits. With `size` (the program's class test, NOT NUMERIC, on the field as typed): every one of its `size`
 * positions a digit, so a shorter value, which the field holds padded with spaces, fails as it does in the program;
 * without: digits, spaces around allowed (a value the program reads with NUMVAL first). */
export const numeric = (allowBlank = false, size: number | null = null): Test => (v) =>
  (allowBlank && blank(v)) || (size ? v.length === size && /^\d+$/.test(v) : /^\d+$/.test(v.trim()));

export const length = (max: number, min = 0, allowBlank = false): Test => (v) =>
  (allowBlank && blank(v)) || (v.length <= max && v.trimEnd().length >= min);

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** The digits of a number as the program's test accepts its text (`format`: FUNCTION TEST-NUMVAL / TEST-NUMVAL-C;
 * null: digits and a decimal point), or null when it refuses it, in the program's notation (P9: its `currency` sign
 * and `point`, `.` or `,`: with a comma point the period separates the thousands). Spaces around are allowed; a sign
 * (leading or, for numval / numval-c, trailing; CR / DB for numval-c) only when `signed`; numval-c also takes the
 * currency sign before the number and thousands separators in its whole part (never after the point). */
export function numberText(v: string, signed: boolean, format: string | null, currency = '$',
  point = '.'): { whole: string; fraction: string } | null {
  const c = format === 'numval-c';
  const sep = point === ',' ? '.' : ',';
  const lead = c ? String.raw`(?:([+-])\s*)?(?:${escaped(currency)}\s*)?` : format ? String.raw`(?:([+-])\s*)?` : '([+-])?';
  const whole = c ? String.raw`(\d[\d${escaped(sep)}]*)?` : String.raw`(\d*)`;
  const trail = format ? (c ? String.raw`(?:\s*([+-]|CR|DB|cr|db))?` : String.raw`(?:\s*([+-]))?`) : '()';
  const m = new RegExp(String.raw`^\s*${lead}${whole}(?:${escaped(point)}(\d*))?${trail}\s*$`).exec(v);
  if (!m) return null;
  const [, before, w = '', fraction = '', after] = m;
  if (before && after) return null;                      // one sign
  if ((before || after) && !signed) return null;
  const digits = w.split(sep).join('');
  if (!(digits + fraction).length) return null;
  return { whole: digits, fraction };
}

/** A number of at most `precision` digits, `scale` of them decimals, typed as the program's test accepts it, in its
 * notation (`currency`, decimal `point`). */
export const decimal = (precision: number, scale: number, allowBlank = false, signed = false,
  format: string | null = null, currency = '$', point = '.'): Test => (v) => {
  if (allowBlank && blank(v)) return true;
  const n = numberText(v, signed, format, currency, point);
  if (!n) return false;
  return n.whole.replace(/^0+/, '').length <= precision - scale && n.fraction.length <= scale;
};

/** The program's own failure kinds of a date it checks before its date service: day 31 in a shorter month,
 * February 30, February 29 of a year that is no leap year. */
export type DateMessages = { day_31?: string; february_30?: string; february_29?: string };

const leap = (y: number) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

/** A date in `format`: CCYY / YYYY, YY, MM and DD, any other character as written; a failure the program names
 * gives its message (`messages`). */
export const date = (format: string, allowBlank = false, messages: DateMessages = {}): Test => (v) => {
  if (allowBlank && blank(v)) return true;
  const tokens = /CCYY|YYYY|YY|MM|DD/g;
  const order: string[] = [];
  const source = format.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(tokens, (t) => {
    order.push(t);
    return t.length === 4 ? '(\\d{4})' : '(\\d{2})';
  });
  const m = new RegExp(`^${source}$`).exec(v.trim());
  if (!m) return false;
  const part: Record<string, number> = {};
  order.forEach((t, i) => (part[t] = Number(m[i + 1])));
  const year = part.CCYY ?? part.YYYY ?? (part.YY !== undefined ? 2000 + part.YY : 2000);
  const month = part.MM ?? 1;
  const day = part.DD ?? 1;
  if (month >= 1 && month <= 12) {
    if (day === 31 && ![1, 3, 5, 7, 8, 10, 12].includes(month) && messages.day_31) return messages.day_31;
    if (month === 2 && day === 30 && messages.february_30) return messages.february_30;
    if (month === 2 && day === 29 && !leap(year) && messages.february_29) return messages.february_29;
  }
  const d = new Date(Date.UTC(year, month - 1, day));
  return d.getUTCFullYear() === year && d.getUTCMonth() === month - 1 && d.getUTCDate() === day;
};

export const oneOf = (values: string[], allowBlank = false): Test => (v) =>
  (allowBlank && blank(v)) || values.includes(v.trim());

export const range = (min: number, max: number, allowBlank = false): Test => (v) => {
  if (allowBlank && blank(v)) return true;
  const t = v.trim();
  if (!/^[+-]?\d+(\.\d+)?$/.test(t)) return false;
  const n = Number(t);
  return n >= min && n <= max;
};

/** The whole value matches `regex`. */
export const pattern = (regex: string, allowBlank = false): Test => {
  const re = new RegExp(`^(?:${regex})$`);
  return (v) => (allowBlank && blank(v)) || re.test(v);
};

/** A custom rule cannot run in the browser: the server's program checks it. */
export const serverOnly = (): Test => () => true;

/** Does the program run this rule's check on these values (P14: every condition of its `when` holds)? */
export function applies(rule: Rule, fields: Record<string, string>): boolean {
  return !rule.when || rule.when.every((c) => holds(c, fields));
}

export function checkRule(rule: Rule, value: string): string | null {
  const ok = rule.test(value);
  return ok === true ? null : typeof ok === 'string' ? ok : rule.message;
}

/** The value a rule checks: the field's own, or its parts' values joined (a date typed apart, e.g. year, month and
 * day). A part of digits only shorter than its place in the date is zero-padded, as the program's NUMVAL of the
 * part gives it (a month typed "1" is month 01). */
export function ruleValue(rule: Rule, fields: Record<string, string>): string {
  if (!rule.parts || rule.parts.length === 0) return fields[rule.field] ?? '';
  const format = typeof rule.params?.format === 'string' ? rule.params.format : '';
  const widths = (format.match(/CCYY|YYYY|YY|MM|DD/g) ?? []).map((t) => t.length);
  return rule.parts.map((p, i) => {
    const v = (fields[p] ?? '').trim();
    return widths[i] && /^\d+$/.test(v) && v.length < widths[i] ? v.padStart(widths[i], '0') : v;
  }).join('');
}

/** The rules that run on a screen: before submitting `operation` (null: a submit that runs no operation, e.g. a
 * menu's), or as the user types (`operation` absent: the map rules and the program rules of any of
 * `screenOperations`). */
export function rulesFor(
  rules: Rule[],
  ctx: { screen: string | null; operation?: string | null; screenOperations?: string[] },
): Rule[] {
  return rules.filter((r) => {
    if (r.screen !== null && r.screen !== ctx.screen) return false;
    if (r.origin === 'map' || !r.operations || r.operations.length === 0) return true;
    if (ctx.operation === null) return false;
    if (ctx.operation !== undefined) return r.operations.includes(ctx.operation);
    return (ctx.screenOperations ?? []).some((o) => r.operations!.includes(o));
  });
}

export type Values = { fields: Record<string, string>; rows: Record<string, Record<string, string>> };

/** The messages of the failing rules, one per field (`<field>` or `<list column>.<row>`): the first failing rule
 * of each field, and of a first-failure chain only its first failure; a rule whose condition does not hold (P14) is
 * not run. `inputs` are the fields and list columns typed on the screen; `rowCount` the rows shown. */
export function validate(rules: Rule[], values: Values, inputs: Set<string>, rowCount: number): Record<string, string> {
  const errors: Record<string, string> = {};
  const chains = new Set<string>();
  for (const r of rules) {
    if (!inputs.has(r.field) || !applies(r, values.fields)) continue;
    const cells: [string, string][] = r.field in values.rows
      ? Array.from({ length: rowCount }, (_, i) => [`${r.field}.${i}`, values.rows[r.field][i] ?? ''])
      : [[r.field, ruleValue(r, values.fields)]];
    for (const [key, value] of cells) {
      if (key in errors || (r.chain && chains.has(r.chain))) continue;
      const message = checkRule(r, value);
      if (message !== null) {
        errors[key] = message;
        if (r.chain) chains.add(r.chain);
      }
    }
  }
  return errors;
}
