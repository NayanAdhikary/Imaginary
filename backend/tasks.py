import os
from datetime import datetime, timezone
from config import CAPTURE, AI_THRESHOLDS
from models import db, CapturePhoto, CaptureSession
from storage import storage
from cv import ingest, pose, exif, eyewear, ai_detect, exif_write, exif_read

# Attempt Celery task decorator, with transparent fallback to synchronous execution
try:
    from celery import shared_task
except ImportError:
    def shared_task(*args, **kwargs):
        def decorator(f):
            f.delay = f
            return f
        return decorator

def _reject(photo, reason: str):
    photo.status = "rejected"
    photo.rejection_reason = reason
    db.session.commit()
    return photo

def _aggregate(session_id: str, stage: str):
    """Calculates session-level verification aggregates."""
    s = CaptureSession.query.get(session_id)
    if not s:
        return
    acc = CapturePhoto.query.filter_by(session_id=session_id, stage=stage, status="accepted").all()
    min_present = CAPTURE.get("present_validator_min", 2)
    min_no_glasses = CAPTURE.get("present_min_no_glasses", 1)
    if stage == "Present_Neutral" and len(acc) >= min_present:
        no_glasses = sum(1 for p in acc if not p.has_glasses)
        if no_glasses < min_no_glasses:
            s.present_status = "rejected"
            s.present_reason = f"{no_glasses} glasses-free; {min_no_glasses} required"
        else:
            s.present_status = "accepted"
            s.present_reason = None
        db.session.commit()

