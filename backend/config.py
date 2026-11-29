import os
from datetime import timedelta
from dotenv import load_dotenv

# Load backend/.env (and optional backend/.env.local override) before reading env vars
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, '.env'))
load_dotenv(os.path.join(_BASE_DIR, '.env.local'), override=True)


def _parse_cors_origins(raw_value: str, is_production: bool):
    raw = (raw_value or '').strip()
    if not raw:
        return '*' if is_production else ['http://localhost:3000', 'http://127.0.0.1:3000']
    if raw == '*':
        return '*'
    return [origin.strip() for origin in raw.split(',') if origin.strip()]


class Config:
    APP_ENV = os.getenv('APP_ENV', os.getenv('FLASK_ENV', 'development')).lower()
    IS_PRODUCTION = APP_ENV == 'production'
    DEBUG = os.getenv('FLASK_DEBUG', 'false' if IS_PRODUCTION else 'true').lower() == 'true'

    SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key')
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///photo_verification.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', 'uploads')
    CORS_ORIGINS = _parse_cors_origins(os.getenv('CORS_ORIGINS', ''), IS_PRODUCTION)
    MAX_CONTENT_LENGTH = 128 * 1024 * 1024  # 128MB max payload size
    
    # Image validation settings
    MIN_OLD_PHOTO_SIZE = 128 * 1024  # 128KB
    REQUIRED_PRESENT_PHOTOS = 5
    
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'heic', 'heif'}

    # High-Performance Database Engine & Connection Pool Configuration
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_size": 30,
        "max_overflow": 20,
        "pool_timeout": 30,
        "pool_recycle": 1800,
        "pool_pre_ping": True,
        "connect_args": {
            "check_same_thread": False,
            "timeout": 15,
        }
    }

# Central source of truth for all capture, threshold, and layout configurations
CAPTURE = {
    # UI prompts for 5, but validator only requires 2
    "present_ui_target": 5, 
    "present_validator_min": 2,
    "present_min_no_glasses": 1, 
    
    # UI prompts for 4 each, validator requires 2 each
    "pose_a_numbers": [1, 2, 3, 4],
    "pose_b_numbers": [5, 6, 7, 8],
    
    # Validator requires 3 historical
    "historical_min": int(os.getenv("TELUS_HISTORICAL_MIN", "3")),
    
    # Pose B exact bands (from images)
    "pose_b_rules": {
        5: {"label": "UP-LEFT",    "p_min": 15,  "p_max": 25,  "y_min": 20,  "y_max": 35,  "pitch_min": 15,  "pitch_max": 25,  "yaw_min": 20,  "yaw_max": 35},
        6: {"label": "UP-RIGHT",   "p_min": 15,  "p_max": 25,  "y_min": -35, "y_max": -20, "pitch_min": 15,  "pitch_max": 25,  "yaw_min": -35, "yaw_max": -20},
        7: {"label": "DOWN-LEFT",  "p_min": -25, "p_max": -15, "y_min": 20,  "y_max": 35,  "pitch_min": -25, "pitch_max": -15, "yaw_min": 20,  "yaw_max": 35},
        8: {"label": "DOWN-RIGHT", "p_min": -25, "p_max": -15, "y_min": -35, "y_max": -20, "pitch_min": -25, "pitch_max": -15, "yaw_min": -35, "yaw_max": -20},
    },
    
    "ai_threshold": 50, # Show AI flag if >= 50%
    
    "ethnicities": [
        "white", "black", "coloured", "middle_eastern", "north_african",
        "hispanic", "south_asian", "central_asian", "east_asian",
        "southeast_asian", "pacific_islander", "maori", "aboriginal_australian",
        "native_american", "indigenous_south_american", "other"
    ],

    # Core image thresholds
    "min_file_bytes": 128 * 1024,
    "max_file_bytes": 15 * 1024 * 1024,
    "min_short_side_px": 640,
    "blur_laplacian_min": 60.0,
    "faces_required": 1,

    "present": {
        "pitch_max": 25,
        "yaw_max": 25,
        "roll_max": 38
    },
    "pose_a": {
        1: {"pitch_min":  15, "yaw_abs_max": 20, "label": "Look UP"},
        2: {"pitch_max": -15, "yaw_abs_max": 20, "label": "Look DOWN"},
        3: {"yaw_min":    20, "pitch_abs_max": 20, "label": "Look LEFT"},
        4: {"yaw_max":   -20, "pitch_abs_max": 20, "label": "Look RIGHT"},
    },
    "pose_a_required": [1, 2, 3, 4],
    "pose_b_required": [5, 6, 7, 8],
    "present_requires": 5,
}

# Alias pose_b to pose_b_rules
CAPTURE["pose_b"] = CAPTURE["pose_b_rules"]

# AI Triage Thresholds
AI_THRESHOLDS = {
    "Present_Neutral": 50.0,   # Live captures: strict (50%)
    "Pose_Variation_A": 50.0,
    "Pose_Variation_B": 50.0,
    "Historical": 85.0,        # Historical uploads: lenient (85%+) to prevent false positives on scans/old CCDs
}

STAGES = ("Historical", "Present_Neutral", "Pose_Variation_A", "Pose_Variation_B")

TELUS_FOLDERS = {
    "Historical":       "Historical",
    "Present_Neutral":  "Present_Neutral",
    "Pose_Variation_A": "Pose_Variation_A",
    "Pose_Variation_B": "Pose_Variation_B",
}

FILENAMES = {
    "Present_Neutral":  "selfie_{n}.jpg",
    "Historical":       "historic_{n}.jpg",
    "Pose_Variation_A": "pose_{n}.jpg",
    "Pose_Variation_B": "pose_{n}.jpg",
}

VALID_ETHNICITIES = set(CAPTURE["ethnicities"])

REQUIRED_METADATA_FIELDS = {
    "country", "date_of_birth", "gender", "ethnicity", "device_os"
}

JUNK_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
