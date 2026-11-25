// The program's confirmation (C1): its own message, before the call that saves. The confirm button carries the
// label of the key that asked (e.g. Save); Cancel, or Escape, sends nothing. Once confirmed, both buttons stay off
// while the call runs (`sending`): a second press sends nothing. Modal: focus starts on the confirm button and stays
// in the dialog.
import { useEffect, useRef, type KeyboardEvent } from 'react';
import css from './ConfirmDialog.module.css';

type Props = { text: string; ok: string; sending?: boolean; onAnswer: (yes: boolean) => void };

export function ConfirmDialog({ text, ok, sending = false, onAnswer }: Props) {
  const yes = useRef<HTMLButtonElement>(null);
  const no = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    yes.current?.focus();
    return () => before?.focus?.();
  }, []);
  const onKeyDown = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === 'Escape') {
      e.preventDefault();
      if (!sending) onAnswer(false);
    } else if (e.key === 'Tab') {
      // two buttons: Tab and Shift+Tab move between them
      e.preventDefault();
      (document.activeElement === yes.current ? no : yes).current?.focus();
    }
  };
  return (
    <div className={css.backdrop}>
      <div role="alertdialog" aria-modal="true" aria-labelledby="confirm-text" aria-busy={sending || undefined}
        className={css.dialog} onKeyDown={onKeyDown}>
        <p id="confirm-text" className={css.text}>{text}</p>
        <div className={css.buttons}>
          <button ref={no} type="button" className={css.cancel} disabled={sending} onClick={() => onAnswer(false)}>Cancel</button>
          <button ref={yes} type="button" className={css.ok} disabled={sending} onClick={() => onAnswer(true)}>{ok}</button>
        </div>
      </div>
    </div>
  );
}
