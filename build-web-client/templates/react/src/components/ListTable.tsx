// Repeated rows as a table; on phones each row becomes a card (Fields.module.css / ListTable.module.css).
import type { List } from '../runtime/model';
import type { Row } from '../runtime/run';
import css from './ListTable.module.css';

type Props = {
  list: List;
  rows: Row[];
  errors: Record<string, string>;
  onCell: (row: number, column: string, value: string) => void;
};

export function ListTable({ list, rows, errors, onCell }: Props) {
  if (rows.length === 0) return null;
  return (
    <table className={css.table}>
      <thead>
        <tr>{list.columns.map((c) => <th key={c.name} scope="col">{c.label}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {list.columns.map((c) => {
              const error = errors[`${c.name}.${i}`];
              return (
                <td key={c.name} data-label={c.label}>
                  {c.input ? (
                    <>
                      <input className={css.cell} aria-label={`${c.label} ${i + 1}`} maxLength={c.length}
                        size={Math.max(c.length, 2)} value={r[c.name] ?? ''} aria-invalid={error ? true : undefined}
                        onChange={(e) => onCell(i, c.name, e.target.value)} />
                      {error && <div className={css.error}>{error}</div>}
                    </>
                  ) : (
                    r[c.name] ?? ''
                  )}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
