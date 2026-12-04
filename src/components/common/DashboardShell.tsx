import React, { useState } from 'react';
import { Role } from '../../types/platform';
import { NavSection, Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { WorkspaceTools } from './WorkspaceTools';
import { BellIcon, HelpCircleIcon, CalendarIcon, FileTextIcon } from 'lucide-react';

interface DashboardShellProps {
  role: Role;
  userName: string;
  subtitle: string;
  contextLabel: string;
  sections: NavSection[];
  activeItem: string;
  onNavigate: (id: string) => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export function DashboardShell({
  role,
  userName,
  subtitle,
  contextLabel,
  sections,
  activeItem,
  onNavigate,
  onLogout,
  children
}: DashboardShellProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const tools = [{id:'notifications',label:'Notifications',icon:<BellIcon className="w-5 h-5"/>},{id:'support',label:'Help & support',icon:<HelpCircleIcon className="w-5 h-5"/>},{id:'appointments',label:'Appointment requests',icon:<CalendarIcon className="w-5 h-5"/>},{id:'exports',label:'Reports & exports',icon:<FileTextIcon className="w-5 h-5"/>}];

  const navigate = (id: string) => {
    onNavigate(id);
    setMenuOpen(false);
  };

  const sidebar =
  <Sidebar
    role={role}
    contextLabel={contextLabel}
    sections={[...sections,{label:'Workspace',items:tools}]}
    activeItem={activeItem}
    onNavigate={navigate}
    onLogout={onLogout} />;



  return (
    <div className="flex h-screen w-full bg-gray-50">
      <div className="hidden lg:block flex-shrink-0">{sidebar}</div>
      {menuOpen &&
      <div className="lg:hidden fixed inset-0 z-40 flex">
          <div
          className="overlay-enter absolute inset-0 bg-gray-900/50"
          onClick={() => setMenuOpen(false)}
          aria-hidden="true" />
        
          <div className="relative panel-enter">{sidebar}</div>
        </div>
      }
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        <Topbar
          role={role}
          userName={userName}
          subtitle={subtitle}
          onOpenMenu={() => setMenuOpen(true)} onNotifications={() => navigate('notifications')} />
        
        <main className="flex-1 overflow-y-auto p-4 md:p-6">
          <div className="max-w-7xl mx-auto min-w-0 overflow-x-auto"><p className="mb-4 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">Demonstration workspace — sample data and browser-only changes. Do not enter real personal or financial information.</p>{tools.some(t=>t.id===activeItem) ? <WorkspaceTools role={role} page={activeItem} key={activeItem} /> : children}</div>
        </main>
      </div>
    </div>);

}