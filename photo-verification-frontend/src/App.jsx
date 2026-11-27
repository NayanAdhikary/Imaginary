import React, { useState, useEffect, useRef } from 'react';
import { BrowserRouter as Router, Routes, Route, useLocation, Link, Navigate, useNavigate } from 'react-router-dom';
import LandingPage from './components/LandingPage.jsx';
import Registration from './components/Registration.jsx';
import Login from './components/Login.jsx';
import PhotoUpload from './components/PhotoUpload.jsx';
import Dashboard from './components/Dashboard.jsx';
import AdminPanel from './components/AdminPanel.jsx';
import AdminLogin from './components/AdminLogin.jsx';
import CaptureShell from './capture/CaptureShell.jsx';
import { ToastProvider, useToast, setGlobalToastHandler } from './components/Toast.jsx';
import './App.css';

const Header = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  const isUserPage = location.pathname.startsWith('/upload/') || location.pathname.startsWith('/dashboard/');
  const isAdminPage = location.pathname === '/admin';
  const sessionUserId = sessionStorage.getItem('userId');
  const sessionUserName = sessionStorage.getItem('userName');
  const adminToken = sessionStorage.getItem('adminToken');
  const adminUsername = sessionStorage.getItem('adminUsername') || 'Admin';

  // Extract user identifier from route parameter if on /dashboard/:userName or /upload/:userName
  const routeUserMatch = location.pathname.match(/^\/(?:dashboard|upload)\/(?:([^/]+))/);
  const routeUserParam = routeUserMatch ? decodeURIComponent(routeUserMatch[1]) : null;
  const activeUserRouteId = (routeUserParam && /^\d+$/.test(routeUserParam))
    ? routeUserParam
    : (sessionUserId || routeUserParam || sessionUserName);
  const activeUserName = routeUserParam || sessionUserName;
  const isCandidateContext = Boolean(activeUserRouteId || activeUserName);

  // Close dropdown on click outside
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Close menu on route change
  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  const handleUserLogout = () => {
    sessionStorage.removeItem('userId');
    sessionStorage.removeItem('userName');
    setMenuOpen(false);
    navigate('/');
  };

  const handleAdminLogout = () => {
    sessionStorage.removeItem('adminToken');
    setMenuOpen(false);
    navigate('/admin/login');
  };

  const handleLogoClick = (e) => {
    e.preventDefault();
    navigate('/');
  };

  const userInitial = activeUserName ? activeUserName.trim().charAt(0).toUpperCase() : 'U';

  return (
    <header className={`App-header${isAdminPage ? ' admin-header-static' : ''}`}>
      <div className="header-left">
        <button onClick={handleLogoClick} className="header-logo" title="Imaginary Home">
          <img src="/logo192.png" alt="Imaginary Logo" className="brand-logo-img" />
          <div className="brand-text-col">
            <span className="brand-title">Imaginary</span>
          </div>
        </button>
      </div>

      <div className="header-right">
        {/* Admin Quick Access / Status Button */}
        {adminToken ? (
          <Link
            to="/admin"
            className="header-admin-nav-btn logged-in"
            title={`Logged in as ${adminUsername} — Open Admin Panel`}
            style={{ background: 'rgba(16, 185, 129, 0.18)', borderColor: '#10b981', color: '#10b981' }}
          >
            <span className="admin-nav-icon">🛡️</span>
            <span className="admin-nav-text">{adminUsername} (Admin)</span>
          </Link>
        ) : (
          <Link
            to="/admin/login"
            className="header-admin-nav-btn"
            title="Open Admin Login"
          >
            <span className="admin-nav-icon">🛡️</span>
            <span className="admin-nav-text">Admin</span>
          </Link>
        )}

        {/* Dedicated Profile Button in Navbar - Visible when user is in the Dashboard */}
        {location.pathname.startsWith('/dashboard/') && (
          <button
            type="button"
            className="header-profile-nav-btn"
            onClick={() => {
              window.dispatchEvent(new CustomEvent('open-user-profile-modal'));
            }}
            title="View / Edit Profile Information"
          >
            <span className="profile-nav-icon">👤</span>
            <span className="profile-nav-text">My Profile</span>
          </button>
        )}


        {/* User / Admin Avatar Menu */}
        <div ref={menuRef}>
        {(isCandidateContext || adminToken || isAdminPage) ? (
          <div className="avatar-menu-wrapper">
            <button
              type="button"
              className="avatar-profile-btn"
              onClick={() => setMenuOpen(!menuOpen)}
              aria-label="User Profile Menu"
              aria-expanded={menuOpen}
            >
              <div className="avatar-circle">
                {adminToken && !activeUserName ? '🛡️' : userInitial}
              </div>
              <span className="avatar-name-label">
                {activeUserName || (adminToken ? adminUsername : 'Account')}
              </span>
              <span className="avatar-chevron">{menuOpen ? '▴' : '▾'}</span>
            </button>

            {menuOpen && (
              <div className="profile-dropdown-card">
                <div className="dropdown-user-header">
                  <div className="dropdown-user-initial">
                    {adminToken && !activeUserName ? '🛡️' : userInitial}
                  </div>
                  <div className="dropdown-user-info">
                    <strong>{activeUserName || (adminToken ? `Admin: ${adminUsername}` : 'Verified User')}</strong>
                    <span className="dropdown-user-tag">
                      {adminToken ? `System Admin (${adminUsername})` : 'Candidate / Participant'}
                    </span>
                  </div>
                </div>

                <div className="dropdown-divider" />

                <div className="dropdown-links">
                  <Link
                    to="/"
                    className={`dropdown-link-item ${location.pathname === '/' ? 'active' : ''}`}
                  >
                    🏠 Home Portal
                  </Link>

                  {activeUserRouteId && (
                    <>
                      <Link
                        to={`/upload/${encodeURIComponent(activeUserRouteId)}`}
                        className={`dropdown-link-item ${location.pathname.startsWith('/upload/') ? 'active' : ''}`}
                      >
                        📸 Verification Capture
                      </Link>
                      <Link
                        to={`/dashboard/${encodeURIComponent(activeUserRouteId)}`}
                        className={`dropdown-link-item ${location.pathname.startsWith('/dashboard/') ? 'active' : ''}`}
                      >
                        📊 Progress Dashboard
                      </Link>
                    </>
                  )}

                  {/* Admin link discreetly inside menu */}
                  {(adminToken || isAdminPage) ? (
                    <Link
                      to="/admin"
                      className={`dropdown-link-item ${isAdminPage ? 'active' : ''}`}
                    >
                      🛡️ Admin Control Panel
                    </Link>
                  ) : (
                    <Link
                      to="/admin/login"
                      className="dropdown-link-item text-muted"
                    >
                      🔒 Staff / Admin Sign In
                    </Link>
                  )}
                </div>

                <div className="dropdown-divider" />

                <div className="dropdown-footer" style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                  {adminToken && (
                    <button onClick={handleAdminLogout} className="dropdown-logout-btn" style={{ color: '#ef4444' }}>
                      🚪 Logout Admin ({adminUsername})
                    </button>
                  )}
                  {activeUserName && (
                    <button onClick={handleUserLogout} className="dropdown-logout-btn">
                      🚪 Log Out User ({activeUserName})
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="header-auth-pills">
            {location.pathname !== '/login' && (
              <Link to="/login" className="header-auth-link login-pill">
                Sign In
              </Link>
            )}
            {location.pathname !== '/register' && (
              <Link to="/register" className="header-auth-link register-pill">
                Register
              </Link>
            )}
          </div>
        )}
        </div>
      </div>
    </header>
  );
};

const AppContent = () => {
  const location = useLocation();
  const isAdmin = location.pathname.startsWith('/admin');
  const isLanding = location.pathname === '/';
  const toast = useToast();

  useEffect(() => {
    setGlobalToastHandler(toast);
  }, [toast]);

  return (
    <div className="App">
      {!isLanding && <Header />}
      <main className={isAdmin ? 'admin-main-wrapper' : isLanding ? 'landing-main-wrapper' : 'user-main-wrapper'}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/register" element={<Registration />} />
          <Route path="/login" element={<Login />} />
          <Route path="/upload/:userName" element={<PhotoUpload />} />
          <Route path="/dashboard/:userName" element={<Dashboard />} />
          <Route path="/admin" element={<AdminPanel />} />
          <Route path="/admin/login" element={<AdminLogin />} />
          <Route path="/capture" element={<CaptureShell />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
};

function App() {
  return (
    <ToastProvider>
      <Router>
        <AppContent />
      </Router>
    </ToastProvider>
  );
}

export default App;
