import io
import json
import zipfile
import re
import pytest
import piexif
from PIL import Image

from app import app
from models import db, CaptureSession, CapturePhoto
from storage import storage
from telus.validator import run_on_zip, preflight_checklist
from telus.layout import is_complete

def _make_dummy_jpeg(min_size_bytes=132000, dt_str="2023:05:15 12:00:00"):
    """Generates a valid JPEG image file with size >= min_size_bytes and DateTimeOriginal EXIF."""
    img = Image.new("RGB", (1200, 1200), color=(100, 150, 200))
    # Add some noise/pixels to prevent extreme jpeg compression
    pixels = img.load()
    for i in range(0, 1200, 10):
        for j in range(0, 1200, 10):
            pixels[i, j] = ((i * 3) % 255, (j * 5) % 255, (i + j) % 255)

    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make: b"Google",
            piexif.ImageIFD.Model: b"Pixel 7"
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: dt_str.encode("utf-8"),
            piexif.ExifIFD.DateTimeDigitized: dt_str.encode("utf-8"),
            piexif.ExifIFD.ISOSpeedRatings: 100,
        },
        "GPS": {},
        "1st": {}
    }
    exif_bytes = piexif.dump(exif_dict)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, exif=exif_bytes)
    data = buf.getvalue()
    if len(data) < min_size_bytes:
        # Pad with zeros inside safe trailing byte payload
        padding = b"\x00" * (min_size_bytes - len(data) + 1024)
        data = data + padding
    return data

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.app_context():
        # Tables are already created
        pass
    with app.test_client() as c:
        yield c

def test_telus_full_session_export_and_validation(client):
    """
    Tests seeding a full 19-photo Telus participant session,
    exporting it via the Telus export route, and executing
    the official validate_folders-final.py script on the result.
    """
    participant_id = "TELUS_AUTO_TEST_999"
    img_bytes = _make_dummy_jpeg(135000)

    with app.app_context():
        # Remove any existing test session with this participant_id
        old_s = CaptureSession.query.filter_by(participant_id=participant_id).first()
        if old_s:
            CapturePhoto.query.filter_by(session_id=old_s.id).delete()
            db.session.delete(old_s)
            db.session.commit()

        # 1. Create Session
        session = CaptureSession(
            id="test-session-uuid-999",
            participant_id=participant_id,
            dob_year=1998,
            dob_month=7,
            country_iso2="IN",
            gender="Male",
            ethnicity="south_asian",
            device_os="Android",
            present_status="accepted"
        )
        db.session.add(session)
        db.session.commit()

        # 2. Add Historical Photos (5 accepted)
        for i in range(1, 6):
            key = storage.put_raw(f"hist_{i}", img_bytes, filename_prefix=f"hist_{i}")
            p = CapturePhoto(
                session_id=session.id,
                stage="Historical",
                pose_number=None,
                storage_key=key,
                byte_size=len(img_bytes),
                mime="image/jpeg",
                status="accepted"
            )
            db.session.add(p)

        # 3. Add Present_Neutral Photos (6 accepted, glasses-free)
        for i in range(1, 7):
            key = storage.put_raw(f"present_{i}", img_bytes, filename_prefix=f"present_{i}")
            p = CapturePhoto(
                session_id=session.id,
                stage="Present_Neutral",
                pose_number=i,
                storage_key=key,
                byte_size=len(img_bytes),
                mime="image/jpeg",
                status="accepted",
                has_glasses=False
            )
            db.session.add(p)

        # 4. Add Pose_Variation_A (poses 1, 2, 3, 4)
        for pose_num in [1, 2, 3, 4]:
            key = storage.put_raw(f"pose_a_{pose_num}", img_bytes, filename_prefix=f"pose_a_{pose_num}")
            p = CapturePhoto(
                session_id=session.id,
                stage="Pose_Variation_A",
                pose_number=pose_num,
                storage_key=key,
                byte_size=len(img_bytes),
                mime="image/jpeg",
                status="accepted"
            )
            db.session.add(p)

        # 5. Add Pose_Variation_B (poses 5, 6, 7, 8)
        for pose_num in [5, 6, 7, 8]:
            key = storage.put_raw(f"pose_b_{pose_num}", img_bytes, filename_prefix=f"pose_b_{pose_num}")
            p = CapturePhoto(
                session_id=session.id,
                stage="Pose_Variation_B",
                pose_number=pose_num,
                storage_key=key,
                byte_size=len(img_bytes),
                mime="image/jpeg",
                status="accepted"
            )
            db.session.add(p)

        db.session.commit()

        # Verify layout helper recognizes completeness
        assert is_complete(session) is True

    # Call Export API
    resp = client.get(f"/api/export/{participant_id}/telus")
    assert resp.status_code == 200, f"Export failed with {resp.status_code}: {resp.data}"
    assert resp.mimetype == "application/zip"

    zip_data = resp.data
    assert len(zip_data) > 0

    # Inspect ZIP structure
    with zipfile.ZipFile(io.BytesIO(zip_data), "r") as zf:
        namelist = zf.namelist()

        # Check metadata.json exists
        meta_name = f"{participant_id}/metadata.json"
        assert meta_name in namelist, f"{meta_name} missing from ZIP"

        meta_content = json.loads(zf.read(meta_name).decode("utf-8"))
        assert re.match(r"^\d{4}-\d{2}$", meta_content["date_of_birth"])
        assert re.match(r"^[A-Z]{2}$", meta_content["country"])
        assert meta_content["gender"] in ("Male", "Female", "Other")
        assert meta_content["ethnicity"] == "south_asian"
        assert meta_content["device_os"] == "Android"

        # Check that no junk files exist
        for name in namelist:
            assert ".DS_Store" not in name
            assert "Thumbs.db" not in name
            # Check file sizes
            if not name.endswith(".json") and not name.endswith("/"):
                info = zf.getinfo(name)
                assert info.file_size >= 128 * 1024, f"File {name} size {info.file_size} is < 128KB"

    # Run the official Telus validator script on the ZIP bytes!
    val_result = run_on_zip(zip_data)
    print("Validator Output:\n", val_result.get("stdout"))
    if val_result.get("stderr"):
        print("Validator Stderr:\n", val_result.get("stderr"))

    # Assert validator passes cleanly
    assert val_result["rc"] == 0, f"Validator script returned non-zero rc={val_result['rc']}"
    assert val_result["invalid"] == 0, f"Validator reported invalid participants: {val_result['invalid']}"

    # Also test the preflight endpoint
    pf_resp = client.get(f"/api/export/{participant_id}/preflight")
    assert pf_resp.status_code == 200
    pf_json = pf_resp.get_json()
    assert pf_json["is_complete"] is True
    checklist = {item["rule"]: item["ok"] for item in pf_json["preflight"]["checklist"]}
    assert checklist.get("validator_run_with_fix") is True
    assert checklist.get("invalid_participants_zero") is True
    assert checklist.get("zip_ready") is True
