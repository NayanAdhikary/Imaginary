import pytest
import io
from PIL import Image
from app import app
from models import db, CaptureSession, CapturePhoto, AdminUser
from config import AI_THRESHOLDS
from cv import ai_detect

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        with app.app_context():
            yield c

def _make_dummy_jpeg():
    buf = io.BytesIO()
    img = Image.new("RGB", (640, 640), color=(180, 150, 140))
    img.save(buf, format="JPEG")
    return buf.getvalue()

def test_ai_threshold_separation():
    assert AI_THRESHOLDS["Present_Neutral"] == 50.0
    assert AI_THRESHOLDS["Pose_Variation_A"] == 50.0
    assert AI_THRESHOLDS["Pose_Variation_B"] == 50.0
    assert AI_THRESHOLDS["Historical"] == 85.0

def test_historical_photo_lenient_ai_evaluation():
    raw = _make_dummy_jpeg()
    
    # Historical evaluation skips high-frequency PRNU false-positive checks
    conf_live, _ = ai_detect.score(None, raw, is_historical=False)
    conf_hist, _ = ai_detect.score(None, raw, is_historical=True)
    
    # Historical confidence should never be higher than live confidence for the same image
    assert conf_hist <= conf_live

def test_candidate_api_guard_strips_ai_signals(client):
    with app.app_context():
        # Clean up existing test session if any
        existing = CaptureSession.query.get("test-session-ai-triage")
        if existing:
            db.session.delete(existing)
            db.session.commit()

        session = CaptureSession(
            id="test-session-ai-triage",
            participant_id="999888",
            gender="Male",
            ethnicity="south_asian",
            device_os="Android"
        )
        db.session.add(session)
        
        photo = CapturePhoto(
            id=778899,
            session_id=session.id,
            stage="Present_Neutral",
            pose_number=1,
            byte_size=150000,
            status="under_review",
            review_reason="High AI probability (82.5%)",
            ai_confidence=82.5,
            ai_signals=["Synthetic airbrush smoothing detected"]
        )
        db.session.add(photo)
        db.session.commit()
    
    # 1. Candidate accesses status endpoint
    res = client.get(f"/api/capture/status/{778899}")
    assert res.status_code == 200
    data = res.get_json()
    
    # Must NOT contain raw AI metrics
    assert "ai_confidence" not in data
    assert "ai_signals" not in data
    # Review reason must be sanitized for candidates
    assert data["review_reason"] == "Your submission is under manual review."
    assert "82.5%" not in data["review_reason"]
    assert "AI" not in data["review_reason"]

def test_candidate_session_photos_are_sanitized(client):
    res = client.get("/api/capture/session/test-session-ai-triage")
    assert res.status_code == 200
    data = res.get_json()
    assert len(data["photos"]) >= 1
    p = data["photos"][0]
    
    # Candidate view must NOT contain ai_confidence or ai_signals
    assert "ai_confidence" not in p
    assert "ai_signals" not in p
    assert p.get("review_reason") == "Your submission is under manual review."
