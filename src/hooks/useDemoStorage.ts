import { useEffect, useState } from 'react';
// Synthetic demo records only. Never store credentials or real customer documents here.
export function useDemoStorage<T>(key: string, initial: T) {
  const storageKey = 'digiesd-demo-v1:' + key;
  const [value, setValue] = useState<T>(() => {
    try { const raw = localStorage.getItem(storageKey); return raw === null ? initial : JSON.parse(raw) as T; } catch { return initial; }
  });
  useEffect(() => { try { localStorage.setItem(storageKey, JSON.stringify(value)); } catch { console.warn('Demo storage unavailable'); } }, [storageKey, value]);
  return [value, setValue] as const;
}
