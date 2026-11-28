// photo-verification-frontend/src/components/FrontPage.jsx
import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import './FrontPage.css';

const FrontPage = () => {
  const navigate = useNavigate();
  const [userName, setUserName] = useState('');
  const [quickInputName, setQuickInputName] = useState('');
  const [activeModal, setActiveModal] = useState(null);

  useEffect(() => {
    const stored = sessionStorage.getItem('userName');
    if (stored) {
      setUserName(stored);
    }
  }, []);

  const handleStartCapture = (targetName) => {
    const name = targetName || userName || quickInputName.trim();
    if (!name) {
      setActiveModal('quick_start');
      return;
    }
    sessionStorage.setItem('userName', name);
    navigate(`/upload/${encodeURIComponent(name)}`);
  };

  const handleViewDashboard = () => {
    if (!userName) {
      setActiveModal('quick_start');
      return;
    }
    navigate(`/dashboard/${encodeURIComponent(userName)}`);
  };

  const handleLogout = () => {
    sessionStorage.removeItem('userName');
    sessionStorage.removeItem('userId');
    setUserName('');
    setActiveModal(null);
  };

  return (
    <div className="imaginary-home-root">
      {/* 1. Bespoke Imaginary Top Navigation Bar */}
      <header className="imaginary-topbar">
        <div className="topbar-brand">
          <div className="brand-symbol">
            <svg viewBox="0 0 28 28" fill="none" className="brand-svg">
              <defs>
                <linearGradient id="brandGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#3b82f6" />
                  <stop offset="100%" stopColor="#1d4ed8" />
                </linearGradient>
              </defs>
              <rect width="28" height="28" rx="8" fill="url(#brandGrad)" />
              <circle cx="14" cy="11" r="4.5" stroke="#ffffff" strokeWidth="2" fill="none" />
              <path d="M7 22c0-3.866 3.134-7 7-7s7 3.134 7 7" stroke="#ffffff" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </div>
          <div className="brand-meta">
            <span className="brand-title">Imaginary</span>
            <span className="brand-tagline">TELUS Digital AI Partner</span>
          </div>
        </div>

        <div className="topbar-actions">
          {userName ? (
            <div className="user-profile-pill" onClick={() => setActiveModal('profile')}>
              <span className="avatar-circle">{userName.charAt(0).toUpperCase()}</span>
              <span className="user-name-text">{userName}</span>
            </div>
          ) : (
            <button
              type="button"
              className="topbar-signin-btn"
              onClick={() => navigate('/login')}
            >
              Sign In
            </button>
          )}
        </div>
      </header>

      <main className="imaginary-main-container">
        {/* 2. Hero Card: Actionable & Welcoming */}
        <section className="hero-capture-card">
          <div className="hero-badge-row">
            <span className="hero-status-pill">
              <span className="status-live-dot" /> TrueFace Age Synthesis
            </span>
            <span className="hero-compliance-tag">PIPEDA Compliant</span>
          </div>

          <h1 className="hero-headline">
            Biometric Identity & Age Verification
          </h1>
          <p className="hero-subtext">
            Complete your high-fidelity photo sequence to support ethical longitudinal AI training. Secure, private, and verified in real time.
          </p>

          {/* Quick Action Block */}
          {userName ? (
            <div className="hero-resume-box">
              <div className="resume-info">
                <span className="resume-label">Active Candidate Session</span>
                <strong className="resume-name">{userName}</strong>
              </div>
              <div className="resume-btn-group">
                <button
                  type="button"
                  className="primary-action-btn"
                  onClick={() => handleStartCapture(userName)}
                >
                  <span>📸 Resume Verification</span>
                  <span className="arrow-icon">→</span>
                </button>
                <button
                  type="button"
                  className="secondary-action-btn"
                  onClick={handleViewDashboard}
                >
                  📊 Submissions
                </button>
              </div>
            </div>
          ) : (
            <div className="hero-quickstart-box">
              <label htmlFor="candidate-name-input" className="quickstart-label">
                Enter your Candidate Name or ID to begin:
              </label>
              <div className="quickstart-input-row">
                <input
                  id="candidate-name-input"
                  type="text"
                  placeholder="e.g. Souradip Ghosh"
                  value={quickInputName}
                  onChange={(e) => setQuickInputName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && quickInputName.trim()) {
                      handleStartCapture(quickInputName.trim());
                    }
                  }}
                  className="quickstart-text-input"
                />
                <button
                  type="button"
                  className="quickstart-submit-btn"
                  onClick={() => handleStartCapture(quickInputName.trim())}
                  disabled={!quickInputName.trim()}
                >
                  Start Task →
                </button>
              </div>
              <div className="quickstart-alt-links">
                <span>Already registered? </span>
                <button type="button" className="link-button" onClick={() => navigate('/login')}>
                  Sign In with Password
                </button>
                <span> • </span>
                <button type="button" className="link-button" onClick={() => navigate('/register')}>
                  New Account
                </button>
              </div>
            </div>
          )}
        </section>

        {/* 3. The 3-Step Verification Pipeline (Visual Guidance) */}
        <section className="pipeline-section">
          <div className="section-header">
            <h2 className="section-title">Verification Workflow</h2>
            <span className="section-subtitle">Ordered Step-by-Step Sequence</span>
          </div>

          <div className="pipeline-steps-grid">
            {/* Step 1 */}
            <div className="step-card" onClick={() => handleStartCapture()}>
              <div className="step-number-badge step-1">1</div>
              <div className="step-card-content">
                <div className="step-card-header">
                  <span className="step-icon">🤳</span>
                  <h3>Live Selfies</h3>
                  <span className="step-count-pill">6 Required</span>
                </div>
                <p>
                  Front-facing camera capture with green oval assurance ring. At least 1 shot must be taken without glasses.
                </p>
                <div className="step-meta-tag">60s cooldown between backgrounds</div>
              </div>
            </div>

            {/* Step 2 */}
            <div className="step-card" onClick={() => handleStartCapture()}>
              <div className="step-number-badge step-2">2</div>
              <div className="step-card-content">
                <div className="step-card-header">
                  <span className="step-icon">🔄</span>
                  <h3>Head Poses</h3>
                  <span className="step-count-pill">8 Angles</span>
                </div>
                <p>
                  Follow the 3D ghost guide: 4 Directional tilts (Up, Down, Left, Right) + 4 Diagonal corner angles.
                </p>
                <div className="step-meta-tag">Real-time yaw/pitch angle matching</div>
              </div>
            </div>

            {/* Step 3 */}
            <div className="step-card" onClick={() => handleStartCapture()}>
              <div className="step-number-badge step-3">3</div>
              <div className="step-card-content">
                <div className="step-card-header">
                  <span className="step-icon">📂</span>
                  <h3>Historical Photos</h3>
                  <span className="step-count-pill">3+ Past Shots</span>
                </div>
                <p>
                  Opens after poses. Upload past photos from your phone gallery or camera roll. <strong>Zero timing clauses or cooldowns.</strong>
                </p>
                <div className="step-meta-tag highlight-tag">Flexible Gallery Upload • No wait times</div>
              </div>
            </div>
          </div>
        </section>

        {/* 4. Imaginary Feature Tiles (Relevant to Biometric Portal) */}
        <section className="portal-modules-section">
          <div className="section-header">
            <h2 className="section-title">Participant Portal Tools</h2>
            <span className="section-subtitle">Standards, Review & Compliance</span>
          </div>

          <div className="modules-grid">
            {/* Module 1: Review */}
            <div className="module-card" onClick={handleViewDashboard}>
              <div className="module-icon-wrap icon-blue">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="module-svg">
                  <path d="M9 11l3 3L22 4" />
                  <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
                </svg>
              </div>
              <div className="module-text">
                <h4>Submission Review</h4>
                <p>Inspect automated validation status, pose angles, and photo approval states.</p>
              </div>
            </div>

            {/* Module 2: Guidelines */}
            <div className="module-card" onClick={() => setActiveModal('guidelines')}>
              <div className="module-icon-wrap icon-amber">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="module-svg">
                  <circle cx="12" cy="12" r="10" />
                  <path d="M12 16v-4" />
                  <path d="M12 8h.01" />
                </svg>
              </div>
              <div className="module-text">
                <h4>Photo Guidelines</h4>
                <p>Lighting standards, background variety rules, and glasses requirements.</p>
              </div>
            </div>

            {/* Module 3: Biometric Consent */}
            <div className="module-card" onClick={() => setActiveModal('privacy')}>
              <div className="module-icon-wrap icon-emerald">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="module-svg">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                </svg>
              </div>
              <div className="module-text">
                <h4>Biometric Privacy</h4>
                <p>End-to-end encrypted storage, TELUS strict data custody, and participant rights.</p>
              </div>
            </div>

            {/* Module 4: Support */}
            <div className="module-card" onClick={() => setActiveModal('support')}>
              <div className="module-icon-wrap icon-purple">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="module-svg">
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
              </div>
              <div className="module-text">
                <h4>Operations Support</h4>
                <p>Direct assistance for validation issues, re-captures, or technical inquiries.</p>
              </div>
            </div>
          </div>
        </section>

        {/* 5. Trust & Compliance Footer Banner */}
        <footer className="imaginary-footer">
          <div className="trust-badges-row">
            <span className="trust-badge">🛡️ 256-Bit TLS Encryption</span>
            <span className="trust-badge">⚖️ PIPEDA Certified</span>
            <span className="trust-badge">🏢 Frinksyn • TELUS Digital</span>
          </div>
          <p className="footer-disclaimer">
            Imaginary TrueFace Age Synthesis Platform. All biometrics collected strictly for longitudinal age synthesis research under international ethics agreements.
          </p>
        </footer>
      </main>

      {/* Interactive Modals */}
      {activeModal && (
        <div className="imaginary-modal-backdrop" onClick={() => setActiveModal(null)}>
          <div className="imaginary-modal-dialog" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header-bar">
              <span className="modal-badge">IMAGINARY PORTAL</span>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setActiveModal(null)}
                aria-label="Close"
              >
                ✕
              </button>
            </div>

            {/* Quick Start Modal */}
            {activeModal === 'quick_start' && (
              <div className="modal-inner">
                <div className="modal-icon-header">📸</div>
                <h3>Start Verification Capture</h3>
                <p>Please enter your participant name to initialize your submission package:</p>
                <div className="modal-form-stack">
                  <input
                    type="text"
                    placeholder="Enter Candidate Name"
                    value={quickInputName}
                    onChange={(e) => setQuickInputName(e.target.value)}
                    className="modal-input"
                  />
                  <button
                    type="button"
                    className="modal-btn-primary"
                    onClick={() => {
                      if (quickInputName.trim()) {
                        handleStartCapture(quickInputName.trim());
                      }
                    }}
                    disabled={!quickInputName.trim()}
                  >
                    Launch Camera Capture →
                  </button>
                  <button
                    type="button"
                    className="modal-btn-secondary"
                    onClick={() => {
                      setActiveModal(null);
                      navigate('/login');
                    }}
                  >
                    Sign In with Existing Account
                  </button>
                </div>
              </div>
            )}

            {/* Guidelines Modal */}
            {activeModal === 'guidelines' && (
              <div className="modal-inner">
                <div className="modal-icon-header">📋</div>
                <h3>Photo Capture Standards</h3>
                <div className="guidelines-list">
                  <div className="guideline-item">
                    <strong>1. Live Selfies (Step 1)</strong>
                    <p>Center face in the oval guide. At least 1 of your selfies must be taken without spectacles/glasses. Cooldown timer ensures background diversity.</p>
                  </div>
                  <div className="guideline-item">
                    <strong>2. Head Poses (Step 2)</strong>
                    <p>Match the on-screen target arrows. Directional poses (1-4) check standard yaw/pitch; Diagonal poses (5-8) require 15°–25° pitch + 20°–35° yaw.</p>
                  </div>
                  <div className="guideline-item">
                    <strong>3. Historical Photos (Step 3)</strong>
                    <p>Genuine retrospective photos from different life stages. Pick directly from device camera roll. No timing clauses or artificial delays.</p>
                  </div>
                </div>
                <button
                  type="button"
                  className="modal-btn-primary"
                  onClick={() => setActiveModal(null)}
                >
                  Understood
                </button>
              </div>
            )}

            {/* Privacy Modal */}
            {activeModal === 'privacy' && (
              <div className="modal-inner">
                <div className="modal-icon-header">🔒</div>
                <h3>Biometric Data Protection</h3>
                <p>Your privacy and identity security are paramount.</p>
                <div className="privacy-info-box">
                  <p>• Photos are stored on dedicated encrypted storage volumes.</p>
                  <p>• Data is utilized solely for age synthesis model research.</p>
                  <p>• No photos are indexed on public search engines or shared with unapproved third parties.</p>
                  <p>• Candidates may request full data withdrawal at any time via project operations.</p>
                </div>
                <button
                  type="button"
                  className="modal-btn-primary"
                  onClick={() => setActiveModal(null)}
                >
                  Accept & Close
                </button>
              </div>
            )}

            {/* Support Modal */}
            {activeModal === 'support' && (
              <div className="modal-inner">
                <div className="modal-icon-header">💬</div>
                <h3>Participant Operations Support</h3>
                <p>Need assistance with photo capture or validation review?</p>
                <div className="support-contact-box">
                  <p>📧 <strong>Email:</strong> support@frinksyn.com</p>
                  <p>⏱️ <strong>Operating Hours:</strong> Mon – Sat, 9:00 AM – 7:00 PM IST</p>
                  <p>💡 <strong>Tip:</strong> If mobile camera permissions are blocked, tap the lock icon in your browser address bar and enable Camera.</p>
                </div>
                <button
                  type="button"
                  className="modal-btn-primary"
                  onClick={() => setActiveModal(null)}
                >
                  Close Support
                </button>
              </div>
            )}

            {/* Profile Modal */}
            {activeModal === 'profile' && (
              <div className="modal-inner">
                <div className="modal-icon-header">👤</div>
                <h3>Candidate Profile</h3>
                <div className="profile-details-box">
                  <div className="profile-row">
                    <span className="profile-key">Name:</span>
                    <span className="profile-val">{userName}</span>
                  </div>
                  <div className="profile-row">
                    <span className="profile-key">Project:</span>
                    <span className="profile-val">Longitudinal Age Progression</span>
                  </div>
                  <div className="profile-row">
                    <span className="profile-key">Status:</span>
                    <span className="profile-val val-active">Session Active</span>
                  </div>
                </div>
                <div className="modal-form-stack" style={{ marginTop: '1.25rem' }}>
                  <button
                    type="button"
                    className="modal-btn-primary"
                    onClick={() => {
                      setActiveModal(null);
                      handleStartCapture(userName);
                    }}
                  >
                    Go to Verification Capture
                  </button>
                  <button
                    type="button"
                    className="modal-btn-secondary"
                    onClick={() => {
                      setActiveModal(null);
                      handleViewDashboard();
                    }}
                  >
                    View My Submissions
                  </button>
                  <button
                    type="button"
                    className="modal-btn-danger"
                    onClick={handleLogout}
                  >
                    Sign Out
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default FrontPage;
