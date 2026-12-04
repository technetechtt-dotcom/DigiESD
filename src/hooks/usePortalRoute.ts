import { useEffect, useState } from 'react';
export function usePortalRoute(role: string, home: string) {
  const read = () => {
    const parts = location.hash.slice(1).split('/').filter(Boolean);
    return parts[0] === role && parts.length === 2 ? parts[1] : home;
  };
  const [active, setActive] = useState(read);
  useEffect(() => {
    const sync = () => setActive(read());
    window.addEventListener('hashchange', sync);
    return () => window.removeEventListener('hashchange', sync);
  }, [role, home]);
  const navigate = (id: string) => { location.hash = '/' + role + '/' + id; setActive(id); };
  return [active, navigate] as const;
}
