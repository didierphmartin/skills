// The data-entry validators (design/screens.json rules): one check per rule kind, which rules run when (a program
// rule runs only before the operations it lists, R13), and the form's first-failure chains.
export type Test = (value: string) => boolean;

export type Rule = {
  field: string;
  screen: string | null;
  kind: string;
  origin: 'map' | 'program';
  operations: string[] | null;
  chain: string | null;
  message: string;
  test: Test;
};

const blank = (v: string) => v.trim() === '';

export const required = (): Test => (v) => !blank(v);

export const numeric = (allowBlank = false): Test => (v) => (allowBlank && blank(v)) || /^\d+$/.test(v.trim());

export const length = (max: number, min = 0, allowBlank = false): Test => (v) =>
  (allowBlank && blank(v)) || (v.length <= max && v.trimEnd().length >= min);

export const decimal = (precision: number, scale: number, allowBlank = false): Test => (v) => {
  if (allowBlank && blank(v)) return true;
  const m = /^[+-]?(\d*)(?:\.(\d*))?$/.exec(v.trim());
  if (!m || (m[1] + (m[2] ?? '')).length === 0) return false;
  return m[1].replace(/^0+(?=\d)/, '').length <= precision - scale && (m[2] ?? '').length <= scale;
};

/** A date in `format`: CCYY / YYYY, YY, MM and DD, any other character as written. */
export const date = (format: string, allowBlank = false): Test => (v) => {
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

export function checkRule(rule: Rule, value: string): string | null {
  return rule.test(value) ? null : rule.message;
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
 * of each field, and of a first-failure chain only its first failure. `inputs` are the fields and list columns
 * typed on the screen; `rowCount` the rows shown. */
export function validate(rules: Rule[], values: Values, inputs: Set<string>, rowCount: number): Record<string, string> {
  const errors: Record<string, string> = {};
  const chains = new Set<string>();
  for (const r of rules) {
    if (!inputs.has(r.field)) continue;
    const cells: [string, string][] = r.field in values.rows
      ? Array.from({ length: rowCount }, (_, i) => [`${r.field}.${i}`, values.rows[r.field][i] ?? ''])
      : [[r.field, values.fields[r.field] ?? '']];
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
