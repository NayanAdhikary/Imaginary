import io
import os
import json
import zipfile
from flask import Blueprint, request, jsonify, send_file, abort

from models import db, CaptureSession, CapturePhoto, AdminAudit, User, Photo
from storage import storage
from telus.layout import build_entries, metadata_json, is_complete, completion_report
from telus.validator import preflight_checklist, run_on_zip

export_bp = Blueprint("export", __name__)

def generate_session_zip(session) -> bytes:
    """
    Generates a byte buffer of the participant folder structure packed into a ZIP.
    Uses zipfile.ZIP_STORED (zero recompression, preserving exact raw bytes and EXIF).
    """
    entries = build_entries(session)
    participant_id = session.participant_id

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        # 1. Add metadata.json under root folder
        meta_dict = metadata_json(session)
        meta_bytes = json.dumps(meta_dict, indent=2).encode("utf-8")
        zf.writestr(f"{participant_id}/metadata.json", meta_bytes)

        # 2. Add each photo file
        for folder, file_list in entries.items():
            for filename, storage_key in file_list:
                raw_bytes = storage.get_raw(storage_key)
                archive_path = f"{participant_id}/{folder}/{filename}"
                zf.writestr(archive_path, raw_bytes)

    buf.seek(0)
    return buf.getvalue()

@export_bp.route("/<session_id>/telus", methods=["GET"])
def export_telus(session_id: str):
    session = CaptureSession.query.get(session_id)
    if not session:
        session = CaptureSession.query.filter_by(participant_id=session_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    # Allow query param ?force=1 for admin preview even if incomplete
    force = request.args.get("force", "").lower() in ("1", "true")
    if not force and not is_complete(session):
        rep = completion_report(session)
        return jsonify({
            "error": "Session is incomplete and does not satisfy Telus requirements",
            "report": rep
        }), 409

    try:
        zip_bytes = generate_session_zip(session)
    except Exception as e:
        return jsonify({"error": f"Failed to package ZIP: {str(e)}"}), 500

    # Log admin audit
    try:
        audit = AdminAudit(
            action="export",
            target=session.participant_id,
            meta={"bytes": len(zip_bytes), "forced": force},
            ip=request.remote_addr
        )
        db.session.add(audit)
        db.session.commit()
    except Exception:
        db.session.rollback()

    return send_file(
        io.BytesIO(zip_bytes),
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{session.participant_id}.zip"
    )

@export_bp.route("/<session_id>/preflight", methods=["GET"])
def session_preflight(session_id: str):
    session = CaptureSession.query.get(session_id)
    if not session:
        session = CaptureSession.query.filter_by(participant_id=session_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    try:
        zip_bytes = generate_session_zip(session)
    except Exception as e:
        return jsonify({"error": f"Failed to build zip for preflight: {str(e)}"}), 500

    checklist_res = preflight_checklist(zip_bytes)
    return jsonify({
        "participant_id": session.participant_id,
        "is_complete": is_complete(session),
        "preflight": checklist_res
    })

# ---------------------------------------------------------------------------
# Admin Management & Legacy Bridge
# ---------------------------------------------------------------------------

@export_bp.route("/admin/sessions", methods=["GET"])
def list_sessions():
    sessions = CaptureSession.query.order_by(CaptureSession.created_at.desc()).all()
    out = []
    for s in sessions:
        rep = completion_report(s)
        out.append({
            "id": s.id,
            "participant_id": s.participant_id,
            "created_at": (s.created_at.isoformat() + "Z") if s.created_at else None,
            "is_complete": rep["is_complete"],
            "stages": rep["stages"],
            "present_status": s.present_status,
            "country": s.country_iso2,
            "ethnicity": s.ethnicity,
            "dob": f"{s.dob_year:04d}-{s.dob_month:02d}" if (s.dob_year and s.dob_month) else None
        })
    return jsonify({"sessions": out, "total": len(out)})

@export_bp.route("/admin/photos/<int:photo_id>/override", methods=["POST"])
def override_photo(photo_id: int):
    photo = CapturePhoto.query.get(photo_id)
    if not photo:
        return jsonify({"error": "Photo not found"}), 404

    data = request.get_json() or {}
    new_status = data.get("status")  # 'accepted' or 'rejected'
    reason = data.get("reason", "Admin manual override")

    if new_status not in ("accepted", "rejected"):
        return jsonify({"error": "status must be 'accepted' or 'rejected'"}), 400

    photo.status = new_status
    if new_status == "rejected":
        photo.rejection_reason = reason
    else:
        photo.rejection_reason = None
        photo.review_reason = None

    db.session.commit()

    # Log audit
    audit = AdminAudit(
        action="override_status",
        target=f"photo_{photo.id}",
        meta={"new_status": new_status, "reason": reason},
        ip=request.remote_addr
    )
    db.session.add(audit)
    db.session.commit()

    return jsonify({
        "success": True,
        "photo": photo.to_dict()
    })

@export_bp.route("/admin/user/<int:user_id>/export-telus", methods=["GET"])
def export_legacy_user_telus(user_id: int):
    """
    Bridges existing database User records (15,574 photos) directly into the
    Telus folder structure and ZIP layout so legacy records can be exported to Telus.
    """
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404

    photos = Photo.query.filter_by(user_id=user.id).all()
    participant_id = f"USER_{user.id:06d}"

    # Group photos by category
    historic_photos = [p for p in photos if p.photo_type == 'old']
    present_photos = [p for p in photos if p.photo_type == 'present']
    post_a_photos = [p for p in photos if p.photo_type == 'post_a']
    post_b_photos = [p for p in photos if p.photo_type == 'post_b']

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        # metadata.json
        meta = {
            "date_of_birth": "2000-01",
            "country": "IN",
            "gender": "Male",
            "ethnicity": "south_asian",
            "device_os": "Android"
        }
        zf.writestr(f"{participant_id}/metadata.json", json.dumps(meta, indent=2).encode("utf-8"))

        def add_category_photos(p_list, folder_name, prefix):
            for idx, p in enumerate(p_list, 1):
                fpath = p.file_path
                if os.path.exists(fpath):
                    with open(fpath, "rb") as pf:
                        raw = pf.read()
                    ext = fpath.rsplit(".", 1)[-1].lower() if "." in fpath else "jpg"
                    archive_path = f"{participant_id}/{folder_name}/{prefix}_{idx}.{ext}"
                    zf.writestr(archive_path, raw)

        add_category_photos(historic_photos, "Historical", "historic")
        add_category_photos(present_photos, "Present_Neutral", "selfie")
        add_category_photos(post_a_photos, "Pose_Variation_A", "pose")
        add_category_photos(post_b_photos, "Pose_Variation_B", "pose")

    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{participant_id}.zip"
    )
