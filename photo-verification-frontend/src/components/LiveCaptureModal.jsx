import React, { useState, useEffect, useRef, useCallback } from 'react';
import Webcam from 'react-webcam';
import PoseOverlay from '../capture/PoseOverlay';
import { useFacePose } from '../capture/useFacePose';
import { useAutoCapture } from '../capture/useAutoCapture';
import { SELFIE_PROMPTS } from '../capture/overlayConfig';

export default function LiveCaptureModal({
  isOpen,
  onClose,
  onCapture,
  stage = 'Present_Neutral', // 'Present_Neutral' (present), 'Pose_Variation_A' (post_a), 'Pose_Variation_B' (post_b)
  poseNumber = 1,
  currentCount = 0,
  maxCount = 5,
  title = "Live Camera Capture",
  description = "Align your face in the oval to capture"
}) {
  const webcamRef = useRef(null);
  const [facingMode, setFacingMode] = useState('user');
  const [fillLight, setFillLight] = useState(false);
  const [capturedFlash, setCapturedFlash] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const [cameraError, setCameraError] = useState(null);
  const [retryKey, setRetryKey] = useState(0);

  const lastBackgroundEdgesRef = useRef(null);
  const { poseState, detectInVideo } = useFacePose();

  // Run face tracking loop when camera modal is active and not cooling down
  useEffect(() => {
    if (!isOpen || cooldownSeconds > 0) return;

    let isMounted = true;
    const interval = setInterval(() => {
      if (!isMounted) return;
      if (webcamRef.current?.video && webcamRef.current.video.readyState === 4) {
        detectInVideo(webcamRef.current.video, stage, poseNumber);
      }
    }, 140); // Fast 7 fps evaluation

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [isOpen, stage, poseNumber, cooldownSeconds, detectInVideo]);

  // 60-second cooldown timer between consecutive selfies
  useEffect(() => {
    if (cooldownSeconds <= 0) return;

    const timer = setInterval(() => {
      setCooldownSeconds(prev => {
        if (prev <= 1) {
          clearInterval(timer);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(timer);
  }, [cooldownSeconds]);

  const handleCaptureResult = useCallback(async (result) => {
    if (!result || !result.blob || isProcessing) return;
    setIsProcessing(true);
    setCapturedFlash(true);

    // Save edge features for background difference validation on next selfie
    if (result.edgeFeatures) {
      lastBackgroundEdgesRef.current = result.edgeFeatures;
    }

    try {
      const file = new File([result.blob], `live_capture_${stage}_${poseNumber || Date.now()}.jpg`, {
        type: 'image/jpeg'
      });

      // Pass captured file and metadata to parent handler
      if (onCapture) {
        await onCapture(file, {
          width: result.width,
          height: result.height,
          capturedAt: result.capturedAt
        });
      }

      // If completing a selfie or pose variation and more photos remain, activate 60s cooldown
      const isLiveStage = (
        stage === 'Present_Neutral' || stage === 'present' ||
        stage === 'Pose_Variation_A' || stage === 'post_a' ||
        stage === 'Pose_Variation_B' || stage === 'post_b'
      );
      if (isLiveStage && (currentCount + 1) < maxCount) {
        setCooldownSeconds(60);
      }
    } catch (err) {
      console.error("Capture processing error:", err);
    } finally {
      setTimeout(() => {
        setCapturedFlash(false);
        setIsProcessing(false);
      }, 700);
    }
  }, [stage, poseNumber, currentCount, maxCount, isProcessing, onCapture]);

  const isSelfieStage = (stage === 'Present_Neutral' || stage === 'present');

  const { state: overlayState, holdProgress, qualityWarning, triggerManualCapture } = useAutoCapture({
    isAligned: poseState.isAligned,
    faceDetected: poseState.faceDetected,
    faceBox: poseState.faceBox,
    videoRef: webcamRef,
    lastBackgroundEdges: lastBackgroundEdgesRef.current,
    isSelfieStage,
    onCaptureResult: handleCaptureResult,
    onPreCapture: () => setCapturedFlash(true),
    enabled: isOpen && !isProcessing && cooldownSeconds === 0
  });

  // Auto-close modal when maxCount is reached
  useEffect(() => {
    if (isOpen && maxCount > 0 && currentCount >= maxCount) {
      const timer = setTimeout(() => {
        onClose();
      }, 1000);
      return () => clearTimeout(timer);
    }
  }, [isOpen, currentCount, maxCount, onClose]);

  if (!isOpen) return null;

  // Active prompt logic for Selfie variations
  const selfiePrompt = isSelfieStage
    ? SELFIE_PROMPTS[Math.min(currentCount, 5)]
    : null;

  const toggleCameraFacing = () => {
    setFacingMode(prev => (prev === 'user' ? 'environment' : 'user'));
  };

  return (
    <div style={{
      position: 'fixed',
      inset: 0,
      zIndex: 99999,
      backgroundColor: 'rgba(15, 23, 42, 0.95)',
      backdropFilter: 'blur(10px)',
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      padding: '0.75rem',
      boxSizing: 'border-box'
    }}>
      {/* Modal Container */}
      <div style={{
        position: 'relative',
        width: '100%',
        maxWidth: '480px',
        backgroundColor: '#0b1120',
        borderRadius: '24px',
        border: '1px solid rgba(148, 163, 184, 0.18)',
        overflow: 'hidden',
        boxShadow: '0 25px 60px -15px rgba(0, 0, 0, 0.75)',
        display: 'flex',
        flexDirection: 'column'
      }}>
        {/* Top Header Bar */}
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '0.85rem 1.15rem',
          borderBottom: '1px solid rgba(148, 163, 184, 0.12)',
          backgroundColor: '#0b1120'
        }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.15rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <span style={{
                fontSize: '0.68rem',
                fontWeight: 700,
                color: '#38bdf8',
                backgroundColor: 'rgba(56, 189, 248, 0.12)',
                border: '1px solid rgba(56, 189, 248, 0.25)',
                padding: '0.15rem 0.5rem',
                borderRadius: '999px',
                textTransform: 'uppercase',
                letterSpacing: '0.06em'
              }}>
                {isSelfieStage
                  ? `Selfie ${currentCount + 1} of ${maxCount}`
                  : `${stage === 'Pose_Variation_B' ? 'Pose B' : 'Pose A'} • ${poseNumber} of 8`}
              </span>
            </div>
            <div style={{ fontSize: '1rem', fontWeight: 700, color: '#f8fafc', letterSpacing: '-0.01em' }}>
              {title}
            </div>
          </div>
          <button
            onClick={onClose}
            type="button"
            style={{
              background: 'rgba(255, 255, 255, 0.08)',
              border: '1px solid rgba(255, 255, 255, 0.1)',
              color: '#cbd5e1',
              width: '34px',
              height: '34px',
              borderRadius: '50%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              cursor: 'pointer',
              transition: 'background 0.2s ease'
            }}
            title="Close Camera"
            aria-label="Close Camera"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        {/* Guidance Prompt Card (Selfies variation guide) */}
        {selfiePrompt && (
          <div style={{
            backgroundColor: selfiePrompt.noGlasses ? 'rgba(245, 158, 11, 0.08)' : 'rgba(16, 185, 129, 0.08)',
            borderBottom: `1px solid ${selfiePrompt.noGlasses ? 'rgba(245, 158, 11, 0.3)' : 'rgba(16, 185, 129, 0.25)'}`,
            padding: '0.6rem 1.15rem',
            display: 'flex',
            alignItems: 'center',
            gap: '0.65rem'
          }}>
            <div style={{
              width: '30px',
              height: '30px',
              borderRadius: '8px',
              backgroundColor: selfiePrompt.noGlasses ? 'rgba(245, 158, 11, 0.15)' : 'rgba(16, 185, 129, 0.15)',
              color: selfiePrompt.noGlasses ? '#fbbf24' : '#34d399',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0
            }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
                <circle cx="12" cy="13" r="4" />
              </svg>
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '0.82rem', fontWeight: 700, color: selfiePrompt.noGlasses ? '#fde68a' : '#6ee7b7', lineHeight: 1.25 }}>
                {selfiePrompt.text}
              </div>
              <div style={{ fontSize: '0.7rem', color: '#94a3b8', marginTop: '0.1rem' }}>
                {selfiePrompt.noGlasses ? 'Please remove your glasses for this capture' : 'Change clothing, lighting or room between captures'}
              </div>
            </div>
          </div>
        )}

        {/* Responsive Camera Viewport */}
        <div style={{
          position: 'relative',
          width: '100%',
          height: 'min(64vh, 480px)',
          backgroundColor: '#000000',
          overflow: 'hidden',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center'
        }}>
          {/* Webcam View */}
          <Webcam
            key={`${facingMode}-${retryKey}`}
            ref={webcamRef}
            audio={false}
            screenshotFormat="image/jpeg"
            screenshotQuality={0.98}
            videoConstraints={{
              facingMode: { ideal: facingMode },
              width: { ideal: 2400, max: 3000 },
              height: { ideal: 3200, max: 4000 },
              aspectRatio: { ideal: 3 / 4 },
              advanced: [{ focusMode: 'continuous' }, { exposureMode: 'continuous' }, { whiteBalanceMode: 'continuous' }]
            }}
            onUserMedia={(stream) => {
              setCameraError(null);
              // Attempt to apply hardware focus and sharpness constraints if supported
              try {
                const track = stream?.getVideoTracks?.()[0];
                if (track && track.applyConstraints) {
                  const capabilities = track.getCapabilities ? track.getCapabilities() : {};
                  const advancedConstraints = {};
                  if (capabilities.focusMode && capabilities.focusMode.includes('continuous')) {
                    advancedConstraints.focusMode = 'continuous';
                  }
                  if (capabilities.exposureMode && capabilities.exposureMode.includes('continuous')) {
                    advancedConstraints.exposureMode = 'continuous';
                  }
                  if (capabilities.whiteBalanceMode && capabilities.whiteBalanceMode.includes('continuous')) {
                    advancedConstraints.whiteBalanceMode = 'continuous';
                  }
                  if (Object.keys(advancedConstraints).length > 0) {
                    track.applyConstraints({ advanced: [advancedConstraints] }).catch(() => {});
                  }
                }
              } catch (e) {
                // Ignore constraint errors if not supported by hardware
              }
            }}
            onUserMediaError={(err) => {
              console.error("Camera access error:", err);
              setCameraError(err);
            }}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              transform: facingMode === 'user' ? 'scaleX(-1)' : 'none'
            }}
          />

          {/* Camera Access Error / Permission Prompt */}
          {cameraError && (
            <div style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: '#0f172a',
              zIndex: 300,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '1.5rem',
              textAlign: 'center',
              color: '#f8fafc'
            }}>
              <div style={{ fontSize: '2.5rem', marginBottom: '0.75rem' }}>📷⚠️</div>
              <h4 style={{ margin: '0 0 0.5rem 0', fontSize: '1.1rem', fontWeight: 800 }}>Camera Access Required</h4>
              <p style={{ margin: '0 0 1.25rem 0', fontSize: '0.85rem', color: '#94a3b8', maxWidth: '340px', lineHeight: 1.4 }}>
                Please allow camera permission in your browser or switch to standard camera resolution.
              </p>
              <div style={{ display: 'flex', gap: '0.75rem' }}>
                <button
                  type="button"
                  onClick={() => {
                    setCameraError(null);
                    setRetryKey(k => k + 1);
                  }}
                  style={{
                    background: '#2563eb',
                    color: '#ffffff',
                    border: 'none',
                    padding: '0.65rem 1.25rem',
                    borderRadius: '8px',
                    fontWeight: 700,
                    cursor: 'pointer'
                  }}
                >
                  🔄 Retry Camera
                </button>
                <button
                  type="button"
                  onClick={toggleCameraFacing}
                  style={{
                    background: '#334155',
                    color: '#ffffff',
                    border: 'none',
                    padding: '0.65rem 1.25rem',
                    borderRadius: '8px',
                    fontWeight: 700,
                    cursor: 'pointer'
                  }}
                >
                  Switch Lens
                </button>
              </div>
            </div>
          )}

          {/* 6-Layer Guidance Overlay */}
          {cooldownSeconds === 0 && (
            <PoseOverlay
              state={overlayState}
              pose={poseState}
              target={stage === 'present' ? 'Present_Neutral' : stage}
              poseNumber={poseNumber}
              holdProgress={holdProgress}
              qualityWarning={qualityWarning}
              activePromptText={selfiePrompt?.text}
            />
          )}

          {/* 60-Second Cooldown Countdown Overlay */}
          {cooldownSeconds > 0 && (
            <div style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: 'rgba(15, 23, 42, 0.96)',
              zIndex: 150,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '2rem',
              textAlign: 'center'
            }}>
              <div style={{
                width: '90px',
                height: '90px',
                borderRadius: '50%',
                border: '4px solid #38bdf8',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: '2rem',
                fontWeight: 800,
                color: '#38bdf8',
                marginBottom: '1.25rem',
                boxShadow: '0 0 20px rgba(56, 189, 248, 0.3)'
              }}>
                {cooldownSeconds}s
              </div>

              <h3 style={{ color: '#f8fafc', fontSize: '1.25rem', fontWeight: 800, margin: '0 0 0.5rem 0' }}>
                {isSelfieStage ? `Selfie #${currentCount} Captured!` : `Pose #${poseNumber} Captured!`}
              </h3>

              <p style={{ color: '#fcd34d', fontSize: '0.95rem', fontWeight: 700, margin: '0 0 0.5rem 0', maxWidth: '380px' }}>
                Please change your clothing, hairstyle, or move to a different room.
              </p>

              <p style={{ color: '#94a3b8', fontSize: '0.8rem', margin: '0 0 1.5rem 0', maxWidth: '340px' }}>
                A 60-second cooldown is required to ensure diverse lighting and backgrounds.
              </p>

              <button
                type="button"
                onClick={() => setCooldownSeconds(0)}
                style={{
                  background: 'rgba(255, 255, 255, 0.1)',
                  border: '1px solid #475569',
                  color: '#94a3b8',
                  padding: '0.45rem 1rem',
                  borderRadius: '8px',
                  fontSize: '0.75rem',
                  cursor: 'pointer'
                }}
              >
                Skip Cooldown (Testing)
              </button>
            </div>
          )}

          {/* Screen Fill Light / Sleek Ring Glow (non-obscuring) */}
          {fillLight && (
            <div style={{
              position: 'absolute',
              inset: 0,
              boxShadow: 'inset 0 0 28px 6px rgba(255, 255, 255, 0.35)',
              pointerEvents: 'none',
              zIndex: 150,
              border: '3px solid rgba(255, 255, 255, 0.85)'
            }} />
          )}

          {/* Sleek Translucent Capture Confirmation */}
          {capturedFlash && (
            <div style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: 'rgba(11, 17, 32, 0.55)',
              backdropFilter: 'blur(4px)',
              zIndex: 200,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '0.5rem',
              transition: 'opacity 0.25s ease'
            }}>
              <div style={{
                width: '56px',
                height: '56px',
                borderRadius: '50%',
                backgroundColor: '#16a34a',
                color: '#ffffff',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                boxShadow: '0 8px 24px rgba(22, 163, 74, 0.45)'
              }}>
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              </div>
              <span style={{ color: '#f8fafc', fontSize: '0.85rem', fontWeight: 700 }}>
                {isProcessing ? 'Saving photo...' : 'Captured'}
              </span>
            </div>
          )}
        </div>

        {/* Bottom Controls */}
        <div style={{
          padding: '0.9rem 1.15rem calc(0.9rem + env(safe-area-inset-bottom, 0px)) 1.15rem',
          backgroundColor: '#0b1120',
          borderTop: '1px solid rgba(148, 163, 184, 0.12)',
          display: 'flex',
          flexDirection: 'column',
          gap: '0.65rem'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            {/* Camera Switch button */}
            <button
              onClick={toggleCameraFacing}
              type="button"
              disabled={cooldownSeconds > 0}
              style={{
                height: '46px',
                padding: '0 0.85rem',
                backgroundColor: 'rgba(30, 41, 59, 0.9)',
                color: '#e2e8f0',
                border: '1px solid rgba(148, 163, 184, 0.2)',
                borderRadius: '12px',
                fontSize: '0.8rem',
                fontWeight: 600,
                cursor: cooldownSeconds > 0 ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '0.4rem',
                flexShrink: 0,
                whiteSpace: 'nowrap'
              }}
              title="Switch Camera"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                <path d="M11 19H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5" />
                <path d="M13 5h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-5" />
                <circle cx="12" cy="12" r="3" />
              </svg>
              <span>Flip</span>
            </button>

            {/* Primary Shutter Button */}
            <button
              onClick={triggerManualCapture}
              disabled={isProcessing || cooldownSeconds > 0}
              type="button"
              style={{
                flex: 1,
                height: '46px',
                padding: '0 1.15rem',
                background: isProcessing
                  ? '#1d4ed8'
                  : (overlayState === 'HOLDING'
                    ? 'linear-gradient(135deg, #16a34a, #15803d)'
                    : 'linear-gradient(135deg, #2563eb, #1d4ed8)'),
                color: '#ffffff',
                border: overlayState === 'HOLDING' ? '1.5px solid #86efac' : '1px solid rgba(255,255,255,0.12)',
                borderRadius: '12px',
                fontSize: '0.92rem',
                fontWeight: 700,
                cursor: (isProcessing || cooldownSeconds > 0) ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '0.5rem',
                whiteSpace: 'nowrap',
                boxShadow: overlayState === 'HOLDING'
                  ? '0 0 20px rgba(34, 197, 94, 0.5)'
                  : '0 4px 14px rgba(37, 99, 235, 0.35)',
                transition: 'all 0.2s ease'
              }}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
                <circle cx="12" cy="13" r="4" />
              </svg>
              <span>
                {isProcessing
                  ? 'Saving Photo...'
                  : (overlayState === 'HOLDING' ? 'Capture (Aligned)' : 'Capture Photo')}
              </span>
            </button>

            {/* Screen Fill Light toggle */}
            <button
              onClick={() => setFillLight(prev => !prev)}
              type="button"
              disabled={cooldownSeconds > 0}
              style={{
                height: '46px',
                padding: '0 0.85rem',
                backgroundColor: fillLight ? 'rgba(250, 204, 21, 0.16)' : 'rgba(30, 41, 59, 0.9)',
                color: fillLight ? '#fde047' : '#e2e8f0',
                border: fillLight ? '1px solid rgba(250, 204, 21, 0.5)' : '1px solid rgba(148, 163, 184, 0.2)',
                borderRadius: '12px',
                fontSize: '0.8rem',
                fontWeight: 600,
                cursor: cooldownSeconds > 0 ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '0.4rem',
                flexShrink: 0,
                whiteSpace: 'nowrap'
              }}
              title="Toggle Screen Fill Light"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="5" />
                <line x1="12" y1="1" x2="12" y2="3" />
                <line x1="12" y1="21" x2="12" y2="23" />
                <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
                <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
                <line x1="1" y1="12" x2="3" y2="12" />
                <line x1="21" y1="12" x2="23" y2="12" />
                <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
                <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
              </svg>
              <span>{fillLight ? 'Light ON' : 'Light'}</span>
            </button>
          </div>

          {/* Clean single-line status bar */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.74rem', color: '#94a3b8', gap: '0.5rem' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              <span style={{
                width: '7px',
                height: '7px',
                borderRadius: '50%',
                backgroundColor: overlayState === 'HOLDING' ? '#22c55e' : (overlayState === 'TOO_FAR' ? '#f59e0b' : (overlayState === 'SAME_BACKGROUND' ? '#ef4444' : '#38bdf8')),
                flexShrink: 0
              }} />
              {overlayState === 'HOLDING'
                ? 'Angle matched — ready to capture'
                : (overlayState === 'TOO_FAR'
                  ? 'Move slightly closer to camera'
                  : (overlayState === 'SAME_BACKGROUND'
                    ? 'Change background location'
                    : 'Align face inside the guide'))}
            </span>
            <span style={{ color: '#64748b', whiteSpace: 'nowrap', flexShrink: 0 }}>HD • ≥128 KB</span>
          </div>
        </div>
      </div>
    </div>
  );
}
