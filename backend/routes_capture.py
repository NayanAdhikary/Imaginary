import uuid
from flask import Blueprint, request, jsonify, abort
from sqlalchemy.exc import IntegrityError

from config import CAPTURE, STAGES
from models import db, CaptureSession, CapturePhoto
from storage import storage
from tasks import dispatch_validation
from telus.layout import is_complete, completion_report

capture_bp = Blueprint("capture", __name__)

from functools import wraps
import jwt
from flask import current_app
from models import AdminUser

def _is_request_admin():
    token = request.headers.get('Authorization')
    if not token or not token.startswith('Bearer '):
        return False
    try:
        raw_token = token.split(' ')[1]
        data = jwt.decode(raw_token, current_app.config['SECRET_KEY'], algorithms=["HS256"])
        admin = AdminUser.query.get(data.get('admin_id'))
        return admin is not None
    except Exception:
        return False

def _sanitize_capture_photo(p, is_admin=False):
    d = p.to_dict()
    if not is_admin:
        d.pop("ai_confidence", None)
        d.pop("ai_signals", None)
        if d.get("review_reason") and ("ai" in d["review_reason"].lower() or "probability" in d["review_reason"].lower()):
            d["review_reason"] = "Your submission is under manual review."
    return d


@capture_bp.route("/session", methods=["POST"])
def create_or_get_session():
    data = request.get_json(silent=True) or request.form.to_dict()
    participant_id = data.get("participant_id")
    if not participant_id:
        return jsonify({"error": "participant_id is required"}), 400

    participant_id = str(participant_id).strip()

    # Check for existing session
    session = CaptureSession.query.filter_by(participant_id=participant_id).first()
    if not session:
        session_id = str(uuid.uuid4())
        session = CaptureSession(
            id=session_id,
            participant_id=participant_id,
            dob_year=int(data.get("dob_year", 2000)) if data.get("dob_year") else None,
            dob_month=int(data.get("dob_month", 1)) if data.get("dob_month") else None,
            country_iso2=(data.get("country_iso2") or "IN").upper()[:2],
            gender=data.get("gender", "Male"),
            ethnicity=data.get("ethnicity", "south_asian"),
            device_os=data.get("device_os", "Android"),
            consent_version=data.get("consent_version"),
            consent_hash=data.get("consent_hash"),
            consent_ip=request.remote_addr
        )
        db.session.add(session)
        db.session.commit()
    else:
        # Update metadata if provided
        if data.get("dob_year"):
            session.dob_year = int(data["dob_year"])
        if data.get("dob_month"):
            session.dob_month = int(data["dob_month"])
        if data.get("country_iso2"):
            session.country_iso2 = data["country_iso2"].upper()[:2]
        if data.get("gender"):
            session.gender = data["gender"]
        if data.get("ethnicity"):
            session.ethnicity = data["ethnicity"]
        if data.get("device_os"):
            session.device_os = data["device_os"]
        db.session.commit()

    return jsonify({
        "session_id": session.id,
        "participant_id": session.participant_id,
        "metadata": session.to_dict()
    }), 201

@capture_bp.route("/upload", methods=["POST"])
def upload():
    session_id = request.form.get("session_id")
    stage = request.form.get("stage")
    pose_raw = request.form.get("pose_number")

    if not session_id or not stage:
        return jsonify({"error": "session_id and stage are required"}), 400

    session = CaptureSession.query.get(session_id)
    if not session:
        return jsonify({"error": "Session not found"}), 404

    if stage not in STAGES:
        return jsonify({"error": f"Unknown stage: {stage}"}), 400

    pose = int(pose_raw) if (pose_raw is not None and str(pose_raw).strip() != "") else None

    if stage == "Pose_Variation_A" and pose not in {1, 2, 3, 4}:
        return jsonify({"error": "Pose_Variation_A accepts pose numbers 1-4"}), 400
    if stage == "Pose_Variation_B" and pose not in {5, 6, 7, 8}:
        return jsonify({"error": "Pose_Variation_B accepts pose numbers 5-8"}), 400
    if stage == "Historical" and pose is not None:
        return jsonify({"error": "Historical does not take pose_number"}), 400

    if "file" not in request.files:
        return jsonify({"error": "file field is required"}), 400

    f = request.files["file"]
    raw = f.read()

    if len(raw) > CAPTURE["max_file_bytes"]:
        return jsonify({"error": "File size exceeds 15 MB limit"}), 413

    if len(raw) < CAPTURE["min_file_bytes"]:
        return jsonify({
            "status": "rejected",
            "reason": f"{len(raw)/1024:.1f} KB is below the 128 KB minimum. Re-capture closer or with more light; upscaling is not permitted."
        }), 422

    # Clean up prior rejected attempt for this specific pose/stage if exists
    if pose is not None:
        existing = CapturePhoto.query.filter_by(session_id=session_id, stage=stage, pose_number=pose).first()
        if existing:
            if existing.status == "accepted":
                return jsonify({"reason": f"Pose {pose} already submitted and accepted"}), 409
            else:
                db.session.delete(existing)
                db.session.commit()

    # Determine file extension
    filename = f.filename or "upload.jpg"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    if ext not in ("jpg", "jpeg", "png", "webp", "heic"):
        ext = "jpg"

    # Parse optional client capture metadata
    captured_at_str = request.form.get("captured_at")
    client_dt = None
    if captured_at_str:
        try:
            # Handle ISO formats like 2026-11-05T09:14:22Z
            clean_str = captured_at_str.replace("Z", "+00:00")
            from datetime import datetime
            client_dt = datetime.fromisoformat(clean_str)
        except Exception:
            client_dt = None

    actual_w = int(request.form.get("actual_width", 0)) if request.form.get("actual_width") else None
    actual_h = int(request.form.get("actual_height", 0)) if request.form.get("actual_height") else None
    ua_str = request.headers.get("User-Agent", "")[:255]

    photo = CapturePhoto(
        session_id=session_id,
        stage=stage,
        pose_number=pose,
        byte_size=len(raw),
        mime=f.mimetype or f"image/{ext}",
        status="pending",
        client_captured_at=client_dt,
        actual_width=actual_w,
        actual_height=actual_h,
        user_agent=ua_str
    )
    db.session.add(photo)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"reason": f"Pose {pose} already submitted"}), 409

    # Store raw bytes untouched
    key = storage.put_raw(photo.id, raw, filename_prefix=f"{stage}_{pose or 'seq'}_raw", ext=ext)
    photo.raw_storage_key = key
    photo.storage_key = key
    db.session.commit()

    # Dispatch validation task (Celery if available, or synchronous inline)
    job = dispatch_validation(photo.id)

    # Reload photo to get updated status if run synchronously
    db.session.refresh(photo)

    # Candidate API: NEVER expose raw AI metrics or signals
    safe_review_reason = photo.review_reason
    if safe_review_reason and ("ai" in safe_review_reason.lower() or "probability" in safe_review_reason.lower()):
        safe_review_reason = "Your submission is under manual review."

    return jsonify({
        "job_id": job.id,
        "photo_id": photo.id,
        "status": photo.status,
        "stage": photo.stage,
        "pose_number": photo.pose_number,
        "rejection_reason": photo.rejection_reason,
        "review_reason": safe_review_reason
    }), 202

