import io
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import numpy as np
import piexif
import pytest
from PIL import Image

from app import app
from cv import exif as cv_exif
from cv import exif_read
from face_duplicate_detector import FaceDuplicateDetector
from image_processing import ImageProcessor
from models import AdminUser, FaceCacheRevision, Photo, User, UserFaceEmbedding, db
from routes import _tag_live_capture_provenance


def _make_jpeg_bytes(
    dto=None,
    create_dt=None,
    modify_dt=None,
    make=None,
    model=None,
    software=None,
    xmp_xml=None,
    size_bytes=140 * 1024,
):
    img = Image.new("RGB", (800, 600), color=(90, 140, 180))
    buf = io.BytesIO()
    exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}}
    if make:
        exif_dict["0th"][piexif.ImageIFD.Make] = make.encode("utf-8")
    if model:
        exif_dict["0th"][piexif.ImageIFD.Model] = model.encode("utf-8")
    if software:
        exif_dict["0th"][piexif.ImageIFD.Software] = software.encode("utf-8")
    if modify_dt:
        exif_dict["0th"][piexif.ImageIFD.DateTime] = modify_dt.encode("utf-8")
    if dto:
        exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = dto.encode("utf-8")
    if create_dt:
        exif_dict["Exif"][piexif.ExifIFD.DateTimeDigitized] = create_dt.encode("utf-8")

    save_kwargs = {"format": "JPEG", "quality": 92}
    if any(exif_dict["0th"]) or any(exif_dict["Exif"]):
        save_kwargs["exif"] = piexif.dump(exif_dict)
    img.save(buf, **save_kwargs)
    raw = buf.getvalue()

    if xmp_xml:
        xmp_payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_xml.encode("utf-8")
        seg_len = len(xmp_payload) + 2
        app1_xmp = b"\xff\xe1" + seg_len.to_bytes(2, "big") + xmp_payload
        raw = raw[:2] + app1_xmp + raw[2:]

    if len(raw) < size_bytes:
        raw = raw + (b"\x00" * (size_bytes - len(raw)))
    return raw


def _unit_vec(seed):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


def test_exif_inconsistencies_and_read_only():
    now_ref = datetime(2026, 11, 25, 12, 0, 0)

    # 1. ModifyDate precedes DateTimeOriginal
    raw_mod_before = _make_jpeg_bytes(
        dto="2023:05:10 14:00:00",
        create_dt="2023:05:10 14:00:00",
        modify_dt="2022:01:01 10:00:00",
        make="Canon",
        model="EOS",
    )
    res1 = cv_exif.inspect_metadata_authenticity(raw_mod_before, server_time=now_ref)
    assert res1["metadata_status"] == "metadata_inconsistent"
    assert res1["exif_authenticity_proven"] is False
    assert any(
        "ModifyDate precedes DateTimeOriginal" in f for f in res1["metadata_flags"]
    )

    # 2. DateTimeOriginal differs from DateTimeDigitized + Photoshop software
    raw_diff_create = _make_jpeg_bytes(
        dto="2023:05:10 14:00:00",
        create_dt="2023:05:12 09:00:00",
        software="Adobe Photoshop CC 2024",
    )
    res2 = cv_exif.inspect_metadata_authenticity(raw_diff_create, server_time=now_ref)
    assert res2["metadata_status"] == "metadata_inconsistent"
    assert any("DateTimeDigitized" in f for f in res2["metadata_flags"])
    assert any("Editing software tag" in f for f in res2["metadata_flags"])

    # 3. EXIF vs XMP mismatch + future timestamp
    xmp = "<x:xmpmeta><rdf:RDF><rdf:Description><xmp:CreateDate>2021-01-01T10:00:00</xmp:CreateDate></rdf:Description></rdf:RDF></x:xmpmeta>"
    raw_xmp = _make_jpeg_bytes(dto="2028:01:01 12:00:00", xmp_xml=xmp)
    res3 = cv_exif.inspect_metadata_authenticity(raw_xmp, server_time=now_ref)
    assert res3["metadata_status"] == "metadata_inconsistent"
    assert any("future" in f.lower() for f in res3["metadata_flags"])
    assert any("XMP" in f for f in res3["metadata_flags"])

    # 4. Consistent EXIF tags still never claim proven capture authenticity
    raw_ok = _make_jpeg_bytes(
        dto="2023:05:10 14:00:00",
        create_dt="2023:05:10 14:00:00",
        modify_dt="2023:05:10 14:00:00",
        make="Nikon",
        model="D750",
    )
    res4 = cv_exif.inspect_metadata_authenticity(raw_ok, server_time=now_ref)
    assert res4["metadata_status"] == "metadata_present"
    assert res4["metadata_flags"] == []
    assert res4["exif_authenticity_proven"] is False

    parsed = exif_read.read_original_exif(raw_ok)
    assert parsed["present"] is True
    assert parsed["date"] == datetime(2023, 5, 10, 14, 0, 0)
    assert parsed["create_date"] == datetime(2023, 5, 10, 14, 0, 0)
    assert parsed["modify_date"] == datetime(2023, 5, 10, 14, 0, 0)


