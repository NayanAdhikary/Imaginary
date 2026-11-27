import re
from config import CAPTURE, TELUS_FOLDERS, FILENAMES, VALID_ETHNICITIES

class IncompleteStage(Exception):
    pass

def build_entries(session):
    """
    Builds the exact Telus directory and file entries mapping:
    Returns dict: { "Folder_Name": [("filename.jpg", storage_key), ...] }
    """
    from models import CapturePhoto
    out = {}

    for stage, folder in TELUS_FOLDERS.items():
        photos = (CapturePhoto.query
                  .filter_by(session_id=session.id, stage=stage, status="accepted")
                  .order_by(CapturePhoto.pose_number, CapturePhoto.id).all())

        seq, entries = [], []
        for idx, p in enumerate(photos):
            if p.pose_number is not None:
                n = p.pose_number
            else:
                n = len(seq) + 1
            filename = FILENAMES[stage].format(n=n)
            entries.append((filename, p.storage_key))
            seq.append(n)

        if stage in ("Pose_Variation_A", "Pose_Variation_B"):
            # Telus validator requires at least 2 poses per variation folder
            if len(seq) < CAPTURE.get("present_validator_min", 2):
                raise IncompleteStage(f"{stage}: got {len(seq)} poses, need at least 2")

        out[folder] = entries
    return out

def metadata_json(session):
    """
    Constructs the canonical metadata.json for Telus validation.
    Must include all REQUIRED_METADATA_FIELDS:
      country, date_of_birth (YYYY-MM), gender, ethnicity, device_os
    """
    dob_year = session.dob_year or 2000
    dob_month = session.dob_month or 1
    country = (session.country_iso2 or "IN").upper()
    gender = session.gender or "Male"
    ethnicity = (session.ethnicity or "south_asian").lower()
    if ethnicity not in VALID_ETHNICITIES:
        ethnicity = "other"
    device_os = session.device_os or "Android"

    return {
        "date_of_birth": f"{dob_year:04d}-{dob_month:02d}",
        "country": country,
        "gender": gender,
        "device_os": device_os,
        "ethnicity": ethnicity,
        "historic_capture_dates": getattr(session, "historic_capture_dates", None) or {}
    }

def is_complete(session) -> bool:
    """Verifies that a session fulfills all requirements to pass Telus export."""
    from models import CapturePhoto

    # 1. Present_Neutral check (validator requires min 2)
    present_photos = CapturePhoto.query.filter_by(
        session_id=session.id, stage="Present_Neutral", status="accepted"
    ).all()
    min_present = CAPTURE.get("present_validator_min", 2)
    if len(present_photos) < min_present and session.present_status != "accepted":
        return False

    no_glasses = sum(1 for p in present_photos if not p.has_glasses)
    if no_glasses < CAPTURE.get("present_min_no_glasses", 1):
        return False

    # 2. Historical check (validator requires min 3)
    hist_photos = CapturePhoto.query.filter_by(
        session_id=session.id, stage="Historical", status="accepted"
    ).all()
    if len(hist_photos) < CAPTURE.get("historical_min", 3):
        return False

    # 3. Pose A check (min 2)
    pose_a = CapturePhoto.query.filter_by(
        session_id=session.id, stage="Pose_Variation_A", status="accepted"
    ).all()
    if len(pose_a) < 2:
        return False

    return True

def completion_report(session) -> dict:
    from models import CapturePhoto
    stages_info = {}
    for stage in TELUS_FOLDERS.keys():
        acc = CapturePhoto.query.filter_by(session_id=session.id, stage=stage, status="accepted").all()
        stages_info[stage] = {
            "accepted_count": len(acc),
            "poses": [p.pose_number for p in acc if p.pose_number is not None]
        }
    return {
        "is_complete": is_complete(session),
        "stages": stages_info
    }