@capture_bp.route("/status/<job_id>", methods=["GET"])
def get_status(job_id: str):
    # job_id can be sync_<id>, an integer photo_id, or celery task id
    photo = None
    if job_id.startswith("sync_"):
        pid = int(job_id.replace("sync_", ""))
        photo = CapturePhoto.query.get(pid)
    elif job_id.isdigit():
        photo = CapturePhoto.query.get(int(job_id))
    else:
        # Check if photo exists with this id
        photo = CapturePhoto.query.get(job_id)

    if not photo:
        return jsonify({"status": "pending", "job_id": job_id})

    safe_review = photo.review_reason
    if safe_review and ("ai" in safe_review.lower() or "probability" in safe_review.lower()):
        safe_review = "Your submission is under manual review."

    return jsonify({
        "photo_id": photo.id,
        "status": photo.status,
        "stage": photo.stage,
        "pose_number": photo.pose_number,
        "rejection_reason": photo.rejection_reason,
        "review_reason": safe_review,
        "pitch": photo.pitch,
        "yaw": photo.yaw,
        "roll": photo.roll,
        "has_glasses": photo.has_glasses
    })

@capture_bp.route("/session/<session_id>", methods=["GET"])
def get_session(session_id: str):
    session = CaptureSession.query.get(session_id)
    if not session:
        session = CaptureSession.query.filter_by(participant_id=session_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    rep = completion_report(session)
    photos = CapturePhoto.query.filter_by(session_id=session.id).order_by(CapturePhoto.id.desc()).all()

    return jsonify({
        "session_id": session.id,
        "participant_id": session.participant_id,
        "complete": rep["is_complete"],
        "stages": rep["stages"],
        "present_status": session.present_status,
        "present_reason": session.present_reason,
        "photos": [_sanitize_capture_photo(p, is_admin=_is_request_admin()) for p in photos]
    })

@capture_bp.route("/historical/declare-era", methods=["POST"])
def declare_era():
    data = request.get_json() or {}
    session_id = data.get("session_id")
    photo_id = data.get("photo_id")
    era = data.get("era")

    if not photo_id or not era:
        return jsonify({"error": "photo_id and era are required"}), 400

    photo = CapturePhoto.query.get(photo_id)
    if not photo or (session_id and photo.session_id != session_id):
        return jsonify({"error": "Photo not found"}), 404

    photo.declared_era = str(era).strip()
    photo.status = "pending"
    photo.review_reason = None
    db.session.commit()

    dispatch_validation(photo.id)
    db.session.refresh(photo)

    return jsonify({
        "status": photo.status,
        "photo_id": photo.id,
        "declared_era": photo.declared_era
    }), 200



@capture_bp.route("/admin/sessions/<session_id>/photos", methods=["GET"])
def get_admin_session_photos(session_id: str):
    if not _is_request_admin():
        return jsonify({"error": "Admin authentication required"}), 401

    session = CaptureSession.query.get(session_id)
    if not session:
        session = CaptureSession.query.filter_by(participant_id=session_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    photos = CapturePhoto.query.filter_by(session_id=session.id).order_by(CapturePhoto.id.asc()).all()
    return jsonify([{
        "id": p.id,
        "stage": p.stage,
        "pose_number": p.pose_number,
        "status": p.status,
        "rejection_reason": p.rejection_reason,
        "review_reason": p.review_reason,
        "ai_confidence": p.ai_confidence,
        "ai_signals": p.ai_signals,
        "pitch": p.pitch,
        "yaw": p.yaw,
        "roll": p.roll,
        "has_glasses": p.has_glasses,
        "exif_date": p.exif_date.isoformat() if p.exif_date else None,
        "uploaded_at": p.uploaded_at.isoformat() if p.uploaded_at else None
    } for p in photos]), 200
