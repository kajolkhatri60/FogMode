import { ArrowRight, Menu, TrainFront, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { navigation } from '../../data/navigation';
import { DemoDialog } from '../home/DemoDialog';

export function AppShell({ children }: { children: React.ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const demoDialog = useRef<HTMLDialogElement>(null);
  const { pathname } = useLocation();
  const current = navigation.find((item) => item.href === pathname)?.label ?? 'FogMode';

  return (
    <div className="app-frame">
      <aside className={`sidebar ${menuOpen ? 'sidebar--open' : ''}`} aria-label="Main navigation">
        <div className="sidebar__content">
          <Link className="brand" to="/" onClick={() => setMenuOpen(false)}>
            <span className="brand__icon" aria-hidden="true">
              <TrainFront size={26} strokeWidth={2.2} />
            </span>
            <span className="brand__wordmark">FogMode</span>
          </Link>

          <div className="sidebar__rule" />

          <nav className="sidebar__nav">
            {navigation.map(({ label, href, icon: Icon }) => (
              <NavLink
                key={href}
                to={href}
                end={href === '/'}
                className={({ isActive }) => `nav-link${isActive ? ' nav-link--active' : ''}`}
                onClick={() => setMenuOpen(false)}
              >
                <Icon size={18} strokeWidth={1.8} />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="sidebar__art" aria-hidden="true">
          <img src="/images/sidebar-train.jpg" alt="" className="sidebar__art-img" />
          <div className="sidebar__art-fade" />
        </div>

        <div className="sidebar__tagline">
          <span>Plan Smart.</span>
          <span>Travel Better.</span>
        </div>
      </aside>

      {menuOpen && (
        <button
          className="sidebar-backdrop"
          aria-label="Close menu"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <div className="app-content">
        <header className="topbar">
          <div className="topbar__left">
            <button
              className="mobile-menu"
              aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
              onClick={() => setMenuOpen(!menuOpen)}
            >
              {menuOpen ? <X size={21} /> : <Menu size={21} />}
            </button>
            <span className="topbar__section">{current}</span>
          </div>

          <button
            type="button"
            className="topbar__cta"
            onClick={() => demoDialog.current?.showModal()}
          >
            <span>Try demo</span>
            <ArrowRight size={15} strokeWidth={2.2} />
          </button>
        </header>

        <main>{children}</main>
      </div>

      <DemoDialog dialogRef={demoDialog} />
    </div>
  );
}