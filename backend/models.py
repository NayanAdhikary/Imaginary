from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import json

db = SQLAlchemy()

# ---------------------------------------------------------------------------
# Legacy Models (Preserved with 100% Data Integrity)
# ---------------------------------------------------------------------------

class User(db.Model):
    __tablename__ = 'user'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    email = db.Column(db.String(120), unique=False, nullable=False, index=True)
    mobile_no = db.Column(db.String(15), unique=True, nullable=False, index=True)
    dob = db.Column(db.Date, nullable=False)
    android_version = db.Column(db.String(50), nullable=False)
    country = db.Column(db.String(50), nullable=True, default="IN")
    gender = db.Column(db.String(20), nullable=True, default="Male")
    ethnicity = db.Column(db.String(50), nullable=True, default="south_asian")
    referral_by = db.Column(db.String(100), nullable=True, index=True)
    is_approved = db.Column(db.Boolean, default=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    
    # Relationships with cascade delete
    photos = db.relationship('Photo', backref='user', lazy='select', cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('idx_user_created_at_desc', created_at.desc()),
    )
    
    _REDACTED = '—'

    def to_dict(self, hide_pii: bool = False):
        sentinel = self._REDACTED if hide_pii else None
        return {
            'id': self.id,
            'name': self.name,
            'email': sentinel if hide_pii else self.email,
            'mobile_no': sentinel if hide_pii else self.mobile_no,
            'dob': self.dob.isoformat() if self.dob else None,
            'android_version': self.android_version,
            'country': self.country,
            'gender': self.gender,
            'ethnicity': self.ethnicity,
            'referral_by': self.referral_by,
            'is_approved': self.is_approved,
            'created_at': (self.created_at.isoformat() + 'Z') if self.created_at else None,
            'pii_hidden': hide_pii,
        }

class Photo(db.Model):
    __tablename__ = 'photo'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    photo_type = db.Column(db.String(20), nullable=False, index=True)  # 'old', 'present', 'post_a', 'post_b'
    file_path = db.Column(db.String(500), nullable=False)
    custom_filename = db.Column(db.String(255), nullable=True)
    file_size = db.Column(db.Integer, nullable=False)
    validation_results = db.Column(db.Text)  # JSON string
    is_valid = db.Column(db.Boolean, default=False, index=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (
        db.Index('idx_photo_user_type', 'user_id', 'photo_type'),
        db.Index('idx_photo_user_type_valid', 'user_id', 'photo_type', 'is_valid'),
    )
    
    _parsed_val_results = None
    
    def set_validation_results(self, results):
        self._parsed_val_results = results
        self.validation_results = json.dumps(results)
    
    def get_validation_results(self):
        if hasattr(self, '_parsed_val_results') and self._parsed_val_results is not None:
            return self._parsed_val_results
        if self.validation_results:
            try:
                self._parsed_val_results = json.loads(self.validation_results)
                return self._parsed_val_results
            except Exception:
                return {}
        return {}

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'photo_type': self.photo_type,
            'file_path': self.file_path,
            'custom_filename': self.custom_filename,
            'file_size': self.file_size,
            'is_valid': self.is_valid,
            'validation_results': self.get_validation_results(),
            'uploaded_at': (self.uploaded_at.isoformat() + 'Z') if self.uploaded_at else None
        }

class AdminUser(db.Model):
    __tablename__ = 'admin_user'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_master = db.Column(db.Boolean, default=False)
    role = db.Column(db.String(20), default='admin')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'name': self.name,
            'is_master': self.is_master,
            'role': self.role,
            'created_at': (self.created_at.isoformat() + 'Z') if self.created_at else None
        }

class ExamplePhoto(db.Model):
    __tablename__ = 'example_photo'

    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False, index=True) # e.g. 'Male', 'Female'
    file_path = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'category': self.category,
            'file_path': self.file_path,
            'created_at': (self.created_at.isoformat() + 'Z') if self.created_at else None
        }

