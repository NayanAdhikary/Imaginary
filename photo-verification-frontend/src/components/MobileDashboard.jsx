// components/MobileDashboard.jsx
import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiService } from '../services/api';
import './MobileDashboard.css';

const secondaryActions = [
  { id: 'submissions', label: 'My\nSubmissions', icon: '📂', desc: 'Track review status' },
  { id: 'identity', label: 'My Identity\nDetails', icon: '🪪', desc: 'Verified identity metadata' },
  { id: 'privacy', label: 'Consent &\nPrivacy', icon: '🔒', desc: 'Enterprise data rights' },
  { id: 'support', label: 'Help &\nSupport', icon: '💬', desc: 'Lighting & camera tips' }
];

export default function MobileDashboard() {
  const navigate = useNavigate();
  const [userName, setUserName] = useState(sessionStorage.getItem('userName') || '');
  const [userStatus, setUserStatus] = useState(null);
  const [activeModal, setActiveModal] = useState(null);

  useEffect(() => {
    const stored = sessionStorage.getItem('userName');
    if (stored) {
      setUserName(stored);
      apiService.getUserStatus(stored).then(data => {
        if (data) setUserStatus(data);
      }).catch(err => console.log('Status fetch error:', err));
    }
  }, []);

  // Compute live verification progress
  const validOld = userStatus?.old_photo_status?.photos?.filter(p => p.is_valid)?.length || 0;
  const validPresent = userStatus?.present_photo_status?.photos?.filter(p => p.is_valid)?.length || 0;
  const countPoseA = userStatus?.post_a_photo_status?.photos?.length || 0;
  const countPoseB = userStatus?.post_b_photo_status?.photos?.length || 0;
  const totalPoses = countPoseA + countPoseB;
  const completedTasks = Math.min(5, validPresent) + Math.min(4, countPoseA) + Math.min(4, countPoseB);
  const progressPercent = Math.min(100, Math.round((completedTasks / 13) * 100));

  let nextPrompt = 'Next: Upload Historical Photos (3 required)';
  let isComplete = false;

  if (userName) {
    if (validOld < 3) {
      nextPrompt = `Next: Historical Photo ${validOld + 1} of 3`;
    } else if (validPresent < 5) {
      nextPrompt = `Next: Upload Selfie ${validPresent + 1} of 5`;
    } else if (totalPoses < 8) {
      nextPrompt = `Next: Head Pose ${totalPoses + 1} of 8`;
    } else {
      nextPrompt = 'All verification requirements completed!';
      isComplete = true;
    }
  }

  const handlePrimaryClick = () => {
    if (userName) {
      navigate(`/upload/${encodeURIComponent(userName)}`);
    } else {
      navigate('/login');
    }
  };

  const handleActionClick = (actionId) => {
    if (actionId === 'submissions') {
      if (userName) {
        navigate(`/dashboard/${encodeURIComponent(userName)}`);
      } else {
        navigate('/login');
      }
    } else {
      setActiveModal(actionId);
    }
  };

  return (
    <div className="mobile-dashboard-container">
      <main className="dashboard-main-content">
        {/* Primary Action Card (Full Width Blue Hero Card) */}
        <div
          onClick={handlePrimaryClick}
          className="primary-action-card"
          role="button"
          tabIndex={0}
        >
          <div className="primary-card-top">
            <div>
              <div className={`primary-card-status-badge ${isComplete ? 'complete' : ''}`}>
                {isComplete ? '✓ Status: Completed' : userName ? 'Status: In Progress' : 'Biometric KYC Portal'}
              </div>
              <h2 className="primary-card-title">
                {userName ? 'Resume Verification' : 'Start Verification'}
              </h2>
              <p className="primary-card-subtitle">
                {userName ? nextPrompt : 'Sign in to start or resume your biometric KYC task'}
              </p>
            </div>
            <div className="primary-card-icon-pill">
              📸
            </div>
          </div>

          {userName && (
            <div className="primary-card-progress-bar">
              <div
                className="primary-card-progress-fill"
                style={{ width: `${Math.max(5, progressPercent)}%` }}
              />
            </div>
          )}
        </div>

        {/* Secondary Actions Section (2 Columns) */}
        <div className="section-heading-row">
          <h3 className="section-heading-title">Your Account & Controls</h3>
          {userName && (
            <span style={{ fontSize: '0.78rem', color: '#2563eb', fontWeight: 700 }}>
              {userName}
            </span>
          )}
        </div>

        <div className="secondary-actions-grid">
          {secondaryActions.map((action) => (
            <button
              key={action.id}
              type="button"
              onClick={() => handleActionClick(action.id)}
              className="action-tile-btn"
            >
              <div className="action-tile-icon-box">
                {action.icon}
              </div>
              <span className="action-tile-label">
                {action.label}
              </span>
            </button>
          ))}
        </div>

        {/* Trust, Security & Compliance Banner */}
        <div className="security-trust-box">
          <span className="security-lock-icon">🔒</span>
          <div className="security-trust-text">
            <strong>Enterprise KYC & Privacy Compliant:</strong> Biometric data is encrypted in transit and at rest. Used exclusively for authentic verification modeling.
          </div>
        </div>
      </main>

      {/* 1. Modal: My Identity Details */}
      {activeModal === 'identity' && (
        <div className="kyc-modal-overlay" onClick={() => setActiveModal(null)}>
          <div className="kyc-modal-content" onClick={e => e.stopPropagation()}>
            <button type="button" className="kyc-modal-close-btn" onClick={() => setActiveModal(null)}>&times;</button>
            <h3 className="kyc-modal-title">🪪 Identity Profile Details</h3>
            <p className="kyc-modal-desc">
              These demographic parameters are required for demographic verification standards.
            </p>
            <table className="kyc-info-table">
              <tbody>
                <tr>
                  <td>Candidate Name</td>
                  <td>{userStatus?.user?.name || userName || 'Not Signed In'}</td>
                </tr>
                <tr>
                  <td>Session ID</td>
                  <td>{userStatus?.user?.id ? `#${userStatus.user.id}` : '—'}</td>
                </tr>
                <tr>
                  <td>Date of Birth</td>
                  <td>{userStatus?.user?.dob || userStatus?.user?.date_of_birth || 'Verified in profile'}</td>
                </tr>
                <tr>
                  <td>Gender</td>
                  <td>{userStatus?.user?.gender || 'Specified in session'}</td>
                </tr>
                <tr>
                  <td>Capture Device OS</td>
                  <td>{userStatus?.user?.device_os || navigator.userAgent.includes('iPhone') ? 'iOS' : navigator.userAgent.includes('Android') ? 'Android' : 'Desktop'}</td>
                </tr>
                <tr>
                  <td>Status</td>
                  <td><span style={{ color: '#16a34a', fontWeight: 'bold' }}>Active Session</span></td>
                </tr>
              </tbody>
            </table>
            <button type="button" className="kyc-modal-primary-btn" onClick={() => setActiveModal(null)}>
              Close
            </button>
          </div>
        </div>
      )}

      {/* 2. Modal: Consent & Privacy */}
      {activeModal === 'privacy' && (
        <div className="kyc-modal-overlay" onClick={() => setActiveModal(null)}>
          <div className="kyc-modal-content" onClick={e => e.stopPropagation()}>
            <button type="button" className="kyc-modal-close-btn" onClick={() => setActiveModal(null)}>&times;</button>
            <h3 className="kyc-modal-title">🔒 Consent & Privacy Agreement</h3>
            <p className="kyc-modal-desc">
              Your biometric rights under PIPEDA and Canadian/International data protection standards:
            </p>
            <ul style={{ paddingLeft: '1.2rem', fontSize: '0.86rem', color: '#334155', lineHeight: 1.6, margin: '0 0 1.25rem 0' }}>
              <li><strong>Purpose Limitation:</strong> Captured facial photos and EXIF timestamps are strictly processed to validate age synthesis and 3D pose variation models.</li>
              <li><strong>Zero Commercial Resale:</strong> Biometric facial embeddings are never sold, rented, or distributed to third-party ad networks.</li>
              <li><strong>Right to Deletion:</strong> You may request full erasure of your submitted photos and verification records at any time by contacting our compliance officer.</li>
              <li><strong>Encryption Standard:</strong> AES-256 encryption applied at rest and TLS 1.3 in transit.</li>
            </ul>
            <button type="button" className="kyc-modal-primary-btn" onClick={() => setActiveModal(null)}>
              I Understand & Agree
            </button>
          </div>
        </div>
      )}

      {/* 3. Modal: Help & Support */}
      {activeModal === 'support' && (
        <div className="kyc-modal-overlay" onClick={() => setActiveModal(null)}>
          <div className="kyc-modal-content" onClick={e => e.stopPropagation()}>
            <button type="button" className="kyc-modal-close-btn" onClick={() => setActiveModal(null)}>&times;</button>
            <h3 className="kyc-modal-title">💬 Verification Help Center</h3>
            <p className="kyc-modal-desc">
              Follow these tips to ensure first-time acceptance with zero rejections:
            </p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.25rem' }}>
              <div style={{ background: '#f8fafc', padding: '0.75rem', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                <strong style={{ fontSize: '0.88rem', color: '#0f172a' }}>💡 Lighting Matters</strong>
                <p style={{ margin: '0.2rem 0 0', fontSize: '0.8rem', color: '#64748b' }}>Avoid backlighting or bright windows directly behind you. Position the light source in front of your face.</p>
              </div>
              <div style={{ background: '#f8fafc', padding: '0.75rem', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                <strong style={{ fontSize: '0.88rem', color: '#0f172a' }}>👓 Eyewear Requirements</strong>
                <p style={{ margin: '0.2rem 0 0', fontSize: '0.8rem', color: '#64748b' }}>Selfie 1 and at least 50% of your shots must be taken without glasses. Never wear tinted sunglasses.</p>
              </div>
              <div style={{ background: '#f8fafc', padding: '0.75rem', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                <strong style={{ fontSize: '0.88rem', color: '#0f172a' }}>🟢 The Green Oval</strong>
                <p style={{ margin: '0.2rem 0 0', fontSize: '0.8rem', color: '#64748b' }}>During live capture, hold your head still when the ring turns green. Auto-capture will trigger in 600ms.</p>
              </div>
            </div>
            <button type="button" className="kyc-modal-primary-btn" onClick={() => setActiveModal(null)}>
              Got It
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

