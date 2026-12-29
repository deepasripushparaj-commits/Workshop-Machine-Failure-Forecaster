import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Bell,
  ClipboardList,
  Cpu,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  User,
  Users,
  Wrench,
  X,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';

const ROLE_NAV_ITEMS = {
  Admin: [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, match: 'exact' },
    { to: '/machines', label: 'Machines', icon: Cpu, match: 'prefix' },
    { to: '/prediction', label: 'Prediction', icon: Activity, match: 'prefix' },
    { to: '/maintenance', label: 'Maintenance', icon: Wrench, match: 'prefix' },
    { to: '/analytics', label: 'Analytics', icon: BarChart3, match: 'prefix' },
    { to: '/reports', label: 'Reports', icon: FileText, match: 'prefix' },
    { to: '/settings', label: 'Settings', icon: Settings, match: 'settings_non_users' },
    { to: '/settings?tab=users', label: 'User Management', icon: Users, match: 'settings_users' },
  ],
  'Maintenance Manager': [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, match: 'exact' },
    { to: '/machines', label: 'Machines', icon: Cpu, match: 'prefix' },
    { to: '/prediction', label: 'Prediction', icon: Activity, match: 'prefix' },
    { to: '/maintenance', label: 'Maintenance', icon: Wrench, match: 'prefix' },
    { to: '/analytics', label: 'Analytics', icon: BarChart3, match: 'prefix' },
    { to: '/reports', label: 'Reports', icon: FileText, match: 'prefix' },
    { to: '/settings', label: 'Settings', icon: Settings, match: 'prefix' },
  ],
  Technician: [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, match: 'exact' },
    { to: '/machines', label: 'Assigned Machines', icon: Cpu, match: 'prefix' },
    { to: '/maintenance?tab=schedules', label: 'Maintenance Tasks', icon: Wrench, match: 'maint_schedules' },
    { to: '/maintenance?tab=history', label: 'Inspection Records', icon: ClipboardList, match: 'maint_history' },
    { to: '/settings?tab=profile', label: 'Profile', icon: User, match: 'prefix_settings' },
  ],
};

function isNavItemActive(item, location) {
  const { pathname, search } = location;
  const tab = new URLSearchParams(search).get('tab');
  switch (item.match) {
    case 'exact':
      return pathname === item.to;
    case 'settings_users':
      return pathname === '/settings' && tab === 'users';
    case 'settings_non_users':
      return pathname === '/settings' && tab !== 'users';
    case 'maint_schedules':
      return pathname === '/maintenance' && (!tab || tab === 'schedules');
    case 'maint_history':
      return pathname === '/maintenance' && tab === 'history';
    case 'prefix_settings':
      return pathname === '/settings';
    case 'prefix':
    default:
      return pathname === item.to || pathname.startsWith(`${item.to}/`);
  }
}