def test_missing_exif_metadata_historical_validation():
    raw_no_exif = _make_jpeg_bytes()
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw_no_exif)
        tmp_path = tf.name
    try:
        proc = ImageProcessor()
        with patch("cv.ingest.detect_faces", return_value=[(100, 100, 200, 200)]):
            val = proc.validate_old_photo(tmp_path)
        assert val["exif_date"] is None
        assert val["original_exif_date"] is None
        assert val["metadata_status"] == "metadata_missing"
        assert val["exif_authenticity_proven"] is False
        assert val["is_valid"] is False
        assert any("EXIF date is missing" in r for r in val["rejection_reasons"])
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_historical_accepts_dto_without_make_model_but_rejects_non_camera_software():
    proc = ImageProcessor()

    # Case 1: DateTimeOriginal present, Make & Model absent. DateTimeOriginal alone is enough
    # (same rule as validate_folders-final.py), so the date must be accepted and reported.
    raw_no_hw = _make_jpeg_bytes(dto="2023:05:10 14:00:00")
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw_no_hw)
        path_no_hw = tf.name
    try:
        with patch("cv.ingest.detect_faces", return_value=[(100, 100, 200, 200)]):
            val = proc.validate_old_photo(path_no_hw)
        assert val["is_valid"] is True
        assert val["exif_date"] == "2023:05:10 14:00:00"
        assert val["metadata_status"] == "metadata_present"
        assert not any("EXIF" in r for r in val["rejection_reasons"])
    finally:
        if os.path.exists(path_no_hw):
            os.remove(path_no_hw)

    # Case 2: DateTimeOriginal + Make/Model present, but non-camera software (e.g. Facebook / Photoshop)
    raw_fb_sw = _make_jpeg_bytes(
        dto="2023:05:10 14:00:00",
        make="vivo",
        model="vivo Y21 5G",
        software="Facebook",
    )
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw_fb_sw)
        path_fb_sw = tf.name
    try:
        with patch("cv.ingest.detect_faces", return_value=[(100, 100, 200, 200)]):
            val = proc.validate_old_photo(path_fb_sw)
        assert val["is_valid"] is False
        assert val["exif_date"] is None
        assert val["metadata_status"] == "metadata_missing"
        assert any(
            "EXIF date is missing (non-camera software" in r
            for r in val["rejection_reasons"]
        )
    finally:
        if os.path.exists(path_fb_sw):
            os.remove(path_fb_sw)


