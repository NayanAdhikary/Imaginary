# Imaginary — Photo Verification & Dataset Capture Platform

**Imaginary** is a full-stack photo verification and biometric dataset collection platform built with **Flask (Python)** and **React**. It guides candidates through uploading historical photos and capturing live neutral/pose selfies, validates image quality and EXIF metadata, archives raw EXIF blocks, and exports compliant dataset packages.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system architecture, sequence flows, and ER data model.

---

## Key Features

- **Candidate Workflow (`PhotoUpload` & Guided Capture):**
  - **Historical Photos:** Minimum `128 KB` size check, single-face detection, TELUS TrueFace `DateTimeOriginal` EXIF validation (`validate_exif_datetime_original`), visual/hash duplicate detection, and non-blocking `Same Date` indication when multiple photos share an EXIF date.
  - **Live Selfies & Pose Variations (`Present_Neutral`, `Pose_Variation_A`, `Pose_Variation_B`):** Real-time webcam capture with head-pose estimation (pitch/yaw/roll), eyewear detection, and retake cache-busting.
- **Raw File Integrity & EXIF Archive:**
  - Uploaded files are stored and exported **100% raw byte-for-byte** without EXIF rewriting or re-encoding.
  - Every upload automatically stores an immutable snapshot (`RawExifRecord` in `raw_exif_record`) containing the base64 raw binary EXIF segment (`raw_exif_b64`) and parsed JSON tags for audit/recovery.
- **Admin Dashboard & Dataset Export:**
  - Candidate review, approval/rejection, duplicate cross-checking, read-only metadata preview, and ZIP export (`metadata.json`, raw photos, and generated consent PDF).
  - Admin raw EXIF inspection (`/api/admin/photos/<id>/raw-exif`, `/api/admin/user/<id>/raw-exif`) and binary restore (`/api/admin/photos/<id>/restore-raw-exif`).

---

## Project Structure

```text
Imaginary/
├── backend/
│   ├── app.py                   # Flask app factory, SQLite WAL/pragma tuning, DB init
│   ├── config.py                # Thresholds, pose rules, and app configuration
│   ├── models.py                # SQLAlchemy models (User, Photo, RawExifRecord, etc.)
│   ├── routes.py                # Core REST API endpoints & admin routes
│   ├── routes_capture.py        # Guided capture session endpoints
│   ├── routes_export.py         # TELUS ZIP export endpoints
│   ├── image_processing.py      # Image validation pipeline
│   ├── cv/                      # EXIF, face, pose, eyewear, AI detection modules
│   ├── telus/                   # Dataset layout & validator helpers
│   ├── tests/                   # Pytest verification suite
│   ├── requirements.txt         # Python dependencies
│   └── .env.example             # Backend environment variable template
├── photo-verification-frontend/
│   ├── public/                  # Static assets & face-api models
│   ├── src/
│   │   ├── components/          # PhotoUpload, AdminPanel, Dashboard, Registration, etc.
│   │   ├── capture/             # Webcam capture shell, pose overlay, auto-capture
│   │   └── services/api.js      # Axios API client
│   ├── package.json             # Node dependencies & scripts
│   └── .env.example             # Frontend environment variable template
├── validate_folders-final.py    # Standalone TELUS TrueFace batch validator
└── README.md
```

---

## Local Development Setup

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** & **npm**

### 1. Backend Setup

```bash
cd backend

# Create and activate virtual environment
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env and set a strong SECRET_KEY

# Run the development server (creates SQLite DB & seeds master_admin on first run)
python app.py
```

The backend runs on `http://localhost:5000` (API base: `http://localhost:5000/api`).

### 2. Frontend Setup

```bash
cd photo-verification-frontend

# Install dependencies
npm install

# Configure environment variables
cp .env.example .env

# Start React dev server
npm start
```

The frontend runs on `http://localhost:3000`.

### 3. Running Tests

From the repository root:

```bash
pytest backend/tests/test_phase1_verification.py backend/tests/test_telus_export.py
```

---

## Production Build & Deployment Notes

- **Frontend Production Build:**
  ```bash
  cd photo-verification-frontend
  npm run build
  ```
- **Backend WSGI Server (Gunicorn):**
  ```bash
  cd backend
  gunicorn --workers 3 --threads 2 --timeout 180 --bind 127.0.0.1:5000 app:app
  ```
- **Default Seeded Master Admin (change immediately in production):**
  - Username: `master_admin`
  - Password: `master123`
