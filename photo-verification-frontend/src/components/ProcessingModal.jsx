import React from 'react';
import './ProcessingModal.css';

export default function ProcessingModal({
  isOpen,
  title = "Processing Photo",
  stage = "validation",
  current = 1,
  total = 1,
  fileName = "",
  percent = 50,
  phase = 2
}) {
  if (!isOpen) return null;

  const getPhaseText = () => {
    if (phase === 1) return "Transmitting high-resolution image data...";
    if (phase === 2) return "Evaluating facial geometry, pose, and illumination...";
    if (phase === 3) return "Validating EXIF metadata and date clause compliance...";
    return "Finalizing verification record...";
  };

  const steps = [
    { id: 1, label: "Upload & Ingest", desc: "Secure transmission" },
    { id: 2, label: "Biometric Quality", desc: "Face, lighting & sharpness" },
    { id: 3, label: "EXIF & Date Check", desc: "Integrity & uniqueness" }
  ];

  return (
    <div className="processing-modal-backdrop" role="dialog" aria-modal="true">
      <div className="processing-modal-card">
        {/* Glowing animated scanner container */}
        <div className="scanner-container">
          <div className="scanner-radar-pulse" />
          <div className="scanner-glow-ring">
            <svg className="scanner-circle-svg" viewBox="0 0 100 100">
              <circle
                className="scanner-circle-bg"
                cx="50"
                cy="50"
                r="42"
              />
              <circle
                className="scanner-circle-progress"
                cx="50"
                cy="50"
                r="42"
                style={{
                  strokeDasharray: 264,
                  strokeDashoffset: 264 - (264 * Math.min(100, Math.max(5, percent))) / 100
                }}
              />
            </svg>
            <div className="scanner-center-icon">
              <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
                <circle cx="12" cy="13" r="4" />
              </svg>
            </div>
          </div>
        </div>

        {/* Header information */}
        <div className="processing-header">
          <span className="processing-badge">
            <span className="pulsing-dot" /> Automated AI Verification
          </span>
          <h3 className="processing-title">{title}</h3>
          {total > 1 ? (
            <p className="processing-batch-counter">
              Processing item <strong>{current}</strong> of <strong>{total}</strong>
              {fileName && <span className="processing-file-tag"> ({fileName})</span>}
            </p>
          ) : (
            fileName && <p className="processing-file-tag">{fileName}</p>
          )}
        </div>

        {/* Multi-step progress pipeline */}
        <div className="processing-steps-row">
          {steps.map((s) => {
            const isCompleted = phase > s.id;
            const isCurrent = phase === s.id;
            return (
              <div key={s.id} className={`step-node ${isCompleted ? 'is-complete' : ''} ${isCurrent ? 'is-active' : ''}`}>
                <div className="step-circle">
                  {isCompleted ? (
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3">
                      <polyline points="20 6 9 17 4 12" />
                    </svg>
                  ) : (
                    <span>{s.id}</span>
                  )}
                </div>
                <div className="step-labels">
                  <span className="step-title">{s.label}</span>
                  <span className="step-desc">{s.desc}</span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Progress bar */}
        <div className="processing-progress-bar-wrap">
          <div className="progress-bar-track">
            <div
              className="progress-bar-fill"
              style={{ width: `${Math.min(100, Math.max(8, percent))}%` }}
            />
          </div>
          <div className="progress-percent-row">
            <span className="progress-phase-text">{getPhaseText()}</span>
            <span className="progress-percent-val">{Math.round(percent)}%</span>
          </div>
        </div>

        {/* Security & reassurance note */}
        <div className="processing-footer-note">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#64748b" strokeWidth="2">
            <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
          </svg>
          <span>End-to-end encrypted biometric processing. Please do not close or refresh this tab.</span>
        </div>
      </div>
    </div>
  );
}
