import React, { useState } from 'react';
import { LoginPage } from './components/LoginPage';
import { OrganizationDashboard } from './components/dashboards/OrganizationDashboard';
import { MentorDashboard } from './components/dashboards/MentorDashboard';
import { SMEDashboard } from './components/dashboards/SMEDashboard';
import { PlatformProvider } from './contexts/PlatformContext';
import { ToastProvider } from './contexts/ToastContext';
import { Role } from './types/platform';

import { LivePortal } from './components/LivePortal';

export function App() {
  return <LivePortal />;
}

export function DemoApp() {
  const [role, setRole] = useState<Role | null>(() => { try { const r = sessionStorage.getItem('digiesd-demo-role'); return r === 'organization' || r === 'mentor' || r === 'beneficiary' ? r : null; } catch { return null; } });
  const logout = () => { try { sessionStorage.removeItem('digiesd-demo-role'); } catch {} location.hash = ''; setRole(null); };
  const login = (next: Role) => { try { sessionStorage.setItem('digiesd-demo-role', next); } catch {} location.hash = ''; setRole(next); };

  return (
    <ToastProvider>
      <PlatformProvider>
        {role === null && <LoginPage onLogin={login} />}
        {role === 'organization' && <OrganizationDashboard onLogout={logout} />}
        {role === 'mentor' && <MentorDashboard onLogout={logout} />}
        {role === 'beneficiary' && <SMEDashboard onLogout={logout} />}
      </PlatformProvider>
    </ToastProvider>);

}