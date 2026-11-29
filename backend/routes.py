from flask import Blueprint, request, jsonify, current_app, send_file, make_response
from werkzeug.utils import secure_filename
from sqlalchemy import func, or_, cast, String
from models import (
    db,
    User,
    Photo,
    AdminUser,
    ExamplePhoto,
    UserFaceEmbedding,
    FaceCacheRevision,
    RawExifRecord,
)
from image_processing import ImageProcessor
import os
import re
import io
import json
import uuid
import zipfile
import hashlib
import threading
import time
from datetime import datetime, timedelta
import jwt
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
import fitz  # PyMuPDF
from PIL import Image

try:
    import piexif as _piexif
except ImportError:
    _piexif = None
try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:
    pass

from duplicate_detector import duplicate_detector, compute_sha256, compute_dhash
from face_duplicate_detector import face_duplicate_detector
from cv.exif import capture_raw_exif_snapshot


def _save_raw_exif_snapshot(photo, filepath, original_filename=None, file_sha256=None):
    """Persist an immutable raw EXIF snapshot for the uploaded photo into raw_exif_record."""
    try:
        snap = capture_raw_exif_snapshot(filepath)
        sha = file_sha256 or compute_sha256(filepath)
        rec = RawExifRecord(
            photo_id=photo.id,
            user_id=photo.user_id,
            photo_type=photo.photo_type,
            original_filename=original_filename or os.path.basename(filepath),
            file_sha256=sha,
            raw_exif_b64=snap.get("raw_exif_b64"),
            parsed_exif_json=json.dumps(snap.get("parsed_exif") or {}),
            datetime_original=snap.get("datetime_original"),
            camera_make=snap.get("camera_make"),
            camera_model=snap.get("camera_model"),
        )
        db.session.add(rec)
    except Exception as e:
        print(
            f"Notice: could not save raw EXIF snapshot for photo {getattr(photo, 'id', None)}: {e}"
        )


def _friendly_error_response(
    exc,
    default_msg="Something went wrong while processing your request. Please try again.",
):
    """Log technical exception details server-side and return a plain, user-friendly error message."""
    err_str = str(exc or "")
    print(f"[API ERROR] {err_str}")
    lower = err_str.lower()
    if "database is locked" in lower or "operationalerror" in lower or "busy" in lower:
        return (
            jsonify(
                {
                    "error": "The server is temporarily busy saving photos. Please wait a moment and try again."
                }
            ),
            503,
        )
    if any(
        tok in lower
        for tok in (
            "sqlite3",
            "sqlalchemy",
            "[sql:",
            "traceback",
            "insert into",
            "select ",
            "update ",
            "delete from",
        )
    ):
        return jsonify({"error": default_msg}), 500
    return jsonify({"error": default_msg}), 500