# ---------------------------------------------------------------------------
# Telus Capture & Verification Models
# ---------------------------------------------------------------------------

class CaptureSession(db.Model):
    __tablename__ = "capture_sessions"

    id             = db.Column(db.String(36), primary_key=True)
    participant_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    dob_year       = db.Column(db.SmallInteger, nullable=True)
    dob_month      = db.Column(db.SmallInteger, nullable=True)
    country_iso2   = db.Column(db.String(2), nullable=True, default="IN")
    gender         = db.Column(db.String(20), nullable=True, default="Male")
    ethnicity      = db.Column(db.String(64), nullable=True, default="south_asian")
    device_os      = db.Column(db.String(50), nullable=True, default="Android")

    consent_version   = db.Column(db.String(16), nullable=True)
    consent_hash      = db.Column(db.String(64), nullable=True)
    consent_at        = db.Column(db.DateTime, nullable=True)
    consent_ip        = db.Column(db.String(45), nullable=True)

    present_status = db.Column(db.String(16), default="pending")
    present_reason = db.Column(db.Text, nullable=True)
    historic_capture_dates = db.Column(db.JSON, nullable=True, default=dict)

    photos = db.relationship("CapturePhoto", backref="session", lazy="select", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "participant_id": self.participant_id,
            "dob": f"{self.dob_year:04d}-{self.dob_month:02d}" if (self.dob_year and self.dob_month) else None,
            "country": self.country_iso2,
            "gender": self.gender,
            "ethnicity": self.ethnicity,
            "device_os": self.device_os,
            "present_status": self.present_status,
            "present_reason": self.present_reason,
            "historic_capture_dates": self.historic_capture_dates or {},
            "created_at": (self.created_at.isoformat() + "Z") if self.created_at else None
        }

