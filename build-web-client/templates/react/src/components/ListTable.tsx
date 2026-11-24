// Repeated rows as a table; on phones each row becomes a card (ListTable.module.css). A list's row actions (the
// program's selection values that transfer, R31) are a button per row in place of the selection column.
import type { List, RowAction } from '../runtime/model';
import type { Row } from '../runtime/run';
import css from './ListTable.module.css';

type Props = {
  form: string;
  list: List;
  rows: Row[];
  errors: Record<string, string>;
  busy: boolean;
  onCell: (row: number, column: string, value: string) => void;
  onAction: (action: RowAction, row: Row) => void;
};

export function ListTable({ form, list, rows, errors, busy, onCell, onAction }: Props) {
  if (rows.length === 0) return null;
  return (
    <table className={css.table}>
      <thead>
        <tr>
          {list.columns.map((c) => <th key={c.name} scope="col">{c.label}</th>)}
          {list.actions.length > 0 && <th scope="col"><span className={css.hidden}>Actions</span></th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {list.columns.map((c) => {
              const error = errors[`${c.name}.${i}`];
              const id = `${form}-${list.name}-${c.name}-${i}`;
              return (
                <td key={c.name} data-label={c.label}>
                  {c.input ? (
                    <>
                      <input className={css.cell} aria-label={`${c.label} ${i + 1}`} maxLength={c.length}
                        size={Math.max(c.length, 2)} value={r[c.name] ?? ''} aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${id}-error` : undefined}
                        onChange={(e) => onCell(i, c.name, e.target.value)} />
                      {error && <div id={`${id}-error`} className={css.error}>{error}</div>}
                    </>
                  ) : (
                    r[c.name] ?? ''
                  )}
                </td>
              );
            })}
            {list.actions.length > 0 && (
              <td className={css.actions}>
                {list.actions.map((a) => (
                  <button key={a.label} type="button" className={css.action} disabled={busy || !(r[a.key_from] ?? '').trim()}
                    aria-label={`${a.label} ${r[a.key_from] ?? ''}`.trim()} onClick={() => onAction(a, r)}>
                    {a.label}
                  </button>
                ))}
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
