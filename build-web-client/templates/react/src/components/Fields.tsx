// A screen's fields as a label / input grid (one column on phones), grouped by section, each field's message
// beside it. A theme's layout (index.html <html data-labels data-columns>) places them: with two columns a long
// field (more than 30 characters) spans both.
import type { Field, Form } from '../runtime/model';
import css from './Fields.module.css';

type Props = {
  form: Form;
  fields: Field[];
  values: Record<string, string>;
  errors: Record<string, string>;
  /** inputs shown only on this screen now (no entry sends them, or an update read them for its token) */
  locked?: Set<string>;
  onChange: (name: string, value: string) => void;
  onBlur: (name: string) => void;
};

export function Fields({ form, fields, values, errors, locked, onChange, onBlur }: Props) {
  if (fields.length === 0) return null;
  const groups: { name: string | null; title: string | null }[] = [
    { name: null, title: null },
    ...form.sections.map((s) => ({ name: s.name, title: s.title })),
  ];
  return (
    <>
      {groups.map((g) => {
        const here = fields.filter((f) => f.section === g.name);
        if (here.length === 0) return null;
        return (
          <fieldset key={g.name ?? ''} className={css.group}>
            {g.title && <legend className={css.legend}>{g.title}</legend>}
            <div className={css.grid}>
              {here.map((f) => {
                const id = `${form.name}-${f.name}`;
                const error = errors[f.name];
                const input = f.input && !locked?.has(f.name);
                return (
                  <div key={f.name} className={f.length > 30 ? `${css.row} ${css.wide}` : css.row}>
                    <label htmlFor={id} className={css.label}>{f.label}</label>
                    <div>
                      <input
                        id={id}
                        name={f.name}
                        className={input ? css.input : css.output}
                        type={f.password ? 'password' : 'text'}
                        inputMode={input ? (f.mode ?? (f.type === 'numeric' ? 'numeric' : f.type === 'decimal' ? 'decimal' : undefined)) : undefined}
                        maxLength={input ? f.length : undefined}
                        size={Math.min(Math.max(f.length, 4), 40)}
                        readOnly={!input}
                        tabIndex={input ? undefined : -1}
                        autoComplete={f.password ? (form.kind === 'login' ? 'current-password' : 'new-password') : 'off'}
                        value={values[f.name] ?? ''}
                        aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${id}-error` : undefined}
                        onChange={(e) => onChange(f.name, e.target.value)}
                        onBlur={() => input && onBlur(f.name)}
                      />
                      {error && <div id={`${id}-error`} className={css.error}>{error}</div>}
                    </div>
                  </div>
                );
              })}
            </div>
          </fieldset>
        );
      })}
    </>
  );
}