class CapturePhoto(db.Model):
    __tablename__ = "capture_photos"

    id            = db.Column(db.Integer, primary_key=True)
    session_id    = db.Column(db.String(36), db.ForeignKey("capture_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    stage         = db.Column(db.String(24), nullable=False, index=True)   # 'Historical', 'Present_Neutral', 'Pose_Variation_A', 'Pose_Variation_B'
    pose_number   = db.Column(db.SmallInteger, nullable=True)               # 1-8 or NULL
    storage_key   = db.Column(db.String(255), nullable=True)
    raw_storage_key = db.Column(db.String(255), nullable=True)
    byte_size     = db.Column(db.Integer, nullable=False, default=0)
    mime          = db.Column(db.String(32), nullable=True)

    status        = db.Column(db.String(16), default="pending", index=True)  # pending|accepted|rejected|under_review
    rejection_reason = db.Column(db.Text, nullable=True)
    review_reason    = db.Column(db.Text, nullable=True)

    actual_width  = db.Column(db.Integer, nullable=True)
    actual_height = db.Column(db.Integer, nullable=True)
    user_agent    = db.Column(db.String(255), nullable=True)
    client_captured_at = db.Column(db.DateTime, nullable=True)

    pitch = db.Column(db.Float, nullable=True)
    yaw   = db.Column(db.Float, nullable=True)
    roll  = db.Column(db.Float, nullable=True)
    has_glasses   = db.Column(db.Boolean, nullable=True)
    exif_date     = db.Column(db.DateTime, nullable=True)
    exif_absent   = db.Column(db.Boolean, default=False)
    make          = db.Column(db.String(64), nullable=True)
    model         = db.Column(db.String(64), nullable=True)
    declared_era  = db.Column(db.String(16), nullable=True)

    ai_confidence = db.Column(db.Float, nullable=True)
    ai_signals    = db.Column(db.JSON, nullable=True)

    face_embedding = db.Column(db.LargeBinary, nullable=True)

    uploaded_at   = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def created_at(self):
        return self.uploaded_at

    __table_args__ = (
        db.UniqueConstraint("session_id", "stage", "pose_number", name="uq_stage_pose"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "stage": self.stage,
            "pose_number": self.pose_number,
            "byte_size": self.byte_size,
            "status": self.status,
            "rejection_reason": self.rejection_reason,
            "review_reason": self.review_reason,
            "pitch": self.pitch,
            "yaw": self.yaw,
            "roll": self.roll,
            "has_glasses": self.has_glasses,
            "exif_date": self.exif_date.isoformat() if self.exif_date else None,
            "exif_absent": self.exif_absent,
            "make": self.make,
            "model": self.model,
            "actual_width": self.actual_width,
            "actual_height": self.actual_height,
            "client_captured_at": self.client_captured_at.isoformat() if self.client_captured_at else None,
            "ai_confidence": self.ai_confidence,
            "ai_signals": self.ai_signals,
            "uploaded_at": (self.uploaded_at.isoformat() + "Z") if self.uploaded_at else None
        }

class AdminAudit(db.Model):
    __tablename__ = "admin_audit"

    id        = db.Column(db.BigInteger, primary_key=True)
    actor_id  = db.Column(db.Integer, db.ForeignKey("admin_user.id", ondelete="SET NULL"), nullable=True)
    action    = db.Column(db.String(64), nullable=False)   # approve|reject|override_ai|export
    target    = db.Column(db.String(128), nullable=True)
    meta      = db.Column(db.JSON, nullable=True)
    ip        = db.Column(db.String(45), nullable=True)
    at        = db.Column(db.DateTime, default=datetime.utcnow)


class UserFaceEmbedding(db.Model):
    __tablename__ = "user_face_embedding"

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    photo_id   = db.Column(db.Integer, db.ForeignKey("photo.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    photo_type = db.Column(db.String(20), nullable=False, index=True)
    embedding  = db.Column(db.LargeBinary, nullable=False)  # 128-d float32 SFace embedding (512 bytes)
    face_count = db.Column(db.Integer, default=1)
    det_score  = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_ufe_user_type', 'user_id', 'photo_type'),
    )


class FaceCacheRevision(db.Model):
    __tablename__ = "face_cache_revision"

    id         = db.Column(db.Integer, primary_key=True)
    revision   = db.Column(db.BigInteger, nullable=False, default=1)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RawExifRecord(db.Model):
    """Immutable archive of the raw EXIF metadata extracted at upload time for future recovery/audit."""
    __tablename__ = "raw_exif_record"

    id                = db.Column(db.Integer, primary_key=True)
    photo_id          = db.Column(db.Integer, db.ForeignKey("photo.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id           = db.Column(db.Integer, nullable=False, index=True)
    photo_type        = db.Column(db.String(20), nullable=False, index=True)
    original_filename = db.Column(db.String(255), nullable=True)
    file_sha256       = db.Column(db.String(64), nullable=True, index=True)
    raw_exif_b64      = db.Column(db.Text, nullable=True)       # Base64 of raw binary EXIF APP1 block
    parsed_exif_json  = db.Column(db.Text, nullable=True)       # JSON of all extracted EXIF tags
    datetime_original = db.Column(db.String(64), nullable=True)
    camera_make       = db.Column(db.String(128), nullable=True)
    camera_model      = db.Column(db.String(128), nullable=True)
    created_at        = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        parsed = {}
        if self.parsed_exif_json:
            try:
                parsed = json.loads(self.parsed_exif_json)
            except Exception:
                parsed = {}
        return {
            "id": self.id,
            "photo_id": self.photo_id,
            "user_id": self.user_id,
            "photo_type": self.photo_type,
            "original_filename": self.original_filename,
            "file_sha256": self.file_sha256,
            "has_raw_exif_binary": bool(self.raw_exif_b64),
            "raw_exif_b64": self.raw_exif_b64,
            "parsed_exif": parsed,
            "datetime_original": self.datetime_original,
            "camera_make": self.camera_make,
            "camera_model": self.camera_model,
            "created_at": (self.created_at.isoformat() + "Z") if self.created_at else None,
        }