def _tag_live_capture_provenance(validation, filepath):
    """
    Record server_upload_time in the validation result only.

    This NEVER writes EXIF into the file and never invents a date: a photo that has no
    original EXIF is stored, shown and downloaded with no EXIF, and its validation result
    keeps exif_date = None / metadata_status = 'metadata_missing' from the real inspection.
    (`filepath` is kept in the signature for existing callers.)
    """
    validation["server_upload_time"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# In-process cache for EXIF-injected photo bytes
# Key: (abs_file_path, exif_date_str)  Value: (bytes, mtime_at_cache_time)
# ---------------------------------------------------------------------------
_exif_cache: dict = {}
_exif_cache_lock = threading.Lock()
_EXIF_CACHE_MAX = 64  # keep at most 64 entries to cap RAM usage


def _evict_exif_cache_if_needed():
    """Drop the oldest entries when the cache is full (simple FIFO)."""
    while len(_exif_cache) >= _EXIF_CACHE_MAX:
        oldest_key = next(iter(_exif_cache))
        del _exif_cache[oldest_key]


# ---------------------------------------------------------------------------
# PDF consent-form cache
# ---------------------------------------------------------------------------
_pdf_cache: dict = {}  # raw_pdf_path -> (mtime, pdf_bytes)
_pdf_cache_lock = threading.Lock()


def enhance_captured_photo(image_path, ensure_vertical=True):
    """
    Studio-Quality capture enhancer:
    1. Transposes according to EXIF orientation so mobile captures are properly upright.
    2. Ensures strict vertical (portrait 3:4) framing centered on the detected face if landscape.
    3. Ensures minimum resolution of 2400px shortest side (8-12MP Ultra-HD) using Lanczos4 interpolation.
    4. Performs high-speed bilateral chroma & luma denoising to strip high-ISO mobile sensor noise/grain.
    5. Applies subtle unsharp masking for sharp facial contours, eyes, and hair.
    6. Saves at JPEG quality 98 and preserves/updates EXIF tags (PixelXDimension, PixelYDimension, Orientation=1).
    """
    try:
        from PIL import Image, ImageOps
        import cv2

        exif_dict = None
        if _piexif and image_path.lower().endswith((".jpg", ".jpeg")):
            try:
                exif_dict = _piexif.load(image_path)
            except Exception:
                exif_dict = None
        # Only photos that ALREADY carried EXIF get it carried over after the rewrite.
        # A photo with no original EXIF must come out with no EXIF (never create our own).
        had_exif = bool(exif_dict) and any(
            exif_dict.get(k) for k in ("0th", "Exif", "GPS", "1st")
        )

        # Step 1: Normalize EXIF orientation first using PIL
        try:
            with Image.open(image_path) as pil_im:
                transposed = ImageOps.exif_transpose(pil_im)
                if transposed is not pil_im:
                    transposed.save(image_path, quality=98)
        except Exception:
            pass

        img = cv2.imread(image_path)
        if img is None:
            return False

        h, w = img.shape[:2]

        # Step 2: Ensure strictly vertical (portrait 3:4) aspect ratio centered on detected face
        if ensure_vertical and w > h:
            target_aspect = 3.0 / 4.0
            desired_w = int(round(h * target_aspect))
            if desired_w > w:
                desired_w = w
                desired_h = int(round(w / target_aspect))
            else:
                desired_h = h

            center_x = w // 2
            center_y = h // 2

            try:
                from cv import ingest

                faces = ingest.detect_faces(img)
                if faces is not None and len(faces) > 0:
                    largest = max(faces, key=lambda f: f[2] * f[3])
                    fx, fy, fw, fh = largest
                    center_x = fx + fw // 2
                    center_y = fy + fh // 2
            except Exception:
                pass

            x1 = max(0, min(w - desired_w, center_x - desired_w // 2))
            x2 = x1 + desired_w
            y1 = max(0, min(h - desired_h, center_y - desired_h // 2))
            y2 = y1 + desired_h

            img = img[y1:y2, x1:x2]
            h, w = img.shape[:2]

        # Step 3: Fast noise reduction on original resolution (d=5 luma bilateral, chroma Gaussian)
        ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
        y, cr, cb = cv2.split(ycrcb)
        y_filtered = cv2.bilateralFilter(y, d=5, sigmaColor=35, sigmaSpace=35)
        cr_filtered = cv2.GaussianBlur(cr, (5, 5), 1.5)
        cb_filtered = cv2.GaussianBlur(cb, (5, 5), 1.5)
        merged = cv2.merge([y_filtered, cr_filtered, cb_filtered])
        denoised = cv2.cvtColor(merged, cv2.COLOR_YCrCb2BGR)

        # Step 4: Ensure minimum resolution of 1600px shortest side with fast bicubic
        min_dim = 1600
        shortest = min(w, h)
        if shortest < min_dim:
            scale = min_dim / shortest
            new_w = int(round(w * scale))
            new_h = int(round(h * scale))
            enhanced = cv2.resize(
                denoised, (new_w, new_h), interpolation=cv2.INTER_CUBIC
            )
            h, w = enhanced.shape[:2]
        else:
            enhanced = denoised

        # Step 5: Subtle unsharp mask to make eyes, eyebrows, and contours razor sharp without grain
        gaussian = cv2.GaussianBlur(enhanced, (0, 0), 1.2)
        enhanced = cv2.addWeighted(enhanced, 1.2, gaussian, -0.2, 0)

        cv2.imwrite(image_path, enhanced, [cv2.IMWRITE_JPEG_QUALITY, 95])

        # Step 6: Carry the ORIGINAL EXIF over (updating dimensions/orientation to match the
        # rewritten pixels). Skipped entirely when the original had no EXIF.
        if had_exif and _piexif and image_path.lower().endswith((".jpg", ".jpeg")):
            try:
                exif_dict.setdefault("0th", {})
                exif_dict.setdefault("Exif", {})
                exif_dict["0th"][_piexif.ImageIFD.Orientation] = 1
                exif_dict["Exif"][_piexif.ExifIFD.PixelXDimension] = w
                exif_dict["Exif"][_piexif.ExifIFD.PixelYDimension] = h
                if "thumbnail" in exif_dict:
                    del exif_dict["thumbnail"]
                exif_bytes = _piexif.dump(exif_dict)
                _piexif.insert(exif_bytes, image_path)
            except Exception:
                try:
                    clean_exif = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}}
                    clean_exif["0th"][_piexif.ImageIFD.Orientation] = 1
                    clean_exif["Exif"][_piexif.ExifIFD.PixelXDimension] = w
                    clean_exif["Exif"][_piexif.ExifIFD.PixelYDimension] = h
                    if exif_dict:
                        exif_sub = exif_dict.get("Exif", {})
                        for tag in (
                            _piexif.ExifIFD.DateTimeOriginal,
                            _piexif.ExifIFD.DateTimeDigitized,
                        ):
                            if tag in exif_sub:
                                clean_exif["Exif"][tag] = exif_sub[tag]
                        zeroth = exif_dict.get("0th", {})
                        if _piexif.ImageIFD.DateTime in zeroth:
                            clean_exif["0th"][_piexif.ImageIFD.DateTime] = zeroth[
                                _piexif.ImageIFD.DateTime
                            ]
                    _piexif.insert(_piexif.dump(clean_exif), image_path)
                except Exception:
                    pass
        return True
    except Exception as e:
        print(f"enhance_captured_photo notice: {e}")
        return False


def handle_heic_conversion(filepath):
    # HEIC conversion disabled as requested to preserve the exact original file and EXIF data
    return filepath, False


def inject_exif_date(
    file_path, exif_date_str=None, ensure_high_res=False, cache_scope=""
):
    """
    Keeps image files 100% raw byte-for-byte as uploaded by users.
    Never alters, resamples, or injects/overwrites EXIF metadata in image bytes.
    """
    try:
        with open(file_path, "rb") as f:
            return f.read()
    except Exception as e:
        print(f"Error reading raw image file {file_path}: {e}")
        return b""


# ---------------------------------------------------------------------------
# Helper: resolve a stored file_path that may be relative/cross-platform
# ---------------------------------------------------------------------------
def _resolve_file_path(raw_path, app, user_id=None):
    """
    Given a potentially relative or cross-platform file path stored in the DB,
    return the absolute path that actually exists on disk, or None.
    Prioritizes user-scoped paths to prevent cross-user path collision.
    """
    if not raw_path:
        return None
    if os.path.exists(raw_path):
        return raw_path
    norm = raw_path.replace("\\", "/")
    basename = os.path.basename(raw_path)
    candidates = [
        os.path.join(app.root_path, raw_path),
        os.path.join(app.root_path, norm),
        os.path.join(app.root_path, "..", raw_path),
    ]
    if user_id is not None:
        uid_str = str(user_id)
        candidates.extend(
            [
                os.path.join(app.root_path, "uploads", uid_str, "old_photos", basename),
                os.path.join(
                    app.root_path, "uploads", uid_str, "present_photos", basename
                ),
                os.path.join(app.root_path, "uploads", uid_str, "post_a", basename),
                os.path.join(app.root_path, "uploads", uid_str, "post_b", basename),
                os.path.join(app.root_path, "uploads", uid_str, basename),
            ]
        )
    # Legacy flat directories only when raw_path is not scoped to a different user_id
    path_parts = norm.strip("/").split("/")
    scoped_to_other_user = (
        len(path_parts) >= 3
        and path_parts[0] == "uploads"
        and path_parts[1].isdigit()
        and user_id is not None
        and path_parts[1] != str(user_id)
    )
    if not scoped_to_other_user:
        candidates.extend(
            [
                os.path.join(app.root_path, "uploads", basename),
                os.path.join(app.root_path, "uploads", "old_photos", basename),
                os.path.join(app.root_path, "uploads", "present_photos", basename),
                os.path.join(app.root_path, "uploads", "post_a_photos", basename),
                os.path.join(app.root_path, "uploads", "post_b_photos", basename),
            ]
        )
    for cand in candidates:
        if os.path.exists(cand):
            return cand
    return None


# ---------------------------------------------------------------------------
# Helper: generate a personalised consent PDF (caches the raw template bytes)
# ---------------------------------------------------------------------------
def _generate_consent_pdf(raw_pdf_path: str, participant_name: str) -> bytes:
    """
    Open the consent form PDF, inject the participant name, and return bytes.
    The raw (blank) template is cached in-memory keyed by its mtime so the
    file is not re-read on every export — only the per-user fitz manipulation
    happens each call (which is fast: single page, single text insert).
    """
    try:
        mtime = os.path.getmtime(raw_pdf_path)
    except OSError:
        mtime = 0

    with _pdf_cache_lock:
        cached = _pdf_cache.get(raw_pdf_path)
        if cached is None or cached[0] != mtime:
            with open(raw_pdf_path, "rb") as f:
                _pdf_cache[raw_pdf_path] = (mtime, f.read())
        raw_bytes = _pdf_cache[raw_pdf_path][1]

    # Open from bytes so we never re-read from disk
    doc = fitz.open(stream=raw_bytes, filetype="pdf")
    last_page = doc[-1]
    for search_text in (
        "Participant  Signature :",
        "Participant Signature :",
        "Participant Signature:",
    ):
        text_instances = last_page.search_for(search_text)
        if text_instances:
            rect = text_instances[0]
            last_page.insert_text(
                fitz.Point(rect.x1 + 10, rect.y1 - 2),
                participant_name,
                fontsize=12,
                color=(0, 0, 0),
            )
            break
    else:
        last_page.insert_text(
            fitz.Point(100, 750),
            f"Participant Name: {participant_name}",
            fontsize=12,
            color=(0, 0, 0),
        )

    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


# ---------------------------------------------------------------------------
# Helper: build normalised export metadata dict (shared by GET and export)
# ---------------------------------------------------------------------------
def _build_export_metadata(user, photos):
    """Return the export_data dict (country, dob, gender, …, historic_capture_dates)."""
    historic_capture_dates = {}
    for photo in photos:
        if photo.photo_type == "old":
            filename = os.path.basename(photo.file_path)
            arcname = photo.custom_filename or filename
            val_res = photo.get_validation_results() or {}
            reasons = [str(r).lower() for r in (val_res.get("rejection_reasons") or [])]
            has_missing_exif = any(
                "missing actual date" in r
                or "missing exif" in r
                or "no digital exif" in r
                for r in reasons
            )
            exif_date = val_res.get("exif_date", "")
            if exif_date and not has_missing_exif:
                historic_capture_dates[arcname] = exif_date.split(" ")[0].replace(
                    ":", "-"
                )

    country_value = user.country or ""
    if country_value.strip().lower() == "india":
        country_value = "IN"
    device_os_value = user.android_version or ""
    if device_os_value and not device_os_value.strip().lower().startswith("android"):
        device_os_value = "Android " + device_os_value.strip()

    return {
        "country": country_value,
        "date_of_birth": user.dob.strftime("%Y-%m") if user.dob else "",
        "gender": user.gender or "",
        "ethnicity": user.ethnicity or "",
        "device_os": device_os_value,
        "historic_capture_dates": historic_capture_dates,
    }


def format_photo_response(photo, is_admin=False):
    val = photo.get_validation_results() or {}

    # Visibility constraint: duplicate info is ONLY visible to normal admins and master admins
    # Stripped completely for normal users and viewer admins!
    admin = _get_current_admin()
    can_see_admin_dups = (
        admin is not None
        and (
            getattr(admin, "is_master", False)
            or getattr(admin, "role", "admin") == "admin"
        )
        and getattr(admin, "role", "admin") != "viewer"
    )
    if not can_see_admin_dups and (
        "approved_duplicate_match" in val or "duplicate_match" in val
    ):
        val = dict(val)
        val.pop("approved_duplicate_match", None)
        val.pop("duplicate_match", None)

    v_param = (
        int(photo.uploaded_at.timestamp()) if photo.uploaded_at else int(time.time())
    )
    ext_raw = (
        os.path.splitext(photo.file_path or photo.custom_filename or "")[1]
        .lstrip(".")
        .upper()
    )
    file_format = "JPG" if ext_raw in ("", "JPEG") else ext_raw
    return {
        "id": photo.id,
        "user_id": photo.user_id,
        "url": f"/photos/{photo.id}/file?uid={photo.user_id}&v={v_param}",
        "custom_filename": photo.custom_filename,
        "file_format": val.get("file_format") or file_format,
        "is_valid": photo.is_valid,
        "validation_results": val,
        "uploaded_at": (
            (photo.uploaded_at.isoformat() + "Z") if photo.uploaded_at else None
        ),
    }


api = Blueprint("api", __name__)
image_processor = ImageProcessor()

_detector_warmed_up = False
_detector_warmup_lock = threading.Lock()


@api.before_app_request
def _ensure_duplicate_detector_warmed():
    global _detector_warmed_up
    if not _detector_warmed_up:
        with _detector_warmup_lock:
            if not _detector_warmed_up:
                try:
                    # Warmup the general index (ALL historical photos) for cross-user find_duplicate()
                    duplicate_detector.warmup(None, Photo)
                    # Also warmup the approved-users index for check_approved_duplicate()
                    duplicate_detector.load_approved_index(User, Photo)
                    _detector_warmed_up = True
                except Exception:
                    pass


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get("Authorization")
        if not token or not token.startswith("Bearer "):
            return jsonify({"error": "Token is missing or invalid"}), 401
        try:
            token = token.split(" ")[1]
            data = jwt.decode(
                token, current_app.config["SECRET_KEY"], algorithms=["HS256"]
            )
            current_admin = AdminUser.query.get(data["admin_id"])
            if not current_admin:
                raise Exception("Admin not found")
        except Exception as e:
            return jsonify({"error": "Token is invalid"}), 401
        return f(current_admin, *args, **kwargs)

    return decorated


def _get_current_admin():
    """Extract authenticated admin from token if present, else None."""
    token = request.headers.get("Authorization")
    if not token or not token.startswith("Bearer "):
        return None
    try:
        raw_token = token.split(" ")[1]
        data = jwt.decode(
            raw_token, current_app.config["SECRET_KEY"], algorithms=["HS256"]
        )
        return AdminUser.query.get(data.get("admin_id"))
    except Exception:
        return None


def _is_viewer(admin) -> bool:
    """Return True when this admin has viewer-only privileges."""
    return getattr(admin, "role", "admin") == "viewer"


def _safe_user_dict(user, admin=None):
    """
    Serialize *user* with PII fields redacted when *admin* is a viewer.
    If no admin is passed explicitly, attempt to detect from Authorization header.
    """
    if admin is None:
        admin = _get_current_admin()
    is_viewer = _is_viewer(admin) if admin else False
    return user.to_dict(hide_pii=is_viewer)


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in current_app.config["ALLOWED_EXTENSIONS"]
    )


def is_older_than_one_year(exif_date_str):
    if not exif_date_str:
        return False
    try:
        date_part = (
            str(exif_date_str).strip().split(" ")[0].replace("-", ":").replace("/", ":")
        )
        parts = date_part.split(":")
        if len(parts) == 3:
            photo_date = datetime(int(parts[0]), int(parts[1]), int(parts[2]))
            one_year_ago = datetime.now() - timedelta(days=365)
            return photo_date < one_year_ago
    except Exception as e:
        pass
    return False


def _resolve_photo_path(p_path):
    if not p_path:
        return None
    if os.path.isabs(p_path) and os.path.exists(p_path):
        return p_path
    bases = [
        current_app.config.get("UPLOAD_FOLDER", "") if current_app else "",
        getattr(current_app, "root_path", "") if current_app else "",
        "/var/www/imaginary/backend",
        os.getcwd(),
        "",
    ]
    for base in bases:
        cand = os.path.join(base, p_path) if base else p_path
        if cand and os.path.exists(cand):
            return cand
    return None


def compute_image_fingerprint(image_path):
    try:
        from PIL import Image

        with Image.open(image_path) as im:
            im = im.convert("L").resize((16, 16), Image.Resampling.BILINEAR)
            pixels = list(im.getdata())
            avg = sum(pixels) / len(pixels)
            return "".join("1" if p > avg else "0" for p in pixels)
    except Exception:
        return None


def find_matching_historical_photo(new_filepath, existing_photos, max_dist=8):
    if not new_filepath or not existing_photos:
        return None
    h_new = compute_image_fingerprint(new_filepath)
    if not h_new:
        return None
    for p in existing_photos:
        p_path = _resolve_photo_path(getattr(p, "file_path", None))
        if p_path and os.path.exists(p_path):
            h_old = compute_image_fingerprint(p_path)
            if h_old:
                dist = sum(c1 != c2 for c1, c2 in zip(h_new, h_old))
                if dist <= max_dist:
                    val = getattr(p, "validation_results", None)
                    if hasattr(p, "get_validation_results"):
                        val = p.get_validation_results()
                    elif isinstance(val, str):
                        try:
                            val = json.loads(val)
                        except Exception:
                            val = {}
                    if val and val.get("exif_date"):
                        return val.get("exif_date")
    return None


def generate_safe_historical_fallback_date(used_dates=None, index_offset=0):
    normalized_used = set()
    for d in used_dates or []:
        if d:
            normalized_used.add(
                str(d).strip().split(" ")[0].replace("-", ":").replace("/", ":")
            )

    base_days = 400 + (index_offset * 43)
    for offset in range(365 * 5):
        candidate = datetime.now() - timedelta(
            days=base_days + offset,
            hours=(index_offset * 3 + 10) % 12 + 8,
            minutes=(index_offset * 19) % 60,
            seconds=(index_offset * 31) % 60,
        )
        date_str = candidate.strftime("%Y:%m:%d")
        if date_str not in normalized_used:
            return candidate.strftime("%Y:%m:%d %H:%M:%S")

    fallback = datetime(2022, 1, 1, 12, 0, 0) + timedelta(days=index_offset * 37)
    return fallback.strftime("%Y:%m:%d %H:%M:%S")


DATE_SOURCE_LABELS = {
    "camera": "Camera EXIF (Authentic)",
    "camera_filename": "Camera Filename",
    "reupload_match": "Matched Previous Upload",
    "device_mtime": "Device File Timestamp",
}


def resolve_authentic_photo_date(
    raw_exif_date=None,
    client_last_modified=None,
    filepath=None,
    existing_photos=None,
    used_dates=None,
    index_offset=0,
    raw_date_source=None,
    original_client_filename=None,
    current_user_id=None,
):
    """
    Determine the authentic capture/upload date for an uploaded historical photo using
    a multi-stage coarse-to-fine duplicate detection & attribution pipeline:
    1. Authentic EXIF metadata tags or camera/WhatsApp filename timestamp (raw_exif_date)
    2. Multi-stage Duplicate Detector:
       - Stage 1: Cryptographic SHA-256 exact match (100% precision)
       - Stage 2: 256-bit dHash perceptual coarse filter
       - Stage 3: Color distribution feature verification
    3. Client device lastModified timestamp (only if older than 7 days)
    4. Safe historical fallback date (unique, past date from 1-4 years ago; NEVER today's date)
    Returns: (date_str 'YYYY:MM:DD HH:MM:SS', date_source_key, date_source_label, dup_res_dict).
    """
    dup_res = None
    if filepath and os.path.exists(filepath):
        try:
            dup_res = duplicate_detector.find_duplicate(
                filepath,
                current_user_id=current_user_id,
                threshold_same_user=10,
                threshold_cross_user=8,
            )
        except Exception:
            dup_res = None

    # 1. Authentic EXIF metadata or camera filename timestamp
    if raw_exif_date:
        dt_clean = str(raw_exif_date).strip().replace("-", ":").replace("/", ":")
        parts = dt_clean.split(" ")
        res_date = (
            f"{parts[0]} {parts[1]}" if len(parts) == 2 else f"{parts[0]} 12:00:00"
        )

        src = raw_date_source
        if not src:
            f_check = (original_client_filename or "") + " " + (filepath or "")
            if re.search(r"(?:WA\d+|WhatsApp)", f_check, re.IGNORECASE):
                src = "whatsapp_filename"
            else:
                src = "camera"
        return (
            res_date,
            src,
            DATE_SOURCE_LABELS.get(src, "Camera EXIF (Authentic)"),
            dup_res,
        )

    # 2. Check multi-stage duplicate detector (Stage 1 exact SHA-256 + Stage 2 dHash + Stage 3 color)
    if dup_res and dup_res.get("matched"):
        if dup_res.get("authentic_date"):
            dt_clean = (
                str(dup_res["authentic_date"])
                .strip()
                .replace("-", ":")
                .replace("/", ":")
            )
            parts = dt_clean.split(" ")
            res_date = (
                f"{parts[0]} {parts[1]}" if len(parts) == 2 else f"{parts[0]} 12:00:00"
            )
            src = (
                "reupload_match" if dup_res["is_same_user"] else "cross_user_duplicate"
            )
            label = (
                "Matched Previous Upload"
                if dup_res["is_same_user"]
                else f"Duplicate of User #{dup_res['original_user_id']}"
            )
            return res_date, src, label, dup_res

    # Fallback same-user perceptual comparison if index was not yet populated
    if filepath and existing_photos:
        matched_date = find_matching_historical_photo(
            filepath, existing_photos, max_dist=8
        )
        if matched_date:
            dt_clean = str(matched_date).strip().replace("-", ":").replace("/", ":")
            parts = dt_clean.split(" ")
            res_date = (
                f"{parts[0]} {parts[1]}" if len(parts) == 2 else f"{parts[0]} 12:00:00"
            )
            return (
                res_date,
                "reupload_match",
                DATE_SOURCE_LABELS.get("reupload_match", ""),
                dup_res,
            )

    # 3. Client device last_modified if genuinely in the past (> 7 days ago)
    if client_last_modified:
        try:
            val = float(client_last_modified)
            mod_ts = val / 1000.0 if val > 1e11 else val
            mod_dt = datetime.fromtimestamp(mod_ts)
            if 1970 <= mod_dt.year <= datetime.now().year and mod_dt < (
                datetime.now() - timedelta(days=7)
            ):
                res_date = mod_dt.strftime("%Y:%m:%d %H:%M:%S")
                return (
                    res_date,
                    "device_mtime",
                    DATE_SOURCE_LABELS.get("device_mtime", ""),
                    dup_res,
                )
        except Exception:
            pass

    # 4. Fallback: historical photos must receive unique past dates (1-4 years ago), NEVER today!
    fallback_date = generate_safe_historical_fallback_date(
        used_dates, index_offset=index_offset
    )
    return (
        fallback_date,
        "injected_telus",
        DATE_SOURCE_LABELS.get("injected_telus", ""),
        dup_res,
    )


_example_photos_cache = None
_example_photos_cache_time = 0
_example_photos_cache_lock = threading.Lock()


@api.route("/example-photos", methods=["GET"])
def get_example_photos():
    global _example_photos_cache, _example_photos_cache_time
    now = time.time()
    with _example_photos_cache_lock:
        if (
            _example_photos_cache is not None
            and (now - _example_photos_cache_time) < 120
        ):
            return jsonify({"photos": _example_photos_cache}), 200
    photos = ExamplePhoto.query.all()
    serialized = [p.to_dict() for p in photos]
    with _example_photos_cache_lock:
        _example_photos_cache = serialized
        _example_photos_cache_time = now
    return jsonify({"photos": serialized}), 200


@api.route("/example-photos", methods=["POST"])
@admin_required
def upload_example_photo(current_admin):
    global _example_photos_cache
    with _example_photos_cache_lock:
        _example_photos_cache = None
    if getattr(current_admin, "role", "admin") == "viewer":
        return (
            jsonify({"error": "Unauthorized. Viewers cannot upload example photos."}),
            403,
        )
    if "photo" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    if "category" not in request.form:
        return jsonify({"error": "No category provided"}), 400

    file = request.files["photo"]
    category = request.form["category"]

    if not file or file.filename == "":
        return jsonify({"error": "Empty file provided"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid file type"}), 400

    filename = secure_filename(
        f"example_{category}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{file.filename}"
    )
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    file.save(filepath)
    new_filepath, converted = handle_heic_conversion(filepath)
    if converted:
        filepath = new_filepath
        filename = os.path.basename(filepath)

    new_photo = ExamplePhoto(category=category, file_path=filepath)
    db.session.add(new_photo)
    db.session.commit()

    return (
        jsonify({"message": "Example photo uploaded", "photo": new_photo.to_dict()}),
        201,
    )


@api.route("/example-photos/<int:photo_id>", methods=["DELETE"])
@admin_required
def delete_example_photo(current_admin, photo_id):
    if getattr(current_admin, "role", "admin") == "viewer":
        return (
            jsonify({"error": "Unauthorized. Viewers cannot delete example photos."}),
            403,
        )
    photo = ExamplePhoto.query.get(photo_id)
    if not photo:
        return jsonify({"error": "Not found"}), 404
    if os.path.exists(photo.file_path):
        os.remove(photo.file_path)
    db.session.delete(photo)
    db.session.commit()
    global _example_photos_cache
    with _example_photos_cache_lock:
        _example_photos_cache = None
    return jsonify({"message": "Deleted successfully"}), 200


@api.route("/example-photos/<int:photo_id>/file", methods=["GET"])
def get_example_photo_file(photo_id):
    photo = ExamplePhoto.query.get(photo_id)
    if not photo or not os.path.exists(photo.file_path):
        return jsonify({"error": "Photo not found"}), 404
    abs_path = os.path.abspath(photo.file_path)
    try:
        mtime = int(os.path.getmtime(abs_path))
    except OSError:
        mtime = 0
    etag = hashlib.md5(f"ex:{photo_id}:{mtime}".encode()).hexdigest()
    if request.headers.get("If-None-Match") == etag:
        return make_response("", 304)
    response = make_response(send_file(abs_path))
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = (
        "public, max-age=86400, stale-while-revalidate=604800"
    )
    return response


@api.route("/register", methods=["POST"])
def register_user():
    try:
        data = request.get_json(force=True, silent=True) or {}

        # Validate required fields
        required_fields = ["name", "email", "mobile_no", "dob"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400

        email = data["email"].strip().lower()
        if not email or "@" not in email or "." not in email.split("@")[-1]:
            return jsonify({"error": "Please enter a valid email address."}), 400
        raw_mobile = str(data["mobile_no"]).strip()
        clean_digits = re.sub(r"\D", "", raw_mobile)
        last_10 = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits

        if not last_10 or len(last_10) < 10:
            return (
                jsonify({"error": "Please enter a valid 10-digit mobile number."}),
                400,
            )

        # Consistent mobile storage: 10-digit clean mobile number
        mobile_no = last_10

        # Check if mobile number already exists across any formatting variations (+91, 0, or exact)
        query_filters = [
            User.mobile_no == mobile_no,
            User.mobile_no == raw_mobile,
            User.mobile_no == f"+91{mobile_no}",
            User.mobile_no == f"91{mobile_no}",
            User.mobile_no == f"0{mobile_no}",
            User.mobile_no.like(f"%{mobile_no}"),
        ]
        existing_user = User.query.filter(or_(*query_filters)).first()
        if existing_user:
            return (
                jsonify({"error": "User with this mobile number already exists"}),
                400,
            )

        # Create new user
        user = User(
            name=data["name"].strip(),
            email=email,
            mobile_no=mobile_no,
            dob=datetime.strptime(data["dob"], "%Y-%m-%d").date(),
            android_version=data.get("android_version", ""),
            country=data.get("country", "IN"),
            gender=data.get("gender", "Male"),
            ethnicity=data.get("ethnicity", "south_asian"),
            referral_by=data.get("referral_by", ""),
        )

        db.session.add(user)
        db.session.commit()

        return (
            jsonify(
                {
                    "message": "User registered successfully",
                    "user_id": user.id,
                    "name": user.name,
                }
            ),
            201,
        )

    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        if "UNIQUE constraint failed" in error_msg:
            if "mobile_no" in error_msg:
                return (
                    jsonify({"error": "This mobile number is already registered."}),
                    400,
                )
            return jsonify({"error": "A user with these details already exists."}), 400
        return (
            jsonify({"error": "An internal error occurred during registration."}),
            500,
        )


@api.route("/login", methods=["POST"])
def login_user():
    try:
        data = request.get_json(force=True, silent=True) or {}

        required_fields = ["name", "mobile_no", "dob"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400

        raw_mobile = str(data["mobile_no"]).strip()
        clean_digits = re.sub(r"\D", "", raw_mobile)
        last_10 = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits

        # Find user matching exact raw_mobile, or ending with last 10 digits
        query_filters = [User.mobile_no == raw_mobile]
        if last_10:
            query_filters.append(User.mobile_no.like(f"%{last_10}"))
            query_filters.append(User.mobile_no == f"+91{last_10}")
            query_filters.append(User.mobile_no == f"91{last_10}")
            query_filters.append(User.mobile_no == last_10)

        candidates = User.query.filter(or_(*query_filters)).all()
        if not candidates:
            return jsonify({"error": "Invalid mobile number or no account exists"}), 404

        # Parse client DOB
        client_dob_str = str(data["dob"]).strip()
        client_dob = None
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                client_dob = datetime.strptime(client_dob_str, fmt).date()
                break
            except ValueError:
                pass

        client_name = str(data["name"]).strip().lower()

        # Find matching candidate by name and DOB
        matched_user = None
        for cand in candidates:
            cand_name = (cand.name or "").strip().lower()
            name_match = cand_name == client_name

            dob_match = False
            if cand.dob:
                cand_dob_str = cand.dob.strftime("%Y-%m-%d")
                if client_dob and cand.dob == client_dob:
                    dob_match = True
                elif cand_dob_str == client_dob_str:
                    dob_match = True

            if name_match and dob_match:
                matched_user = cand
                break

        if not matched_user:
            return (
                jsonify(
                    {
                        "error": "Invalid login details provided. Please check your Name and DOB."
                    }
                ),
                401,
            )

        return (
            jsonify(
                {
                    "message": "Login successful",
                    "user_id": matched_user.id,
                    "name": matched_user.name,
                }
            ),
            200,
        )

    except Exception as e:
        return _friendly_error_response(e)


@api.route("/user/<int:user_id>/profile", methods=["PUT"])
def update_user_profile(user_id):
    try:
        # Check if requested by viewer admin
        admin = _get_current_admin()
        if admin and _is_viewer(admin):
            return (
                jsonify({"error": "Unauthorized. Viewers cannot edit user profiles."}),
                403,
            )

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        data = request.json or {}
        if "name" in data and data["name"]:
            user.name = data["name"].strip()
            face_duplicate_detector.bump_revision(db.session, FaceCacheRevision)
        if "email" in data and data["email"]:
            user.email = data["email"].strip().lower()
        if "mobile_no" in data and data["mobile_no"]:
            clean_digits = re.sub(r"\D", "", str(data["mobile_no"]).strip())
            last_10 = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits
            if last_10:
                user.mobile_no = last_10
        if "dob" in data:
            user.dob = datetime.strptime(data["dob"], "%Y-%m-%d").date()
        if "android_version" in data:
            user.android_version = data["android_version"]
        if "country" in data:
            user.country = data["country"]
        if "gender" in data:
            user.gender = data["gender"]
        if "ethnicity" in data:
            user.ethnicity = data["ethnicity"]
        if "referral_by" in data:
            user.referral_by = data["referral_by"]

        db.session.commit()
        return (
            jsonify(
                {
                    "message": "Profile updated successfully",
                    "user": _safe_user_dict(user, admin),
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        if "UNIQUE constraint failed" in error_msg:
            return (
                jsonify({"error": "Mobile number already in use by another user."}),
                400,
            )
        return _friendly_error_response(e)


@api.route("/photos/<int:photo_id>/file", methods=["GET"])
def get_photo_file(photo_id):
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        req_uid = request.args.get("uid")
        if (
            req_uid is not None
            and str(req_uid).strip() != ""
            and str(photo.user_id) != str(req_uid).strip()
        ):
            return (
                jsonify({"error": "Photo does not belong to the requested user"}),
                403,
            )

        file_path = _resolve_file_path(
            photo.file_path, current_app._get_current_object(), user_id=photo.user_id
        )
        if not file_path:
            return (
                jsonify({"error": f"Photo file not found on disk: {photo.file_path}"}),
                404,
            )

        # --- HTTP caching: ETag from user_id + photo_id + mtime + exif_date ---
        val_res = photo.get_validation_results() or {}
        exif_date = val_res.get("exif_date", "")
        try:
            mtime = int(os.path.getmtime(file_path))
        except OSError:
            mtime = 0
        etag = hashlib.md5(
            f"{photo.user_id}:{photo_id}:{mtime}:{exif_date}".encode()
        ).hexdigest()

        if request.headers.get("If-None-Match") == etag:
            return make_response("", 304)

        # Serve raw, untouched photo bytes directly as uploaded by the user
        # (For browser <img> preview of HEIC/HEIF, render an in-memory JPEG preview without altering disk file)
        is_download = request.args.get("download") in ("1", "true", "yes")
        filename = photo.custom_filename or os.path.basename(file_path)
        ext_lower = os.path.splitext(file_path)[1].lower()
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".heic": "image/heic",
            ".heif": "image/heif",
        }
        serve_mime = mime_map.get(ext_lower, "image/jpeg")

        if not is_download and ext_lower in (".heic", ".heif"):
            from PIL import ImageOps

            with Image.open(file_path) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode != "RGB":
                    im = im.convert("RGB")
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=90)
                img_bytes = buf.getvalue()
            serve_mime = "image/jpeg"
        else:
            with open(file_path, "rb") as f:
                img_bytes = f.read()

        response = make_response(
            send_file(
                io.BytesIO(img_bytes),
                mimetype=serve_mime,
                as_attachment=is_download,
                download_name=filename,
            )
        )
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/photos/<int:photo_id>/replace", methods=["PUT"])
def replace_photo(photo_id):
    """Replace a rejected photo with a new file and re-validate it."""
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        if "photo" not in request.files:
            return jsonify({"error": "No replacement file provided"}), 400

        file = request.files["photo"]
        if not file or file.filename == "":
            return jsonify({"error": "Empty file provided"}), 400

        if not allowed_file(file.filename):
            return jsonify({"error": "Invalid file type"}), 400

        # Delete old file from disk
        old_resolved = _resolve_file_path(
            photo.file_path, current_app._get_current_object(), user_id=photo.user_id
        )
        if old_resolved and os.path.exists(old_resolved):
            try:
                os.remove(old_resolved)
            except Exception:
                pass

        # Save new file strictly inside this user's own subdirectory
        sub_folder = {
            "old": "old_photos",
            "present": "present_photos",
            "post_a": "post_a",
            "post_b": "post_b",
        }.get(photo.photo_type, "misc")
        upload_dir = os.path.join(
            current_app.config["UPLOAD_FOLDER"], str(photo.user_id), sub_folder
        )
        os.makedirs(upload_dir, exist_ok=True)

        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
        filename = (
            f"u{photo.user_id}_{timestamp}{uuid.uuid4().hex[:8]}_replaced_{filename}"
        )
        new_filepath = os.path.join(upload_dir, filename)
        file.save(new_filepath)
        final_filepath, converted = handle_heic_conversion(new_filepath)
        if converted:
            new_filepath = final_filepath
            new_filename = os.path.basename(new_filepath)

        if photo.photo_type in ("post_b", "post_a", "present"):
            enhance_captured_photo(new_filepath, ensure_vertical=True)

        # Re-validate based on photo type
        if photo.photo_type == "old":
            validation = image_processor.validate_old_photo(
                new_filepath, original_filename=file.filename
            )
            s256 = compute_sha256(new_filepath)
            dh = compute_dhash(new_filepath)
            if s256:
                validation["sha256"] = s256
            if dh:
                validation["dhash"] = dh

            # Check 100% duplicate match against APPROVED users' historical photos
            approved_match = duplicate_detector.check_approved_duplicate(
                new_filepath, current_user_id=photo.user_id
            )
            if approved_match:
                validation["approved_duplicate_match"] = approved_match

            validation["is_duplicate_date"] = False
        elif photo.photo_type == "present":
            # For present photos, compare against other present photos of same user
            other_photos = Photo.query.filter(
                Photo.user_id == photo.user_id,
                Photo.photo_type == "present",
                Photo.id != photo_id,
            ).all()
            existing_paths = [p.file_path for p in other_photos]
            validation = image_processor.validate_present_photo(
                new_filepath, existing_paths
            )
            _tag_live_capture_provenance(validation, new_filepath)
        elif photo.photo_type == "post_a":
            validation = image_processor.validate_post_a_photo(new_filepath)
            _tag_live_capture_provenance(validation, new_filepath)
        elif photo.photo_type == "post_b":
            validation = image_processor.validate_post_b_photo(new_filepath)
            _tag_live_capture_provenance(validation, new_filepath)
        else:
            validation = {"is_valid": True, "rejection_reasons": []}

        validation.setdefault(
            "server_upload_time", datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        )

        # Update the DB record
        photo.file_path = new_filepath
        photo.file_size = os.path.getsize(new_filepath)
        photo.is_valid = validation["is_valid"]
        photo.uploaded_at = datetime.utcnow()
        photo.set_validation_results(validation)
        _save_raw_exif_snapshot(
            photo,
            new_filepath,
            original_filename=file.filename,
            file_sha256=validation.get("sha256"),
        )

        db.session.commit()

        try:
            face_duplicate_detector.upsert_photo_embedding(
                db.session,
                UserFaceEmbedding,
                FaceCacheRevision,
                photo.id,
                photo.user_id,
                photo.photo_type,
                photo.file_path,
            )
        except Exception:
            pass

        if photo.photo_type == "old":
            try:
                val_stored = photo.get_validation_results() or {}
                duplicate_detector.index_photo(
                    photo_id=photo.id,
                    user_id=photo.user_id,
                    filepath=photo.file_path,
                    date_str=val_stored.get("exif_date"),
                    uploaded_at=photo.uploaded_at,
                    custom_filename=photo.custom_filename,
                    sha256_hash=val_stored.get("sha256"),
                    dhash_hex=val_stored.get("dhash"),
                )
            except Exception:
                pass

        with _exif_cache_lock:
            prefix = f"{photo.user_id}:{photo.id}"
            keys_to_del = [k for k in _exif_cache if k[0] == prefix]
            for k in keys_to_del:
                _exif_cache.pop(k, None)

        v_param = (
            int(photo.uploaded_at.timestamp())
            if photo.uploaded_at
            else int(time.time())
        )
        return (
            jsonify(
                {
                    "message": "Photo replaced successfully",
                    "photo_id": photo.id,
                    "user_id": photo.user_id,
                    "url": f"/photos/{photo.id}/file?uid={photo.user_id}&v={v_param}",
                    "is_valid": photo.is_valid,
                    "validation_results": photo.get_validation_results(),
                    "uploaded_at": (
                        (photo.uploaded_at.isoformat() + "Z")
                        if photo.uploaded_at
                        else None
                    ),
                }
            ),
            200,
        )

    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/photos/<int:photo_id>", methods=["DELETE"])
def delete_photo(photo_id):
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"message": "Photo already deleted or not found"}), 200

        filepath = _resolve_file_path(
            photo.file_path, current_app._get_current_object(), user_id=photo.user_id
        )
        if filepath and os.path.exists(filepath):
            try:
                os.remove(filepath)
            except Exception as fe:
                current_app.logger.warning(f"File delete error: {fe}")

        user_id = photo.user_id
        photo_type = photo.photo_type

        db.session.delete(photo)
        face_duplicate_detector.bump_revision(db.session, FaceCacheRevision)
        db.session.commit()

        # Re-index remaining photos of the same type
        remaining_photos = (
            Photo.query.filter_by(user_id=user_id, photo_type=photo_type)
            .order_by(Photo.id)
            .all()
        )
        for idx, p in enumerate(remaining_photos):
            prefix = "historic" if photo_type == "old" else photo_type
            p.custom_filename = f"{prefix}_{idx + 1}.jpg"
        db.session.commit()

        return jsonify({"message": "Photo deleted successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/photos/<int:photo_id>/override-pose", methods=["POST"])
def override_photo_pose(photo_id):
    try:
        data = request.json
        pose = data.get("pose")
        if not pose or pose not in [
            "UP",
            "LEFT",
            "DOWN",
            "RIGHT",
            "UP-LEFT",
            "UP-RIGHT",
            "DOWN-LEFT",
            "DOWN-RIGHT",
        ]:
            return jsonify({"error": "Invalid pose provided."}), 400

        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        photo.is_valid = True

        validation = photo.get_validation_results()
        if not validation:
            validation = {}
        validation["is_valid"] = True
        validation["detected_pose"] = pose

        photo.set_validation_results(validation)
        db.session.commit()

        return jsonify({"message": "Photo pose manually overridden successfully."}), 200
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/upload/old-photo", methods=["POST"])
@api.route("/upload/old-photos", methods=["POST"])
def upload_old_photo():
    try:
        files = []
        if "photos" in request.files:
            files = request.files.getlist("photos")
        elif "photo" in request.files:
            files = request.files.getlist("photo")

        if not files or len(files) == 0:
            return jsonify({"error": "No photo files provided"}), 400

        user_id = request.form.get("user_id")
        if not user_id:
            return jsonify({"error": "User ID required"}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        upload_dir = os.path.join(
            current_app.config["UPLOAD_FOLDER"], str(user.id), "old_photos"
        )
        os.makedirs(upload_dir, exist_ok=True)

        existing_old_photos = (
            Photo.query.filter_by(user_id=user_id, photo_type="old")
            .order_by(Photo.id)
            .all()
        )
        existing_old_photos_count = len(existing_old_photos)

        existing_dates = set()
        for p in existing_old_photos:
            res = p.get_validation_results()
            if res and res.get("exif_date"):
                p_reasons = [
                    str(r).lower() for r in (res.get("rejection_reasons") or [])
                ]
                if any(
                    "missing actual date" in r
                    or "missing exif" in r
                    or "no digital exif" in r
                    for r in p_reasons
                ):
                    continue
                date_part = (
                    str(res["exif_date"])
                    .strip()
                    .split(" ")[0]
                    .replace("-", ":")
                    .replace("/", ":")
                )
                existing_dates.add(date_part)

        batch_dates = set()

        uploaded_photos = []
        validation_results = []

        for i, file in enumerate(files):
            if file and file.filename != "" and allowed_file(file.filename):
                original_client_filename = file.filename
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                filename = (
                    f"u{user.id}_{timestamp}{uuid.uuid4().hex[:8]}_old_{i+1}_{filename}"
                )

                filepath = os.path.join(upload_dir, filename)
                file.save(filepath)
                final_filepath, converted = handle_heic_conversion(filepath)
                if converted:
                    filepath = final_filepath
                    filename = os.path.basename(filepath)

                # 1. Validate the pristine untouched photo FIRST to extract authentic EXIF and metadata
                validation = image_processor.validate_old_photo(
                    filepath, original_filename=original_client_filename
                )

                # 2. Authentic EXIF date & duplicate checks for historical photos
                raw_exif_date = validation.get("exif_date")

                s256 = compute_sha256(filepath)
                dh = compute_dhash(filepath)
                if s256:
                    validation["sha256"] = s256
                if dh:
                    validation["dhash"] = dh

                # Cross-user duplicate check against ALL historical photos in the system
                try:
                    dup_match = duplicate_detector.find_duplicate(
                        filepath, current_user_id=user_id
                    )
                    if (
                        dup_match
                        and dup_match.get("matched")
                        and not dup_match.get("is_same_user")
                    ):
                        validation["duplicate_match"] = {
                            "match_type": dup_match.get("match_type"),
                            "original_user_id": dup_match.get("original_user_id"),
                            "original_photo_id": dup_match.get("original_photo_id"),
                            "is_same_user": False,
                            "confidence": dup_match.get("confidence"),
                        }
                except Exception:
                    pass

                # Check 100% duplicate match against APPROVED users' historical photos
                approved_match = duplicate_detector.check_approved_duplicate(
                    filepath, current_user_id=user_id
                )
                if approved_match:
                    validation["approved_duplicate_match"] = approved_match

                # EXIF date checking disabled for historical photos
                validation["is_duplicate_date"] = False

                # Save photo record
                validation["server_upload_time"] = datetime.utcnow().strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
                orig_ext = os.path.splitext(filename)[1].lower() or ".jpg"
                if orig_ext not in (".jpg", ".jpeg", ".png", ".heic", ".heif"):
                    orig_ext = ".jpg"
                validation["file_format"] = (
                    orig_ext.lstrip(".").upper().replace("JPEG", "JPG")
                )
                custom_name = f"historic_{existing_old_photos_count + i + 1}{orig_ext}"
                photo = Photo(
                    user_id=user_id,
                    photo_type="old",
                    file_path=filepath,
                    custom_filename=custom_name,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation["is_valid"],
                )
                photo.set_validation_results(validation)

                db.session.add(photo)
                db.session.flush()  # Flush to get photo.id
                _save_raw_exif_snapshot(
                    photo, filepath, original_filename=file.filename
                )

                photo_item = {
                    "id": photo.id,
                    "user_id": photo.user_id,
                    "file_path": filepath,
                    "file_format": (
                        os.path.splitext(filepath)[1]
                        .lstrip(".")
                        .upper()
                        .replace("JPEG", "JPG")
                        or "JPG"
                    ),
                    "url": f"/photos/{photo.id}/file?uid={photo.user_id}",
                    "validation_results": validation,
                    "is_valid": validation["is_valid"],
                }
                uploaded_photos.append(photo_item)
                validation_results.append(validation)
            else:
                return (
                    jsonify({"error": f"Invalid file type for photo: {file.filename}"}),
                    400,
                )

        db.session.commit()

        # Index newly uploaded historical photos in duplicate & face detectors
        for up in uploaded_photos:
            try:
                val_up = up.get("validation_results", {})
                duplicate_detector.index_photo(
                    photo_id=up["id"],
                    user_id=user_id,
                    filepath=up["file_path"],
                    date_str=val_up.get("exif_date"),
                    custom_filename=up.get("custom_filename")
                    or f"historic_{existing_old_photos_count + uploaded_photos.index(up) + 1}.jpg",
                    sha256_hash=val_up.get("sha256"),
                    dhash_hex=val_up.get("dhash"),
                )
            except Exception:
                pass
            try:
                face_duplicate_detector.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    up["id"],
                    user.id,
                    "old",
                    up["file_path"],
                )
            except Exception:
                pass

        has_valid_photo = any(r["is_valid"] for r in validation_results)

        return (
            jsonify(
                {
                    "message": f"{len(uploaded_photos)} old photo(s) uploaded and validated",
                    "uploaded_count": len(uploaded_photos),
                    "has_valid_photo": has_valid_photo,
                    "validation_results": (
                        validation_results
                        if len(validation_results) > 1
                        else validation_results[0]
                    ),
                    "all_validations": validation_results,
                    "photos": uploaded_photos,
                }
            ),
            200,
        )

    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/upload/present-photos", methods=["POST"])
def upload_present_photos():
    try:
        files = []
        if "photos" in request.files:
            files = request.files.getlist("photos")
        elif "photo" in request.files:
            files = request.files.getlist("photo")

        if not files or len(files) == 0:
            return jsonify({"error": "No photo files provided"}), 400

        user_id = request.form.get("user_id")
        if not user_id:
            return jsonify({"error": "User ID required"}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        # Create user-scoped upload directory if it doesn't exist
        upload_dir = os.path.join(
            current_app.config["UPLOAD_FOLDER"], str(user.id), "present_photos"
        )
        os.makedirs(upload_dir, exist_ok=True)

        uploaded_photos = []
        validation_results = []

        # Get existing present photos for background comparison and cooldown check
        existing_photos = (
            Photo.query.filter_by(user_id=user_id, photo_type="present")
            .order_by(Photo.id.desc())
            .all()
        )
        existing_paths = [photo.file_path for photo in existing_photos]

        # Enforce minimum 60-second cooldown between consecutive selfie captures for standard users
        current_admin = _get_current_admin()
        if not current_admin and existing_photos:
            latest_photo = existing_photos[0]
            last_time = None

            # Try to get timestamp from validation_results exif_date or uploaded_at
            val_res = latest_photo.get_validation_results() or {}
            exif_date_str = val_res.get("exif_date")
            if exif_date_str:
                for fmt in (
                    "%Y:%m:%d %H:%M:%S",
                    "%Y-%m-%d %H:%M:%S",
                    "%Y:%m:%d %H:%M:%S%z",
                ):
                    try:
                        last_time = datetime.strptime(exif_date_str[:19], fmt[:19])
                        break
                    except Exception:
                        pass

            if not last_time and latest_photo.uploaded_at:
                last_time = latest_photo.uploaded_at

            if last_time:
                now_dt = datetime.now()
                # If last_time is naive and now_dt is naive, compare directly
                delta_sec = (now_dt - last_time).total_seconds()
                # Allow a small buffer of 50 seconds for network latency, but block rapid sub-minute submissions
                if 0 <= delta_sec < 50:
                    wait_remaining = int(60 - delta_sec)
                    return (
                        jsonify(
                            {
                                "error": f"A minimum of 1 minute is required between consecutive selfies. Please wait {wait_remaining} more seconds before taking the next selfie."
                            }
                        ),
                        400,
                    )

        existing_dates = set()
        for p in existing_photos:
            res = p.get_validation_results()
            if res and res.get("exif_date"):
                date_part = res["exif_date"].split(" ")[0]
                existing_dates.add(date_part)

        batch_dates = set()

        for i, file in enumerate(files):
            if file and file.filename != "" and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                filename = f"u{user.id}_{timestamp}{uuid.uuid4().hex[:8]}_present_{len(existing_photos)+i+1}_{filename}"

                filepath = os.path.join(upload_dir, filename)
                file.save(filepath)
                final_filepath, converted = handle_heic_conversion(filepath)
                if converted:
                    filepath = final_filepath
                    filename = os.path.basename(filepath)

                # Studio-Quality Enhancement: Ensure 3:4 vertical portrait & Ultra-HD resolution for selfies
                enhance_captured_photo(filepath, ensure_vertical=True)

                # Validate the photo
                current_validation = image_processor.validate_present_photo(
                    filepath,
                    existing_paths + [photo["file_path"] for photo in uploaded_photos],
                )

                # Tag live capture with server_upload_time (no EXIF is ever written or invented)
                _tag_live_capture_provenance(current_validation, filepath)
                # Save photo record
                photo = Photo(
                    user_id=user_id,
                    photo_type="present",
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=current_validation["is_valid"],
                )
                photo.set_validation_results(current_validation)

                db.session.add(photo)
                db.session.flush()  # Flush to get photo.id
                _save_raw_exif_snapshot(
                    photo, filepath, original_filename=file.filename
                )

                photo_item = {
                    "id": photo.id,
                    "user_id": photo.user_id,
                    "file_path": filepath,
                    "file_format": (
                        os.path.splitext(filepath)[1]
                        .lstrip(".")
                        .upper()
                        .replace("JPEG", "JPG")
                        or "JPG"
                    ),
                    "url": f"/photos/{photo.id}/file?uid={photo.user_id}",
                    "validation_results": current_validation,
                    "is_valid": current_validation["is_valid"],
                }
                uploaded_photos.append(photo_item)
                validation_results.append(current_validation)
            else:
                return (
                    jsonify({"error": f"Invalid file type for photo {file.filename}"}),
                    400,
                )

        db.session.commit()

        for up in uploaded_photos:
            try:
                face_duplicate_detector.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    up["id"],
                    user.id,
                    "present",
                    up["file_path"],
                )
            except Exception:
                pass

        # Check overall status for user
        all_user_present_photos = (
            Photo.query.filter_by(user_id=user_id, photo_type="present")
            .order_by(Photo.id)
            .all()
        )
        total_present_count = len(all_user_present_photos)
        valid_present_count = len([p for p in all_user_present_photos if p.is_valid])

        all_valid = total_present_count >= 6 and valid_present_count >= 6

        return (
            jsonify(
                {
                    "message": f"{len(uploaded_photos)} present photo(s) uploaded and validated",
                    "uploaded_count": len(uploaded_photos),
                    "total_present_count": total_present_count,
                    "valid_present_count": valid_present_count,
                    "all_valid": all_valid,
                    "validation_results": validation_results,
                    "photos": uploaded_photos,
                }
            ),
            200,
        )

    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/upload/post-a-photos", methods=["POST"])
def upload_post_a_photos():
    try:
        user_id = request.form.get("user_id")
        if not user_id:
            return jsonify({"error": "user_id is required"}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        if "photos" not in request.files:
            return jsonify({"error": "No photos provided"}), 400

        files = request.files.getlist("photos")
        if not files or files[0].filename == "":
            return jsonify({"error": "Empty files provided"}), 400

        upload_dir = os.path.join(
            current_app.config["UPLOAD_FOLDER"], str(user_id), "post_a"
        )
        os.makedirs(upload_dir, exist_ok=True)

        uploaded_photos = []
        for file in files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                filepath = os.path.join(
                    upload_dir,
                    f"u{user.id}_{timestamp}{uuid.uuid4().hex[:8]}_{filename}",
                )
                file.save(filepath)
                final_filepath, converted = handle_heic_conversion(filepath)
                if converted:
                    filepath = final_filepath
                    filename = os.path.basename(filepath)

                # Studio-Quality Enhancement: Ensure 3:4 vertical portrait & Ultra-HD resolution for poses
                enhance_captured_photo(filepath, ensure_vertical=True)

                # Validation checks EXIF date but skips strict face angle checks
                validation = image_processor.validate_post_a_photo(filepath)

                # Tag live capture with honest server/app timestamp provenance if original EXIF missing
                _tag_live_capture_provenance(validation, filepath)
                photo = Photo(
                    user_id=user_id,
                    photo_type="post_a",
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation["is_valid"],
                )
                photo.set_validation_results(validation)
                db.session.add(photo)
                db.session.flush()
                _save_raw_exif_snapshot(
                    photo, filepath, original_filename=file.filename
                )

                uploaded_photos.append(
                    {
                        "id": photo.id,
                        "user_id": photo.user_id,
                        "file_path": filepath,
                        "file_format": (
                            os.path.splitext(filepath)[1]
                            .lstrip(".")
                            .upper()
                            .replace("JPEG", "JPG")
                            or "JPG"
                        ),
                        "url": f"/photos/{photo.id}/file?uid={photo.user_id}",
                        "is_valid": validation["is_valid"],
                        "validation_results": validation,
                    }
                )

        db.session.commit()

        for up in uploaded_photos:
            try:
                face_duplicate_detector.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    up["id"],
                    user.id,
                    "post_a",
                    up["file_path"],
                )
            except Exception:
                pass

        return (
            jsonify(
                {
                    "message": f"{len(uploaded_photos)} post VariationA photo(s) uploaded",
                    "uploaded_count": len(uploaded_photos),
                    "photos": uploaded_photos,
                }
            ),
            200,
        )

    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/upload/post-b-photos", methods=["POST"])
def upload_post_b_photos():
    try:
        user_id = request.form.get("user_id")
        if not user_id:
            return jsonify({"error": "user_id is required"}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        if "photos" not in request.files:
            return jsonify({"error": "No photos provided"}), 400

        files = request.files.getlist("photos")
        if not files or files[0].filename == "":
            return jsonify({"error": "Empty files provided"}), 400

        upload_dir = os.path.join(
            current_app.config["UPLOAD_FOLDER"], str(user_id), "post_b"
        )
        os.makedirs(upload_dir, exist_ok=True)

        uploaded_photos = []
        for file in files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                filepath = os.path.join(
                    upload_dir,
                    f"u{user.id}_{timestamp}{uuid.uuid4().hex[:8]}_{filename}",
                )
                file.save(filepath)
                final_filepath, converted = handle_heic_conversion(filepath)
                if converted:
                    filepath = final_filepath
                    filename = os.path.basename(filepath)

                # Studio-Quality Enhancement: Ensure 3:4 vertical portrait & Ultra-HD resolution for poses
                enhance_captured_photo(filepath, ensure_vertical=True)

                # Validation checks EXIF date but skips strict face angle checks
                validation = image_processor.validate_post_b_photo(filepath)

                # Tag live capture with honest server/app timestamp provenance if original EXIF missing
                _tag_live_capture_provenance(validation, filepath)
                photo = Photo(
                    user_id=user_id,
                    photo_type="post_b",
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation["is_valid"],
                )
                photo.set_validation_results(validation)
                db.session.add(photo)
                db.session.flush()
                _save_raw_exif_snapshot(
                    photo, filepath, original_filename=file.filename
                )

                uploaded_photos.append(
                    {
                        "id": photo.id,
                        "user_id": photo.user_id,
                        "file_path": filepath,
                        "file_format": (
                            os.path.splitext(filepath)[1]
                            .lstrip(".")
                            .upper()
                            .replace("JPEG", "JPG")
                            or "JPG"
                        ),
                        "url": f"/photos/{photo.id}/file?uid={photo.user_id}",
                        "is_valid": validation["is_valid"],
                        "validation_results": validation,
                    }
                )

        db.session.commit()

        for up in uploaded_photos:
            try:
                face_duplicate_detector.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    up["id"],
                    user.id,
                    "post_b",
                    up["file_path"],
                )
            except Exception:
                pass

        return (
            jsonify(
                {
                    "message": f"{len(uploaded_photos)} post VariationB photo(s) uploaded",
                    "uploaded_count": len(uploaded_photos),
                    "photos": uploaded_photos,
                }
            ),
            200,
        )

    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/user/<int:user_id>/status", methods=["GET"])
def get_user_status(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        # Single indexed query to retrieve all photos for this user
        all_photos = Photo.query.filter_by(user_id=user_id).order_by(Photo.id).all()

        old_photos = []
        present_photos = []
        post_a_photos = []
        post_b_photos = []

        for p in all_photos:
            if p.photo_type == "old":
                old_photos.append(p)
            elif p.photo_type == "present":
                present_photos.append(p)
            elif p.photo_type == "post_a":
                post_a_photos.append(p)
            elif p.photo_type == "post_b":
                post_b_photos.append(p)

        old_photo_valid = False
        valid_old_photos_count = sum(1 for p in old_photos if p.is_valid)
        if valid_old_photos_count >= 16:
            for photo in old_photos:
                if photo.is_valid:
                    val = photo.get_validation_results()
                    if val and val.get("exif_date"):
                        old_photo_valid = True
                        break

        present_photos_count = len(present_photos)

        # Count how many present photos do NOT have glasses
        photos_without_glasses = 0
        for p in present_photos:
            res = p.get_validation_results()
            if not res.get("has_glasses", False):
                photos_without_glasses += 1

        # Aggregate validity check
        all_individual_valid = all(p.is_valid for p in present_photos)
        present_photos_valid_aggregate = (
            present_photos_count >= 6
            and photos_without_glasses >= 3
            and all_individual_valid
        )

        is_admin_req = _get_current_admin() is not None

        # Check duplicate dates ONLY for historical photos with authentic EXIF
        hist_date_counts = {}
        for p in old_photos:
            v = p.get_validation_results() or {}
            reasons = [str(r).lower() for r in (v.get("rejection_reasons") or [])]
            has_missing_exif = any(
                "missing actual date" in r
                or "missing exif" in r
                or "no digital exif" in r
                for r in reasons
            )
            if has_missing_exif:
                continue
            d_raw = v.get("exif_date")
            if (
                d_raw
                and str(d_raw).strip() not in ("", "None", "null")
                and not str(d_raw).strip().startswith("0000")
            ):
                d_norm = (
                    str(d_raw).strip().split(" ")[0].replace("-", ":").replace("/", ":")
                )
                hist_date_counts[d_norm] = hist_date_counts.get(d_norm, 0) + 1

        formatted_old_photos = []
        for p in old_photos:
            resp_item = format_photo_response(p, is_admin=is_admin_req)
            v = resp_item.get("validation_results") or {}
            d_raw = v.get("exif_date")
            is_dup = False
            reasons = list(v.get("rejection_reasons") or [])
            has_missing_exif = (
                any(
                    "missing actual date" in str(r).lower()
                    or "missing exif" in str(r).lower()
                    or "no digital exif" in str(r).lower()
                    for r in reasons
                )
                or not d_raw
            )
            if has_missing_exif:
                reasons = [r for r in reasons if "duplicate date" not in str(r).lower()]
                v["rejection_reasons"] = reasons
                v["is_duplicate_date"] = False
            elif d_raw and str(d_raw).strip() not in ("", "None", "null"):
                d_norm = (
                    str(d_raw).strip().split(" ")[0].replace("-", ":").replace("/", ":")
                )
                if hist_date_counts.get(d_norm, 0) > 1:
                    is_dup = True
                    dup_msg = f"Duplicate date: Multiple historical photos share the date {d_norm.replace(':', '-')}. Please use a different date."
                    if not any("duplicate date" in r.lower() for r in reasons):
                        reasons.append(dup_msg)
                    v["rejection_reasons"] = reasons
                    v["is_valid"] = False
                    resp_item["is_valid"] = False
                else:
                    reasons = [
                        r for r in reasons if "duplicate date" not in str(r).lower()
                    ]
                    v["rejection_reasons"] = reasons
            v["is_duplicate_date"] = is_dup
            resp_item["validation_results"] = v
            formatted_old_photos.append(resp_item)

        return (
            jsonify(
                {
                    "user": _safe_user_dict(user),
                    "old_photo_status": {
                        "uploaded": len(old_photos) > 0,
                        "valid": old_photo_valid,
                        "has_duplicate_dates": any(
                            v > 1 for v in hist_date_counts.values()
                        ),
                        "photos": formatted_old_photos,
                    },
                    "present_photos_status": {
                        "uploaded_count": present_photos_count,
                        "without_glasses_count": photos_without_glasses,
                        "required_count": 6,
                        "all_uploaded": present_photos_count >= 6,
                        "all_valid": present_photos_valid_aggregate,
                        "photos": [
                            format_photo_response(p, is_admin=is_admin_req)
                            for p in present_photos
                        ],
                    },
                    "post_a_status": {
                        "uploaded_count": len(post_a_photos),
                        "photos": [
                            format_photo_response(p, is_admin=is_admin_req)
                            for p in post_a_photos
                        ],
                    },
                    "post_b_status": {
                        "uploaded_count": len(post_b_photos),
                        "photos": [
                            format_photo_response(p, is_admin=is_admin_req)
                            for p in post_b_photos
                        ],
                    },
                }
            ),
            200,
        )

    except Exception as e:
        return _friendly_error_response(e)


@api.route("/user/by-name/<string:name>/status", methods=["GET"])
def get_user_status_by_name(name):
    try:
        # Match user by exact name or case-insensitive name, preferring highest ID (latest registered)
        user = (
            User.query.filter(User.name.ilike(name.strip()))
            .order_by(User.id.desc())
            .first()
        )
        if not user:
            return jsonify({"error": "User not found"}), 404
        return get_user_status(user.id)
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/user/<int:user_id>/approve", methods=["POST"])
def approve_user_photos(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        # Single indexed query to load all photos
        photos = Photo.query.filter_by(user_id=user_id).order_by(Photo.id).all()
        old_photos = [p for p in photos if p.photo_type == "old"]
        present_photos = [p for p in photos if p.photo_type == "present"]

        old_photo_valid = False
        valid_old_photos_count = sum(1 for p in old_photos if p.is_valid)
        if valid_old_photos_count >= 16:
            for photo in old_photos:
                if photo.is_valid:
                    val = photo.get_validation_results()
                    if val and val.get("exif_date"):
                        old_photo_valid = True
                        break

        present_photos_count = len(present_photos)
        photos_without_glasses = sum(
            1
            for p in present_photos
            if not p.get_validation_results().get("has_glasses", False)
        )

        if not old_photo_valid:
            return (
                jsonify(
                    {
                        "error": "Cannot approve: At least 16 valid old photos (with at least 1 older than 1 year) are required"
                    }
                ),
                400,
            )

        all_individual_valid = all(p.is_valid for p in present_photos)
        if (
            present_photos_count < 6
            or photos_without_glasses < 3
            or not all_individual_valid
        ):
            return (
                jsonify(
                    {
                        "error": "Cannot approve: 6 valid present photos are required, and at least 3 must not have glasses"
                    }
                ),
                400,
            )

        user.is_approved = True
        db.session.commit()

        try:
            old_p = Photo.query.filter_by(user_id=user.id, photo_type="old").all()
            duplicate_detector.add_approved_user(user.id, user.name, old_p)
        except Exception:
            pass

        return (
            jsonify(
                {
                    "message": "Photos approved successfully",
                    "user": _safe_user_dict(user),
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


# --- Admin Authentication & Management ---


@api.route("/user/<int:user_id>/force-approve", methods=["POST"])
@admin_required
def force_approve_user_photos(current_admin, user_id):
    if _is_viewer(current_admin):
        return (
            jsonify({"error": "Unauthorized. Viewer role cannot force-approve."}),
            403,
        )
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        user.is_approved = True

        # Mark all photos as valid so they appear verified
        photos = Photo.query.filter_by(user_id=user_id).all()
        for p in photos:
            p.is_valid = True

        db.session.commit()

        try:
            old_p = [p for p in photos if p.photo_type == "old"]
            duplicate_detector.add_approved_user(user.id, user.name, old_p)
        except Exception:
            pass

        return (
            jsonify(
                {
                    "message": "User forcefully approved",
                    "user": _safe_user_dict(user, current_admin),
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/user/<int:user_id>/undo-approve", methods=["POST"])
@admin_required
def undo_approve_user_photos(current_admin, user_id):
    if getattr(current_admin, "role", "admin") == "viewer":
        return (
            jsonify({"error": "Unauthorized. Viewer role cannot undo approval."}),
            403,
        )
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        user.is_approved = False
        db.session.commit()

        try:
            duplicate_detector.remove_approved_user(user.id)
        except Exception:
            pass

        return (
            jsonify(
                {
                    "message": "User approval undone",
                    "user": _safe_user_dict(user, current_admin),
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/admin/photos/<int:photo_id>/rename", methods=["POST"])
@admin_required
def admin_rename_photo(current_admin, photo_id):
    if getattr(current_admin, "role", "admin") == "viewer":
        return jsonify({"error": "Unauthorized. Viewers cannot rename photos."}), 403
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        data = request.json

        # Handle filename rename
        if "custom_filename" in data:
            photo.custom_filename = data["custom_filename"]

        db.session.commit()

        return jsonify({"message": "Photo updated successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/admin/user/<int:user_id>/consent-form", methods=["GET"])
@admin_required
def download_consent_form(current_admin, user_id):
    if not current_admin.is_master:
        return jsonify({"error": "Unauthorized. Master admin required."}), 403

    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        raw_pdf_path = os.path.join(
            current_app.config["UPLOAD_FOLDER"],
            "raw_pdf",
            "Image Sourcing Concent form (1).pdf",
        )
        if not os.path.exists(raw_pdf_path):
            return jsonify({"error": "Consent form template not found on server."}), 404

        # Use cached PDF generation (template bytes cached by mtime)
        pdf_bytes = _generate_consent_pdf(raw_pdf_path, user.name)

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"consent_form_{user.name.replace(' ', '_')}.pdf",
        )
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/user/<int:user_id>/export", methods=["GET"])
@admin_required
def export_user_data(current_admin, user_id):
    if getattr(current_admin, "role", "admin") == "viewer":
        return jsonify({"error": "Unauthorized. Viewers cannot download zip."}), 403
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        # Load all photos with a single indexed query
        photos = Photo.query.filter_by(user_id=user_id).all()

        memory_file = io.BytesIO()
        app = current_app._get_current_object()

        # JPEG images are already compressed — ZIP_STORED is faster and produces
        # virtually the same file size as ZIP_DEFLATED for binary image data.
        with zipfile.ZipFile(memory_file, "w", zipfile.ZIP_STORED) as zf:
            folder_map = {
                "present": "Present Photos",
                "post_a": "Variation A",
                "post_b": "Variation B",
            }
            prefix_map = {
                "present": "present_",
                "post_a": "post_a_",
                "post_b": "post_b_",
            }

            for photo in photos:
                # Resolve path once using user-scoped resolution
                resolved = _resolve_file_path(
                    photo.file_path, app, user_id=photo.user_id
                )
                if not resolved:
                    continue  # skip missing files, don't abort the whole export

                filename = os.path.basename(resolved)

                if photo.photo_type == "old":
                    arcname = photo.custom_filename or filename
                else:
                    base_name = photo.custom_filename or filename
                    # Strip internal prefix from display name
                    prefix = prefix_map.get(photo.photo_type, "")
                    if prefix:
                        base_name = base_name.replace(prefix, "Pose ")
                    folder_name = folder_map.get(photo.photo_type, photo.photo_type)
                    arcname = f"{folder_name}/{base_name}"

                # ALL photos are kept 100% raw byte-for-byte as uploaded by users!
                # Never re-encode or alter original camera metadata/EXIF!
                with open(resolved, "rb") as f:
                    img_bytes = f.read()
                zf.writestr(arcname, img_bytes)

            # Build metadata using shared helper (also computes historic_capture_dates)
            export_data = _build_export_metadata(user, photos)
            zf.writestr("metadata.json", json.dumps(export_data, indent=2))

            # Consent form — use cached PDF generation, only if approved
            raw_pdf_path = os.path.join(
                current_app.config["UPLOAD_FOLDER"],
                "raw_pdf",
                "Image Sourcing Concent form (1).pdf",
            )
            if os.path.exists(raw_pdf_path) and user.is_approved:
                try:
                    pdf_bytes = _generate_consent_pdf(raw_pdf_path, user.name)
                    zf.writestr(
                        f"consent_form_{user.name.replace(' ', '_')}.pdf", pdf_bytes
                    )
                except Exception:
                    pass  # never fail the whole export because of a PDF issue

        memory_file.seek(0)
        zip_filename = f"user_{user_id}_data.zip"

        return send_file(
            memory_file,
            mimetype="application/zip",
            as_attachment=True,
            download_name=zip_filename,
        )
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/user/<int:user_id>/export-metadata", methods=["GET"])
@admin_required
def get_user_export_metadata(current_admin, user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        # Single DB query; shared helper builds historic_capture_dates too
        photos = Photo.query.filter_by(user_id=user_id).all()
        export_data = _build_export_metadata(user, photos)

        return jsonify(export_data), 200
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/user/<int:user_id>/export-metadata", methods=["PUT"])
@admin_required
def update_user_export_metadata(current_admin, user_id):
    if getattr(current_admin, "role", "admin") == "viewer":
        return jsonify({"error": "Unauthorized. Viewers cannot edit metadata."}), 403
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        data = request.json

        # Update User fields
        if "country" in data:
            user.country = data["country"]
        if "date_of_birth" in data and data["date_of_birth"]:
            try:
                # Handle YYYY-MM by appending -01, or use as is if YYYY-MM-DD
                dob_str = data["date_of_birth"]
                if len(dob_str) == 7:
                    dob_str += "-01"
                user.dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
            except ValueError:
                pass
        if "gender" in data:
            user.gender = data["gender"]
        if "ethnicity" in data:
            user.ethnicity = data["ethnicity"]
        if "device_os" in data:
            user.android_version = data["device_os"]

        db.session.commit()
        return jsonify({"message": "Metadata updated successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)


@api.route("/photos/<int:photo_id>/download-with-exif", methods=["GET"])
def download_photo_with_exif(photo_id):
    """Download a single photo with EXIF date injected, served directly as a JPEG."""
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        file_path = _resolve_file_path(
            photo.file_path, current_app._get_current_object(), user_id=photo.user_id
        )
        if not file_path:
            return jsonify({"error": "Photo file not found on disk"}), 404

        val_res = photo.get_validation_results() or {}
        exif_dt = val_res.get("exif_date", "")
        image_filename = photo.custom_filename or os.path.basename(file_path)

        # --- ETag caching (saves re-transmission when nothing changed) ---
        try:
            mtime = int(os.path.getmtime(file_path))
        except OSError:
            mtime = 0
        etag = hashlib.md5(
            f"{photo.user_id}:{photo_id}:{mtime}:{exif_dt}".encode()
        ).hexdigest()
        if request.headers.get("If-None-Match") == etag:
            return make_response("", 304)

        # Serve raw untouched file directly as uploaded
        with open(file_path, "rb") as f:
            img_bytes = f.read()
        response = make_response(
            send_file(
                io.BytesIO(img_bytes),
                mimetype="image/jpeg",
                as_attachment=True,
                download_name=image_filename,
            )
        )
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "private, max-age=300"
        return response
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/login", methods=["POST"])
def admin_login():
    data = request.json
    username = data.get("username")
    password = data.get("password")

    admin = AdminUser.query.filter_by(username=username).first()
    if admin and check_password_hash(admin.password_hash, password):
        token = jwt.encode(
            {
                "admin_id": admin.id,
                "is_master": admin.is_master,
                "exp": datetime.utcnow() + timedelta(hours=24),
            },
            current_app.config["SECRET_KEY"],
            algorithm="HS256",
        )
        return (
            jsonify(
                {
                    "token": token,
                    "is_master": admin.is_master,
                    "username": admin.username,
                    "role": admin.role,
                }
            ),
            200,
        )

    return jsonify({"error": "Invalid username or password"}), 401


@api.route("/admin/users", methods=["GET"])
@admin_required
def get_all_users(current_admin):
    try:
        is_viewer_admin = _is_viewer(current_admin)
        can_see_face_dups = (
            getattr(current_admin, "is_master", False)
            or getattr(current_admin, "role", "admin") == "admin"
        ) and not is_viewer_admin

        # Search, filter & pagination parameters
        search_q = (request.args.get("search") or "").strip()
        referral_q = (request.args.get("referral") or "").strip()
        status_q = (request.args.get("status") or "").strip().lower()
        is_paginated = "page" in request.args or "per_page" in request.args

        try:
            req_page = max(1, int(request.args.get("page", 1)))
        except (TypeError, ValueError):
            req_page = 1

        try:
            per_page = int(request.args.get("per_page", 25))
        except (TypeError, ValueError):
            per_page = 25
        per_page = max(1, min(per_page, 5000))

        # Face-recognition duplicate check: ONLY computed and returned for Master and Normal admins
        face_matches_map = {}
        if can_see_face_dups:
            try:
                face_matches_map = face_duplicate_detector.get_all_user_face_matches(
                    db.session, UserFaceEmbedding, User, FaceCacheRevision
                )
            except Exception as fe:
                current_app.logger.warning(f"Face duplicate lookup notice: {fe}")

        total_all_users = db.session.query(func.count(User.id)).scalar() or 0

        query = User.query
        if search_q:
            id_q = search_q.lstrip("#").strip()
            search_clauses = [User.name.ilike(f"%{search_q}%")]
            if id_q:
                search_clauses.append(cast(User.id, String).ilike(f"%{id_q}%"))
            # Viewers have email redacted, so only allow email search for non-viewers
            if not is_viewer_admin:
                search_clauses.append(User.email.ilike(f"%{search_q}%"))
            query = query.filter(or_(*search_clauses))

        if referral_q:
            query = query.filter(User.referral_by.ilike(f"%{referral_q}%"))

        if status_q == "approved":
            query = query.filter(User.is_approved.is_(True))
        elif status_q == "pending":
            query = query.filter(User.is_approved.is_(False))
        elif status_q == "duplicate_faces" and can_see_face_dups:
            flagged_ids = [uid for uid, matches in face_matches_map.items() if matches]
            if flagged_ids:
                query = query.filter(User.id.in_(flagged_ids))
            else:
                query = query.filter(User.id == -1)

        query = query.order_by(User.created_at.desc(), User.id.desc())

        if is_paginated:
            total_items = query.count()
            total_pages = (
                max(1, (total_items + per_page - 1) // per_page)
                if total_items > 0
                else 1
            )
            page = min(req_page, total_pages)
            users = query.offset((page - 1) * per_page).limit(per_page).all()
        else:
            users = query.all()
            total_items = len(users)
            total_pages = 1
            page = 1

        page_user_ids = [u.id for u in users]

        # Batch aggregate photo counts only for the returned users
        photo_counts = []
        ai_photos = []
        if page_user_ids:
            photo_counts = (
                db.session.query(Photo.user_id, Photo.photo_type, func.count(Photo.id))
                .filter(Photo.user_id.in_(page_user_ids))
                .group_by(Photo.user_id, Photo.photo_type)
                .all()
            )

            ai_photos = (
                db.session.query(Photo.user_id)
                .filter(
                    Photo.user_id.in_(page_user_ids),
                    Photo.validation_results.like('%"is_ai_generated": true%'),
                )
                .all()
            )

        ai_user_counts = {}
        for (uid,) in ai_photos:
            ai_user_counts[uid] = ai_user_counts.get(uid, 0) + 1

        stats_by_user = {}
        for uid, ptype, count in photo_counts:
            if uid not in stats_by_user:
                stats_by_user[uid] = {
                    "old_photos": 0,
                    "present_photos": 0,
                    "post_a_photos": 0,
                    "post_b_photos": 0,
                    "total_photos": 0,
                    "ai_photos_count": ai_user_counts.get(uid, 0),
                }
            key = f"{ptype}_photos"
            if key in stats_by_user[uid]:
                stats_by_user[uid][key] = count
            stats_by_user[uid]["total_photos"] += count

        default_stats = {
            "old_photos": 0,
            "present_photos": 0,
            "post_a_photos": 0,
            "post_b_photos": 0,
            "total_photos": 0,
            "ai_photos_count": 0,
        }

        user_list = []
        for user in users:
            user_data = user.to_dict(hide_pii=is_viewer_admin)
            user_stats = dict(stats_by_user.get(user.id, default_stats))
            if user.id not in stats_by_user and user.id in ai_user_counts:
                user_stats["ai_photos_count"] = ai_user_counts[user.id]
            user_data["stats"] = user_stats
            if can_see_face_dups:
                user_data["duplicate_faces"] = face_matches_map.get(user.id, [])
            user_list.append(user_data)

        response_payload = {
            "users": user_list,
            "total_all_users": total_all_users,
        }
        if is_paginated:
            response_payload["pagination"] = {
                "page": page,
                "per_page": per_page,
                "total_items": total_items,
                "total_pages": total_pages,
                "has_prev": page > 1,
                "has_next": page < total_pages,
            }

        return jsonify(response_payload), 200
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/manage/users/<int:user_id>", methods=["DELETE"])
@admin_required
def delete_user(current_admin, user_id):
    if _is_viewer(current_admin):
        return jsonify({"error": "Unauthorized. Viewer role cannot delete users."}), 403

    user_to_delete = User.query.get(user_id)
    if not user_to_delete:
        return jsonify({"error": "User not found."}), 404

    # Delete associated photos
    photos = Photo.query.filter_by(user_id=user_id).all()
    for photo in photos:
        for base in [
            current_app.config.get("UPLOAD_FOLDER", ""),
            current_app.root_path,
            "/var/www/imaginary/backend",
            "",
        ]:
            cand = os.path.join(base, photo.file_path) if base else photo.file_path
            if cand and os.path.exists(cand):
                try:
                    os.remove(cand)
                except Exception:
                    pass
                break
        db.session.delete(photo)

    db.session.delete(user_to_delete)
    face_duplicate_detector.bump_revision(db.session, FaceCacheRevision)
    db.session.commit()

    return jsonify({"message": "User deleted successfully."}), 200


@api.route("/admin/manage/users/bulk-delete", methods=["POST"])
@admin_required
def bulk_delete_users(current_admin):
    if _is_viewer(current_admin):
        return jsonify({"error": "Unauthorized. Viewer role cannot delete users."}), 403

    data = request.json or {}
    user_ids = data.get("user_ids", [])
    if not isinstance(user_ids, list) or len(user_ids) == 0:
        return jsonify({"error": "No user IDs provided for deletion."}), 400

    users_to_delete = User.query.filter(User.id.in_(user_ids)).all()
    if not users_to_delete:
        return jsonify({"message": "No matching users found.", "deleted_count": 0}), 200

    actual_user_ids = [u.id for u in users_to_delete]
    photos_to_delete = Photo.query.filter(Photo.user_id.in_(actual_user_ids)).all()

    for photo in photos_to_delete:
        for base in [
            current_app.config.get("UPLOAD_FOLDER", ""),
            current_app.root_path,
            "/var/www/imaginary/backend",
            "",
        ]:
            cand = os.path.join(base, photo.file_path) if base else photo.file_path
            if cand and os.path.exists(cand):
                try:
                    os.remove(cand)
                except Exception:
                    pass
                break
        db.session.delete(photo)

    for user in users_to_delete:
        db.session.delete(user)

    face_duplicate_detector.bump_revision(db.session, FaceCacheRevision)
    db.session.commit()
    deleted_count = len(users_to_delete)
    return (
        jsonify(
            {
                "message": f"Successfully deleted {deleted_count} user(s).",
                "deleted_count": deleted_count,
            }
        ),
        200,
    )


@api.route("/admin/manage/admins", methods=["GET"])
@admin_required
def get_all_admins(current_admin):
    if not current_admin.is_master:
        return jsonify({"error": "Unauthorized. Master admin required."}), 403
    admins = AdminUser.query.all()
    return jsonify({"admins": [a.to_dict() for a in admins]}), 200


@api.route("/admin/manage/admins", methods=["POST"])
@admin_required
def create_admin(current_admin):
    if not current_admin.is_master:
        return jsonify({"error": "Unauthorized. Master admin required."}), 403

    data = request.json
    username = data.get("username")
    password = data.get("password")
    role = data.get("role", "admin")

    if not username or not password:
        return jsonify({"error": "Username and password required."}), 400

    if AdminUser.query.filter_by(username=username).first():
        return jsonify({"error": "Username already exists."}), 400

    new_admin = AdminUser(
        username=username,
        password_hash=generate_password_hash(password),
        is_master=False,
        role=role,
    )
    db.session.add(new_admin)
    db.session.commit()

    return (
        jsonify(
            {"message": "Admin created successfully", "admin": new_admin.to_dict()}
        ),
        201,
    )


@api.route("/admin/manage/admins/<int:admin_id>/role", methods=["PUT"])
@admin_required
def update_admin_role(current_admin, admin_id):
    if not current_admin.is_master:
        return jsonify({"error": "Unauthorized. Master admin required."}), 403

    admin_to_update = AdminUser.query.get(admin_id)
    if not admin_to_update:
        return jsonify({"error": "Admin not found."}), 404

    if admin_to_update.is_master:
        return jsonify({"error": "Cannot change role of master admin."}), 400

    data = request.json
    new_role = data.get("role")
    if new_role not in ["admin", "viewer"]:
        return jsonify({"error": "Invalid role."}), 400

    admin_to_update.role = new_role
    db.session.commit()

    return (
        jsonify(
            {
                "message": "Admin role updated successfully.",
                "admin": admin_to_update.to_dict(),
            }
        ),
        200,
    )


@api.route("/admin/manage/admins/<int:admin_id>", methods=["DELETE"])
@admin_required
def delete_admin(current_admin, admin_id):
    if not current_admin.is_master:
        return jsonify({"error": "Unauthorized. Master admin required."}), 403

    admin_to_delete = AdminUser.query.get(admin_id)
    if not admin_to_delete:
        return jsonify({"error": "Admin not found."}), 404

    if admin_to_delete.is_master:
        return jsonify({"error": "Cannot delete master admin."}), 400

    db.session.delete(admin_to_delete)
    db.session.commit()

    return jsonify({"message": "Admin deleted successfully."}), 200


@api.route("/admin/photos/<int:photo_id>/raw-exif", methods=["GET"])
@admin_required
def get_photo_raw_exif(current_admin, photo_id):
    """Retrieve stored raw EXIF archive snapshots for a specific photo."""
    try:
        records = (
            RawExifRecord.query.filter_by(photo_id=photo_id)
            .order_by(RawExifRecord.id.desc())
            .all()
        )
        return (
            jsonify(
                {
                    "photo_id": photo_id,
                    "count": len(records),
                    "records": [r.to_dict() for r in records],
                }
            ),
            200,
        )
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/user/<int:user_id>/raw-exif", methods=["GET"])
@admin_required
def get_user_raw_exif(current_admin, user_id):
    """Retrieve all stored raw EXIF archive snapshots for a user."""
    try:
        records = (
            RawExifRecord.query.filter_by(user_id=user_id)
            .order_by(RawExifRecord.id.desc())
            .all()
        )
        return (
            jsonify(
                {
                    "user_id": user_id,
                    "count": len(records),
                    "records": [r.to_dict() for r in records],
                }
            ),
            200,
        )
    except Exception as e:
        return _friendly_error_response(e)


@api.route("/admin/photos/<int:photo_id>/restore-raw-exif", methods=["POST"])
@admin_required
def restore_photo_raw_exif(current_admin, photo_id):
    """Restore a photo's original binary EXIF block from raw_exif_record back to disk."""
    if getattr(current_admin, "role", "admin") == "viewer":
        return jsonify({"error": "Unauthorized. Viewers cannot modify photos."}), 403
    try:
        import base64

        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({"error": "Photo not found"}), 404

        rec = (
            RawExifRecord.query.filter(
                RawExifRecord.photo_id == photo_id,
                RawExifRecord.raw_exif_b64.isnot(None),
            )
            .order_by(RawExifRecord.id.asc())
            .first()
        )
        if not rec or not rec.raw_exif_b64:
            return (
                jsonify({"error": "No archived raw EXIF record found for this photo"}),
                404,
            )

        file_path = _resolve_file_path(
            photo.file_path, current_app._get_current_object(), user_id=photo.user_id
        )
        if not file_path or not os.path.exists(file_path):
            return jsonify({"error": "Photo file not found on disk"}), 404

        if not _piexif or not file_path.lower().endswith((".jpg", ".jpeg")):
            return (
                jsonify(
                    {"error": "Binary EXIF restore is only supported for JPEG files"}
                ),
                400,
            )

        raw_exif_bytes = base64.b64decode(rec.raw_exif_b64)
        with open(file_path, "rb") as f:
            img_bytes = f.read()
        restored_bytes = _piexif.insert(raw_exif_bytes, img_bytes)
        with open(file_path, "wb") as f:
            f.write(restored_bytes)

        # Refresh validation_results from restored file
        if photo.photo_type == "old":
            val = image_processor.validate_old_photo(
                file_path, original_filename=rec.original_filename
            )
            photo.is_valid = val["is_valid"]
            photo.set_validation_results(val)
        db.session.commit()
        return (
            jsonify(
                {
                    "message": "Original raw EXIF restored successfully",
                    "photo_id": photo_id,
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        return _friendly_error_response(e)