@pytest.mark.parametrize("dto", ["2023-02-15", "2023:02:15", "2023:02:15 "])
def test_historical_rejects_date_only_dto_with_time_is_missing(dto):
    proc = ImageProcessor()
    raw = _make_jpeg_bytes(dto=dto)
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw)
        path = tf.name
    try:
        with patch("cv.ingest.detect_faces", return_value=[(100, 100, 200, 200)]):
            val = proc.validate_old_photo(path)
        assert val["is_valid"] is False
        assert val["exif_date"] is None
        assert val["metadata_status"] == "metadata_missing"
        assert "Time is missing" in val["rejection_reasons"]
    finally:
        if os.path.exists(path):
            os.remove(path)


@pytest.mark.parametrize("dto", ["2023:02:15 14:30:05", "2023:02:15 00:00:00"])
def test_historical_accepts_dto_that_has_a_time(dto):
    proc = ImageProcessor()
    raw = _make_jpeg_bytes(dto=dto)
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw)
        path = tf.name
    try:
        with patch("cv.ingest.detect_faces", return_value=[(100, 100, 200, 200)]):
            val = proc.validate_old_photo(path)
        assert val["is_valid"] is True
        assert val["exif_date"] == dto
        assert not any("Time is missing" in r for r in val["rejection_reasons"])
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_live_capture_provenance_never_injects_exif():
    """A photo with no original EXIF must stay EXIF-free: no file rewrite, no invented date."""
    raw_no_exif = _make_jpeg_bytes()
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw_no_exif)
        tmp_path = tf.name
    try:
        val = {
            "original_exif_date": None,
            "exif_date": None,
            "metadata_status": "metadata_missing",
        }
        _tag_live_capture_provenance(val, tmp_path)
        assert val["server_upload_time"].endswith("Z")
        assert val["exif_date"] is None
        assert val["original_exif_date"] is None
        assert val["metadata_status"] == "metadata_missing"
        assert "app_generated_exif_date" not in val
        assert "server_capture_time" not in val

        with open(tmp_path, "rb") as f:
            after = f.read()
        assert after == raw_no_exif  # file bytes untouched
        info = exif_read.read_original_exif(after)
        assert info["present"] is False
        assert info["make"] is None and info["model"] is None and info["date"] is None
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_enhance_does_not_create_exif_when_original_has_none():
    from routes import enhance_captured_photo

    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(_make_jpeg_bytes())
        tmp_path = tf.name
    try:
        assert enhance_captured_photo(tmp_path, ensure_vertical=True) is True
        with open(tmp_path, "rb") as f:
            info = exif_read.read_original_exif(f.read())
        assert info["present"] is False
        assert info["date"] is None and info["make"] is None and info["model"] is None
        loaded = piexif.load(tmp_path)
        assert not loaded["0th"] and not loaded["Exif"] and not loaded["GPS"]
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_enhance_keeps_original_exif_when_present():
    from routes import enhance_captured_photo

    raw = _make_jpeg_bytes(dto="2023:05:10 14:00:00", make="samsung", model="SM-G991B")
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw)
        tmp_path = tf.name
    try:
        assert enhance_captured_photo(tmp_path, ensure_vertical=True) is True
        with open(tmp_path, "rb") as f:
            info = exif_read.read_original_exif(f.read())
        assert info["date"] == datetime(2023, 5, 10, 14, 0, 0)
        assert info["make"] == "samsung" and info["model"] == "SM-G991B"
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_multiworker_cache_invalidation_inplace_update_and_fk_cascade():
    created_user_ids = []
    created_admin_ids = []
    try:
        with app.app_context():
            # Verify SQLite FK enforcement
            fk_pragma = db.session.execute(db.text("PRAGMA foreign_keys")).scalar()
            assert fk_pragma == 1

            # Create two users with identical normalized embedding initially
            u1 = User(
                name="Phase1 Test User A",
                email="p1a@example.com",
                mobile_no="9990001111",
                dob=datetime(1995, 1, 1).date(),
                android_version="Android 14",
            )
            u2 = User(
                name="Phase1 Test User B",
                email="p1b@example.com",
                mobile_no="9990002222",
                dob=datetime(1996, 1, 1).date(),
                android_version="Android 14",
            )
            db.session.add_all([u1, u2])
            db.session.flush()
            created_user_ids.extend([u1.id, u2.id])

            p1 = Photo(
                user_id=u1.id,
                photo_type="present",
                file_path="dummy_a.jpg",
                file_size=150000,
                is_valid=True,
            )
            p2 = Photo(
                user_id=u2.id,
                photo_type="present",
                file_path="dummy_b.jpg",
                file_size=150000,
                is_valid=True,
            )
            db.session.add_all([p1, p2])
            db.session.flush()

            v_shared = _unit_vec(101)
            v_diff = _unit_vec(202)
            # Ensure v_shared and v_diff are unrelated
            assert float(np.dot(v_shared, v_diff)) < 0.4

            worker1 = FaceDuplicateDetector()
            worker2 = FaceDuplicateDetector()

            with patch.object(
                worker1, "extract_embedding", return_value=(v_shared.tobytes(), 1, 0.95)
            ):
                assert worker1.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    p1.id,
                    u1.id,
                    "present",
                    "dummy_a.jpg",
                )
                assert worker1.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    p2.id,
                    u2.id,
                    "present",
                    "dummy_b.jpg",
                )

            # Both independent workers warm their process-local caches
            m1 = worker1.get_all_user_face_matches(
                db.session, UserFaceEmbedding, User, FaceCacheRevision
            )
            m2 = worker2.get_all_user_face_matches(
                db.session, UserFaceEmbedding, User, FaceCacheRevision
            )
            assert any(
                m["user_id"] == u2.id
                and "similarity_pct" in m
                and "confidence_pct" not in m
                for m in m1.get(u1.id, [])
            )
            assert any(m["user_id"] == u2.id for m in m2.get(u1.id, []))

            # Record row count and max(id) before in-place update on p2.id
            cnt_before = db.session.query(UserFaceEmbedding).count()
            max_id_before = db.session.execute(
                db.text("SELECT MAX(id) FROM user_face_embedding")
            ).scalar()
            rev_before = worker2.get_revision(db.session, FaceCacheRevision)

            # Worker 1 updates p2's embedding in-place to v_diff (row count & max_id UNCHANGED)
            with patch.object(
                worker1, "extract_embedding", return_value=(v_diff.tobytes(), 1, 0.95)
            ):
                assert worker1.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    p2.id,
                    u2.id,
                    "present",
                    "dummy_b.jpg",
                )

            cnt_after = db.session.query(UserFaceEmbedding).count()
            max_id_after = db.session.execute(
                db.text("SELECT MAX(id) FROM user_face_embedding")
            ).scalar()
            rev_after = worker2.get_revision(db.session, FaceCacheRevision)
            assert cnt_after == cnt_before
            assert max_id_after == max_id_before
            assert rev_after > rev_before

            # Worker 2 must detect revision bump automatically without manual invalidate_cache()
            m2_updated = worker2.get_all_user_face_matches(
                db.session, UserFaceEmbedding, User, FaceCacheRevision
            )
            assert not any(m["user_id"] == u2.id for m in m2_updated.get(u1.id, []))

            # In-place update where replacement photo has NO face removes stale embedding
            with patch.object(
                worker1, "extract_embedding", return_value=(None, 0, 0.0)
            ):
                res_empty = worker1.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    p2.id,
                    u2.id,
                    "present",
                    "dummy_b.jpg",
                )
                assert res_empty is False
            assert UserFaceEmbedding.query.filter_by(photo_id=p2.id).first() is None

            # Verify ON DELETE CASCADE on Photo deletion (p1 -> embedding deleted)
            assert UserFaceEmbedding.query.filter_by(photo_id=p1.id).first() is not None
            db.session.delete(p1)
            db.session.commit()
            assert UserFaceEmbedding.query.filter_by(photo_id=p1.id).first() is None

            # Re-add embedding on p2, then delete User u2 -> ON DELETE CASCADE deletes Photo & UserFaceEmbedding
            with patch.object(
                worker1, "extract_embedding", return_value=(v_shared.tobytes(), 1, 0.95)
            ):
                assert worker1.upsert_photo_embedding(
                    db.session,
                    UserFaceEmbedding,
                    FaceCacheRevision,
                    p2.id,
                    u2.id,
                    "present",
                    "dummy_b.jpg",
                )
            assert UserFaceEmbedding.query.filter_by(user_id=u2.id).first() is not None
            db.session.delete(u2)
            db.session.commit()
            assert Photo.query.filter_by(user_id=u2.id).count() == 0
            assert UserFaceEmbedding.query.filter_by(user_id=u2.id).count() == 0
            created_user_ids.remove(u2.id)

            # Verify Viewer Admin vs Normal/Master Admin RBAC on /api/admin/users
            secret = app.config["SECRET_KEY"]
            norm_adm = AdminUser(
                username="p1_test_norm",
                password_hash="x",
                is_master=False,
                role="admin",
            )
            view_adm = AdminUser(
                username="p1_test_view",
                password_hash="x",
                is_master=False,
                role="viewer",
            )
            db.session.add_all([norm_adm, view_adm])
            db.session.commit()
            created_admin_ids.extend([norm_adm.id, view_adm.id])

            tok_norm = jwt.encode(
                {
                    "admin_id": norm_adm.id,
                    "is_master": False,
                    "exp": datetime.now(timezone.utc) + timedelta(hours=1),
                },
                secret,
                algorithm="HS256",
            )
            tok_view = jwt.encode(
                {
                    "admin_id": view_adm.id,
                    "is_master": False,
                    "exp": datetime.now(timezone.utc) + timedelta(hours=1),
                },
                secret,
                algorithm="HS256",
            )

            app.config["TESTING"] = True
            with app.test_client() as client:
                r_norm = client.get(
                    "/api/admin/users", headers={"Authorization": f"Bearer {tok_norm}"}
                )
                r_view = client.get(
                    "/api/admin/users", headers={"Authorization": f"Bearer {tok_view}"}
                )
                assert r_norm.status_code == 200
                assert r_view.status_code == 200
                assert all("duplicate_faces" in u for u in r_norm.json["users"])
                assert all("duplicate_faces" not in u for u in r_view.json["users"])
    finally:
        with app.app_context():
            db.session.rollback()
            for uid in created_user_ids:
                u = db.session.get(User, uid)
                if u:
                    db.session.delete(u)
            for aid in created_admin_ids:
                a = db.session.get(AdminUser, aid)
                if a:
                    db.session.delete(a)
            db.session.commit()


def test_raw_exif_snapshot_and_friendly_error_sanitization():
    from routes import _friendly_error_response

    raw_with_exif = _make_jpeg_bytes(
        make="Apple",
        model="iPhone 15",
        dto="2023:06:15 10:30:00",
        create_dt="2023:06:15 10:30:00",
        modify_dt="2023:06:15 10:30:00",
    )
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        tf.write(raw_with_exif)
        tmp_path = tf.name
    try:
        snap = cv_exif.capture_raw_exif_snapshot(tmp_path)
        assert snap["raw_exif_b64"]
        assert snap["datetime_original"] == "2023:06:15 10:30:00"
        assert snap["camera_make"] == "Apple"
        assert snap["camera_model"] == "iPhone 15"
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    with app.app_context():
        resp, status = _friendly_error_response(
            Exception(
                "(sqlite3.OperationalError) database is locked [SQL: INSERT INTO photo ...]"
            )
        )
        assert status == 503
        msg = resp.get_json()["error"]
        assert "sqlite3" not in msg.lower()
        assert "insert into" not in msg.lower()
