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
  const [fillLight, setFillLight] = useState(true);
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

      // If completing a selfie and more selfies remain, activate 60s cooldown
      const isSelfie = (stage === 'Present_Neutral' || stage === 'present');
      if (isSelfie && (currentCount + 1) < maxCount) {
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
        maxWidth: '560px',
        backgroundColor: '#0f172a',
        borderRadius: '20px',
        border: '1px solid #334155',
        overflow: 'hidden',
        boxShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.5)',
        display: 'flex',
        flexDirection: 'column'
      }}>
        {/* Top Header Bar */}
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '0.9rem 1.25rem',
          borderBottom: '1px solid #1e293b',
          backgroundColor: '#0f172a'
        }}>
          <div>
            <div style={{ fontSize: '0.8rem', fontWeight: 700, color: '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              {isSelfieStage
                ? `Selfie Verification • Photo ${currentCount + 1} of ${maxCount}`
                : `${stage === 'Pose_Variation_B' ? 'Pose Variation B (Diagonal)' : 'Pose Variation A (Cardinal)'} • Pose ${poseNumber} of 8`}
            </div>
            <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#f8fafc', marginTop: '0.1rem' }}>
              {title}
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'rgba(255, 255, 255, 0.1)',
              border: 'none',
              color: '#94a3b8',
              width: '36px',
              height: '36px',
              borderRadius: '50%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              cursor: 'pointer',
              fontSize: '1.25rem',
              transition: 'background 0.2s ease'
            }}
            title="Close Camera"
          >
            ✕
          </button>
        </div>

        {/* Guidance Prompt Card (Selfies variation guide) */}
        {selfiePrompt && (
          <div style={{
            backgroundColor: selfiePrompt.noGlasses ? 'rgba(245, 158, 11, 0.12)' : 'rgba(34, 197, 94, 0.12)',
            borderBottom: `1px solid ${selfiePrompt.noGlasses ? '#f59e0b' : '#22c55e'}`,
            padding: '0.65rem 1.25rem',
            display: 'flex',
            alignItems: 'center',
            gap: '0.75rem'
          }}>
            <span style={{ fontSize: '1.4rem' }}>
              {selfiePrompt.noGlasses ? '👓❌' : '📸'}
            </span>
            <div>
              <div style={{ fontSize: '0.85rem', fontWeight: 700, color: selfiePrompt.noGlasses ? '#fef08a' : '#86efac' }}>
                {selfiePrompt.text}
              </div>
              <div style={{ fontSize: '0.72rem', color: '#cbd5e1' }}>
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
                Selfie #{currentCount} Captured!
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

          {/* Screen Fill Light / Ring Glow to eliminate low-light camera noise */}
          {fillLight && (
            <div style={{
              position: 'absolute',
              inset: 0,
              boxShadow: 'inset 0 0 70px 30px rgba(255, 255, 255, 0.9)',
              pointerEvents: 'none',
              zIndex: 150,
              border: '6px solid #ffffff'
            }} />
          )}

          {/* Shutter Capture Flash */}
          {capturedFlash && (
            <div style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: 'rgba(255, 255, 255, 0.85)',
              zIndex: 200,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '3rem',
              color: '#16a34a',
              fontWeight: 'bold',
              transition: 'opacity 0.3s ease'
            }}>
              ✓
            </div>
          )}
        </div>

        {/* Bottom Controls */}
        <div style={{
          padding: '1rem 1.25rem calc(1rem + env(safe-area-inset-bottom, 0px)) 1.25rem',
          backgroundColor: '#0f172a',
          borderTop: '1px solid #1e293b',
          display: 'flex',
          flexDirection: 'column',
          gap: '0.75rem'
        }}>
          <div style={{ display: 'flex', gap: '0.75rem' }}>
            {/* Camera Switch button (for mobile phones) */}
            <button
              onClick={toggleCameraFacing}
              type="button"
              disabled={cooldownSeconds > 0}
              style={{
                padding: '0.8rem 1rem',
                backgroundColor: '#1e293b',
                color: '#f8fafc',
                border: '1px solid #334155',
                borderRadius: '10px',
                fontSize: '0.85rem',
                fontWeight: 600,
                cursor: cooldownSeconds > 0 ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '0.4rem',
                flexShrink: 0
              }}
              title="Switch Camera"
            >
              🔄 Flip
            </button>

            {/* Screen Fill Light button for brightening face in dim indoor rooms */}
            <button
              onClick={() => setFillLight(prev => !prev)}
              type="button"
              disabled={cooldownSeconds > 0}
              style={{
                padding: '0.8rem 1rem',
                backgroundColor: fillLight ? '#fef08a' : '#1e293b',
                color: fillLight ? '#854d0e' : '#f8fafc',
                border: fillLight ? '1px solid #facc15' : '1px solid #334155',
                borderRadius: '10px',
                fontSize: '0.85rem',
                fontWeight: 700,
                cursor: cooldownSeconds > 0 ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '0.4rem',
                flexShrink: 0
              }}
              title="Screen Fill Light to eliminate dim noise"
            >
              {fillLight ? '💡 Light ON' : '💡 Light'}
            </button>

            {/* Shutter Button - Always visible so user can take picture any time */}
            <button
              onClick={triggerManualCapture}
              disabled={isProcessing || cooldownSeconds > 0}
              type="button"
              style={{
                flex: 1,
                padding: '0.95rem 1.5rem',
                backgroundColor: overlayState === 'HOLDING' ? '#16a34a' : '#2563eb',
                color: '#ffffff',
                border: overlayState === 'HOLDING' ? '2px solid #86efac' : 'none',
                borderRadius: '12px',
                fontSize: '1.05rem',
                fontWeight: 800,
                cursor: (isProcessing || cooldownSeconds > 0) ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '0.6rem',
                boxShadow: overlayState === 'HOLDING'
                  ? '0 0 20px rgba(34, 197, 94, 0.6)'
                  : '0 4px 14px rgba(37, 99, 235, 0.4)',
                animation: overlayState === 'HOLDING' ? 'pulse 1.5s infinite' : 'none',
                transition: 'all 0.2s ease'
              }}
            >
              {isProcessing
                ? '⚡ Saving Photo...'
                : (overlayState === 'HOLDING'
                  ? '📸 Take Picture (Aligned)'
                  : '📸 Take Picture')}
            </button>
          </div>

          {/* Helper hint below button */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.78rem', color: '#94a3b8' }}>
            <span>
              {overlayState === 'HOLDING'
                ? '✅ Angle Matched! Ready to capture.'
                : (overlayState === 'TOO_FAR'
                  ? '🟠 Come closer to the camera'
                  : (overlayState === 'SAME_BACKGROUND'
                    ? '🔴 Change background location'
                    : '💡 Align face for optimal verification'))}
            </span>
            <span style={{ color: '#64748b' }}>HD Native (≥128 KB)</span>
          </div>
        </div>
      </div>
    </div>
  );
}