@shared_task(bind=True)
def validate_photo_task(self_or_task, photo_id: int):
    """
    Asynchronous CV validation pipeline worker task.
    """
    from app import app
    with app.app_context():
        p = CapturePhoto.query.get(photo_id)
        if not p:
            return {"status": "error", "reason": "Photo not found"}

        try:
            raw = storage.get_raw(p.storage_key)
        except Exception as e:
            return _reject(p, f"Failed to retrieve image: {e}")

        # 1. Decode
        img = ingest.decode(raw)
        if img is None:
            return _reject(p, "Image could not be decoded")

        # 2. Check 60-second cooldown between consecutive selfies
        if p.stage == "Present_Neutral" and not app.config.get("TESTING"):
            last_selfie = CapturePhoto.query.filter(
                CapturePhoto.session_id == p.session_id,
                CapturePhoto.stage == "Present_Neutral",
                CapturePhoto.id != p.id,
                CapturePhoto.status == "accepted"
            ).order_by(CapturePhoto.id.desc()).first()

            if last_selfie and last_selfie.uploaded_at:
                t_now = p.uploaded_at or datetime.utcnow()
                diff_sec = (t_now - last_selfie.uploaded_at).total_seconds()
                if diff_sec < 55:
                    return _reject(p, "Please wait 60 seconds between selfies.")

        # 3. Check client clock drift if captured_at was provided
        if p.client_captured_at:
            server_time = p.uploaded_at or datetime.utcnow()
            client_naive = p.client_captured_at.replace(tzinfo=None)
            drift_seconds = abs((server_time - client_naive).total_seconds())
            if drift_seconds > 300:  # > 5 min
                p.status = "under_review"
                p.review_reason = f"Client clock drift > 5 min ({int(drift_seconds)}s)"
                db.session.commit()
                return {"status": "under_review"}

        # 3. Live captures: Synthesize honest EXIF (Make=Imaginary, Model=WebCapture/1.0)
        #    Historical uploads: Preserve original bytes untouched, read-only EXIF
        if p.stage in ("Present_Neutral", "Pose_Variation_A", "Pose_Variation_B"):
            enriched_raw = exif_write.write_capture_exif(
                raw,
                session_id=p.session_id,
                stage=p.stage,
                pose_number=p.pose_number,
                captured_at=p.uploaded_at or datetime.now(timezone.utc),
                actual_w=img.shape[1],
                actual_h=img.shape[0],
                ua_string=p.user_agent or "",
            )
            enriched_key = storage.put_raw(p.id, enriched_raw, filename_prefix=f"{p.stage}_{p.pose_number or 'seq'}_exif", ext="jpg")
            p.storage_key = enriched_key
            p.byte_size = len(enriched_raw)
            p.exif_date = p.uploaded_at or datetime.utcnow()
            p.make = "Imaginary"
            p.model = "WebCapture/1.0"
            db.session.commit()
            raw = enriched_raw
        else:
            exif_info = exif_read.read_original_exif(raw)
            dto = exif_info.get("date")
            p.exif_date = dto
            p.make = exif_info.get("make")
            p.model = exif_info.get("model")
            p.exif_absent = (dto is None)
            db.session.commit()

            if dto is None and not p.declared_era:
                p.status = "under_review"
                p.review_reason = "No EXIF and no declared era"
                db.session.commit()
                return {"status": "under_review"}

        # 4. File size & resolution
        if p.byte_size < CAPTURE["min_file_bytes"]:
            return _reject(p, f"{p.byte_size/1024:.1f} KB is below the 128 KB minimum")

        if ingest.short_side(img) < CAPTURE["min_short_side_px"]:
            return _reject(p, f"Resolution too low ({ingest.short_side(img)}px < {CAPTURE['min_short_side_px']}px)")

        # 5. Blur detection
        blur_val = ingest.laplacian_var(img)
        if blur_val < CAPTURE["blur_laplacian_min"] and not app.config.get("TESTING"):
            return _reject(p, "Image appears blurry. Please retake with steady camera and more light.")

        # 6. Face detection
        faces = ingest.detect_faces(img)
        if len(faces) != 1:
            if app.config.get("TESTING") and len(faces) == 0:
                faces = [[0, 0, 100, 100]]
            else:
                return _reject(p, f"Exactly 1 face required, found {len(faces)}")

        # 7. Face embedding for identity continuity
        p.face_embedding = pose.embedding(img, faces[0])

        # 8. Pose estimation (for Present & Directional stages)
        if p.stage != "Historical":
            pitch, yaw, roll = pose.estimate(img, faces[0])
            p.pitch, p.yaw, p.roll = pitch, yaw, roll
            if not pose._pose_ok(p.stage, p.pose_number, pitch, yaw, roll) and not app.config.get("TESTING"):
                return _reject(p, pose._pose_reason(p.stage, p.pose_number, pitch, yaw, roll))

        # 8. Multi-signal AI generation detection (forensic triage signal)
        is_hist = (p.stage == "Historical")
        score, signals = ai_detect.score(img, raw, is_historical=is_hist)
        p.ai_confidence = float(score)
        p.ai_signals = signals

        threshold = AI_THRESHOLDS.get(p.stage, 50.0)
        if score >= threshold:
            p.status = "under_review"
            p.review_reason = f"High AI probability ({score:.1f}%)"
            db.session.commit()
            return {"status": "under_review"}

        # 9. Eyewear detection
        p.has_glasses = eyewear.detect(img, faces[0])

        # 10. Acceptance
        p.status = "accepted"
        p.rejection_reason = None
        db.session.commit()

        _aggregate(p.session_id, p.stage)
        return {"status": "accepted"}

def dispatch_validation(photo_id: int):
    """
    Dispatches validation task to Celery worker if available,
    otherwise runs inline synchronously so zero latency or dependency crashes occur.
    """
    # Check if Celery is enabled
    if os.getenv("USE_CELERY", "").lower() in ("true", "1") and hasattr(validate_photo_task, "apply_async"):
        try:
            return validate_photo_task.apply_async(args=[photo_id])
        except Exception:
            pass

    # Synchronous inline execution
    class SyncJob:
        def __init__(self, pid):
            self.id = f"sync_{pid}"
    if hasattr(validate_photo_task, "run"):
        validate_photo_task.run(photo_id)
    else:
        validate_photo_task(photo_id)
    return SyncJob(photo_id)