export default function Layout() {
  const { user, logout, hasRole } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activeAlerts, setActiveAlerts] = useState(0);

  const visibleNav = ROLE_NAV_ITEMS[user?.role_name] || [];
  const isManagerOrAdmin = hasRole('Admin', 'Maintenance Manager');

  useEffect(() => {
    if (!isManagerOrAdmin) {
      setActiveAlerts(0);
      return undefined;
    }
    let active = true;
    const fetchAlerts = async () => {
      try {
        const dash = await apiRequest('/dashboard');
        if (active) {
          setActiveAlerts(dash.kpis?.active_alerts ?? 0);
        }
      } catch {
        // keep last known alert count on transient poll errors
      }
    };
    fetchAlerts();
    const id = setInterval(fetchAlerts, 30000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [isManagerOrAdmin, location.pathname]);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const roleBadgeColor =
    user?.role_name === 'Admin'
      ? 'border-purple-400/40 bg-purple-500/15 text-purple-200'
      : user?.role_name === 'Maintenance Manager'
      ? 'border-cyan-400/40 bg-cyan-500/15 text-cyan-200'
      : 'border-blue-400/40 bg-blue-500/15 text-blue-200';

  const SidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-navy-700/70 px-5 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-purple-grad shadow-glowPurple">
            <Activity className="h-5 w-5 text-white" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-extrabold tracking-tight text-white">WMFF</p>
            <p className="truncate text-[10px] font-medium uppercase tracking-widest text-violet-300">
              ML-10 • Predictive
            </p>
          </div>
        </div>
        <button
          onClick={() => setSidebarOpen(false)}
          className="rounded-lg p-1 text-slate-400 hover:bg-navy-700 hover:text-white lg:hidden"
          aria-label="Close sidebar"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1.5 overflow-y-auto px-3 py-4" aria-label="Main Navigation">
        {visibleNav.map((item) => {
          const Icon = item.icon;
          const active = isNavItemActive(item, location);
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setSidebarOpen(false)}
              className={`group flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
                active
                  ? 'bg-purple-grad text-white shadow-glowPurple'
                  : 'text-slate-300 hover:bg-navy-800 hover:text-white'
              }`}
            >
              <Icon className="h-4.5 w-4.5 shrink-0" />
              <span>{item.label}</span>
              {isManagerOrAdmin && item.to === '/maintenance' && activeAlerts > 0 && (
                <span className="ml-auto rounded-full bg-red-500/90 px-2 py-0.5 text-[10px] font-bold text-white">
                  {activeAlerts}
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-navy-700/70 p-4">
        <button
          onClick={handleLogout}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-navy-700 bg-navy-800/70 px-3 py-2 text-sm font-medium text-slate-300 transition hover:border-red-500/40 hover:bg-red-500/15 hover:text-red-200"
        >
          <LogOut className="h-4 w-4" />
          Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-transparent text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-navy-700/80 bg-navy-900/95 backdrop-blur-md lg:block">
        {SidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/75" onClick={() => setSidebarOpen(false)} />
          <aside className="relative z-50 h-full w-64 border-r border-navy-700 bg-navy-900 shadow-2xl">
            {SidebarContent}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-navy-700/70 bg-navy-900/85 px-4 py-3.5 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg border border-navy-700 p-2 text-slate-300 hover:bg-navy-800 lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-bold text-white sm:text-lg">
                Workshop Machine Failure Forecaster
              </h1>
              <p className="hidden truncate text-xs text-slate-400 sm:block">
                Real NASA IMS Bearing Dataset • Predictive Maintenance &amp; Anomaly Detection
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {isManagerOrAdmin && (
              <button
                onClick={() => navigate('/maintenance?tab=alerts')}
                className="relative rounded-xl border border-navy-700 bg-navy-800/80 p-2 text-slate-300 transition hover:border-brand-purple/60 hover:text-white"
                title="Active Alerts"
                aria-label={`Active alerts: ${activeAlerts}`}
              >
                <Bell className="h-4.5 w-4.5" />
                {activeAlerts > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4.5 min-w-[18px] items-center justify-center rounded-full bg-red-500 px-1 text-[10px] font-bold text-white">
                    {activeAlerts}
                  </span>
                )}
              </button>
            )}

            <div className="hidden items-center gap-2.5 rounded-xl border border-navy-700/80 bg-navy-800/70 px-3 py-1.5 sm:flex">
              <ShieldCheck className="h-4 w-4 text-violet-400" />
              <div className="text-right leading-tight">
                <p className="text-xs font-semibold text-white">{user?.full_name}</p>
                <span className={`mt-0.5 inline-block rounded-full border px-2 py-0.2 text-[10px] font-semibold ${roleBadgeColor}`}>
                  {user?.role_name}
                </span>
              </div>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 py-6 sm:px-6">
          <Outlet />
        </main>

        <footer className="border-t border-navy-700/60 px-6 py-3 text-center text-xs text-slate-500">
          ML-10 Workshop Machine Failure Forecaster • Powered strictly by real NASA IMS experimental vibration data. Anomaly scores are risk estimates and do not guarantee 100% failure prevention.
        </footer>
      </div>
    </div>
  );
}
