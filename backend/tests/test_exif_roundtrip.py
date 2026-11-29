import io
import piexif
from datetime import datetime, timezone, timedelta
from PIL import Image
import pytest

from app import app
from models import db, CaptureSession, CapturePhoto
from storage import storage

def _create_jpeg_bytes(with_exif=False, make="Canon", model="EOS 5D", dt="2018:04:12 10:30:00"):
    """Creates a valid JPEG > 128KB, optionally embedding camera EXIF."""
    img = Image.new("RGB", (1280, 960), color=(120, 160, 200))
    pixels = img.load()
    for i in range(0, 1280, 8):
        for j in range(0, 960, 8):
            pixels[i, j] = ((i * 7) % 255, (j * 11) % 255, (i + j) % 255)

    buf = io.BytesIO()
    if with_exif:
        exif_dict = {
            "0th": {
                piexif.ImageIFD.Make: make.encode("utf-8"),
                piexif.ImageIFD.Model: model.encode("utf-8")
            },
            "Exif": {
                piexif.ExifIFD.DateTimeOriginal: dt.encode("utf-8"),
                piexif.ExifIFD.DateTimeDigitized: dt.encode("utf-8"),
                piexif.ExifIFD.ISOSpeedRatings: 100,
            },
            "GPS": {},
            "1st": {}
        }
        exif_bytes = piexif.dump(exif_dict)
        img.save(buf, format="JPEG", quality=95, exif=exif_bytes)
    else:
        img.save(buf, format="JPEG", quality=95)

    data = buf.getvalue()
    if len(data) < 131072:
        padding = b"\x00" * (131072 - len(data) + 1024)
        data = data + padding
    return data

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c

def test_present_capture_has_honest_synthesized_exif(client):
    """
    Live webcam captures arrive without EXIF.
    The server must synthesize forensically honest EXIF (Make=Imaginary, Model=WebCapture/1.0).
    """
    session_id = "test-live-exif-session-1"
    participant_id = "TEST_LIVE_PART_01"
    raw_webcam_jpeg = _create_jpeg_bytes(with_exif=False)

    with app.app_context():
        # Ensure fresh test session
        old_s = CaptureSession.query.filter_by(participant_id=participant_id).first()
        if old_s:
            CapturePhoto.query.filter_by(session_id=old_s.id).delete()
            db.session.delete(old_s)
            db.session.commit()

        s = CaptureSession(id=session_id, participant_id=participant_id)
        db.session.add(s)
        db.session.commit()

    resp = client.post("/api/capture/upload", data={
        "session_id": session_id,
        "stage": "Present_Neutral",
        "pose_number": "1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "actual_width": "1280",
        "actual_height": "960",
        "file": (io.BytesIO(raw_webcam_jpeg), "webcam_capture.jpg")
    }, content_type="multipart/form-data")

    assert resp.status_code == 202
    photo_id = resp.json["photo_id"]

    with app.app_context():
        photo = CapturePhoto.query.get(photo_id)
        assert photo is not None

        # Authoritative export key has synthesized EXIF
        stored_bytes = storage.get_raw(photo.storage_key)
        assert len(stored_bytes) >= 128 * 1024
        assert stored_bytes[:2] == b"\xff\xd8" # Valid JPEG marker

        exif = piexif.load(stored_bytes)
        make_str = exif["0th"][piexif.ImageIFD.Make].decode()
        model_str = exif["0th"][piexif.ImageIFD.Model].decode()
        dto_str = exif["Exif"][piexif.ExifIFD.DateTimeOriginal].decode()

        assert "Imaginary" in make_str
        assert "WebCapture" in model_str
        assert len(dto_str) >= 19 # YYYY:MM:DD HH:MM:SS format
        assert photo.make == "Imaginary"
        assert photo.model == "WebCapture/1.0"

def test_historical_exif_preserved_untouched(client):
    """
    Historical uploads must have their original camera EXIF and bytes preserved verbatim.
    Never rewrite historical EXIF.
    """
    session_id = "test-hist-exif-session-2"
    participant_id = "TEST_HIST_PART_02"
    historical_dt = "2015:08:20 14:15:30"
    original_jpeg = _create_jpeg_bytes(with_exif=True, make="Nikon", model="D850", dt=historical_dt)

    with app.app_context():
        old_s = CaptureSession.query.filter_by(participant_id=participant_id).first()
        if old_s:
            CapturePhoto.query.filter_by(session_id=old_s.id).delete()
            db.session.delete(old_s)
            db.session.commit()

        s = CaptureSession(id=session_id, participant_id=participant_id)
        db.session.add(s)
        db.session.commit()

    resp = client.post("/api/capture/upload", data={
        "session_id": session_id,
        "stage": "Historical",
        "file": (io.BytesIO(original_jpeg), "old_camera.jpg")
    }, content_type="multipart/form-data")

    assert resp.status_code == 202
    photo_id = resp.json["photo_id"]

    with app.app_context():
        photo = CapturePhoto.query.get(photo_id)
        assert photo is not None

        stored_bytes = storage.get_raw(photo.storage_key)
        stored_exif = piexif.load(stored_bytes)

        # Original camera make and model are preserved
        assert stored_exif["0th"][piexif.ImageIFD.Make].decode() == "Nikon"
        assert stored_exif["0th"][piexif.ImageIFD.Model].decode() == "D850"
        assert stored_exif["Exif"][piexif.ExifIFD.DateTimeOriginal].decode() == historical_dt

        # Photo model records original EXIF date
        assert photo.exif_date is not None
        assert photo.exif_date.year == 2015
        assert photo.make == "Nikon"
        assert photo.model == "D850"

def test_clock_drift_detection(client):
    """
    If client claims captured_at differs from server receipt by > 5 minutes,
    the photo must be flagged under_review.
    """
    session_id = "test-drift-session-3"
    participant_id = "TEST_DRIFT_PART_03"
    raw_jpeg = _create_jpeg_bytes(with_exif=False)

    with app.app_context():
        old_s = CaptureSession.query.filter_by(participant_id=participant_id).first()
        if old_s:
            CapturePhoto.query.filter_by(session_id=old_s.id).delete()
            db.session.delete(old_s)
            db.session.commit()

        s = CaptureSession(id=session_id, participant_id=participant_id)
        db.session.add(s)
        db.session.commit()

    # Tampered client clock: 20 minutes in the past
    tampered_time = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()

    resp = client.post("/api/capture/upload", data={
        "session_id": session_id,
        "stage": "Present_Neutral",
        "pose_number": "1",
        "captured_at": tampered_time,
        "file": (io.BytesIO(raw_jpeg), "drift.jpg")
    }, content_type="multipart/form-data")

    assert resp.status_code == 202
    photo_id = resp.json["photo_id"]

    with app.app_context():
        photo = CapturePhoto.query.get(photo_id)
        assert photo.status == "under_review"
        assert "drift > 5 min" in photo.review_reason

