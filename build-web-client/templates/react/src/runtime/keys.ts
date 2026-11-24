// The terminal keys as keyboard shortcuts: PF1-PF12 are F1-F12, PF13-PF24 Shift+F1-F12, ENTER is Enter (the
// form's submit), CLEAR is Escape; PA1-PA3 have no shortcut (their buttons remain).
import { useEffect } from 'react';
import type { Key } from './model';

/** The keyboard key (KeyboardEvent.key, with Shift) of a terminal key, or null. */
export function shortcut(aid: string): { key: string; shift: boolean } | null {
  const pf = /^PF(\d+)$/.exec(aid);
  if (pf) {
    const n = Number(pf[1]);
    if (n >= 1 && n <= 12) return { key: `F${n}`, shift: false };
    if (n >= 13 && n <= 24) return { key: `F${n - 12}`, shift: true };
    return null;
  }
  if (aid === 'ENTER') return { key: 'Enter', shift: false };
  if (aid === 'CLEAR') return { key: 'Escape', shift: false };
  return null;
}

/** The text shown on a key's button for its shortcut, e.g. "F3" or "Shift+F1". */
export function shortcutLabel(aid: string): string | null {
  const s = shortcut(aid);
  if (!s || s.key === 'Enter') return null;
  return s.key === 'Escape' ? 'Esc' : `${s.shift ? 'Shift+' : ''}${s.key}`;
}

/** Runs `press` for a key whose shortcut is typed (Enter is left to the form's submit). */
export function useShortcuts(keys: Key[], press: (key: Key) => void): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Enter') return;
      const key = keys.find((k) => {
        const s = shortcut(k.aid);
        return s !== null && s.key === e.key && s.shift === e.shiftKey;
      });
      if (key) {
        e.preventDefault();
        press(key);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [keys, press]);
}
