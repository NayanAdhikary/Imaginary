# Imaginary — System Architecture

> **Scope:** Production architecture of the **Imaginary** Photo Verification & Biometric Dataset Capture Platform (`backend/` + `photo-verification-frontend/`).

---

## 1. High-Level System Context

```mermaid
flowchart TB
    subgraph Client["Client Browser (Mobile / Desktop)"]
        UI["React 18 SPA\n(PhotoUpload, AdminPanel, Dashboard)"]
        Cam["LiveCaptureModal + face-api\n(Pose, Exposure, Background Checks)"]
        UI --> Cam
    end

    subgraph Edge["Edge / Reverse Proxy (VPS)"]
        Nginx["Nginx\nStatic Build + /api Reverse Proxy"]
    end

    subgraph App["Application Tier (Gunicorn: 3 workers x 2 threads)"]
        API["Flask REST API\n(routes.py, routes_capture.py, routes_export.py)"]
        CV["CV & Validation Pipeline\n(image_processing.py, cv/*)"]
        Dup["Duplicate & Face Matching\n(SHA-256, dHash, SFace Embeddings)"]
        ExifVault["Raw EXIF Archiver\n(capture_raw_exif_snapshot)"]
        API --> CV
        API --> Dup
        API --> ExifVault
    end

    subgraph Data["Persistence & Raw Storage"]
        DB[("SQLite (WAL Mode)\nphoto_verification.db")]
        FS[("Raw File Storage\nuploads/{user_id}/{stage}/")]
    end

    Client -->|HTTPS| Nginx
    Nginx -->|/api/*| API
    Nginx -->|Static Assets| Client
    API --> DB
    API --> FS
    ExifVault --> DB
```

---

## 2. Core Architectural Principles

1. **Zero-Mutation Raw File Integrity:**
   - Candidate uploads are written **directly to disk** (`uploads/<user_id>/...`) without PIL re-encoding or EXIF rewriting.
   - Photo serving (`/api/photos/<id>/file`), single downloads (`/api/photos/<id>/download-with-exif`), and dataset ZIP exports (`/api/admin/user/<id>/export`, `routes_export.py`) stream **raw bytes directly from disk**.
2. **Immutable Raw EXIF Archive (`raw_exif_record`):**
   - Every upload/replacement persists a `RawExifRecord` containing the base64-encoded binary APP1 EXIF segment (`raw_exif_b64`) and decoded JSON tags (`parsed_exif_json`), decoupled via `ondelete="SET NULL"` so snapshots survive photo deletion/replacement.
   - Supports admin inspection (`/api/admin/photos/<id>/raw-exif`, `/api/admin/user/<id>/raw-exif`) and binary EXIF restoration (`/api/admin/photos/<id>/restore-raw-exif`).
3. **TELUS TrueFace Validation Alignment:**
   - Historical photos (`old`) are validated using `validate_exif_datetime_original` (Exif sub-IFD `0x8769` tag `36867` / main IFD fallback), `>= 128 KB` file size, and single-face detection.
   - Duplicate EXIF dates on historical photos are surfaced as a non-blocking **Same Date** UI indication only.
4. **Live Capture Pacing & Guidance:**
   - Client-side `face-api` alignment + head pose guidance (`PoseOverlay.jsx`, `useAutoCapture.js`), combined with a **60-second cooldown** between consecutive Selfies and Pose Variation captures.
5. **Defensive Error Handling & Concurrency:**
   - SQLite runs in **WAL mode** with `busy_timeout = 30000` ms, `synchronous = NORMAL`, and 64 MB page cache (`app.py`).
   - All unhandled `500` exceptions pass through `_friendly_error_response(...)` in `routes.py` so raw SQL/stack traces are logged server-side only and never exposed to end users.

---

## 3. Upload & Validation Sequence

```mermaid
sequenceDiagram
    participant C as Candidate Browser
    participant A as Flask API (routes.py)
    participant V as CV & EXIF (cv/*)
    participant D as Disk (uploads/)
    participant DB as SQLite (WAL)

    C->>A: POST /api/upload/old-photos (multipart)
    A->>D: Save raw original bytes (no re-encoding)
    A->>V: validate_old_photo() -> size >= 128KB, 1 face, DateTimeOriginal
    A->>V: compute_sha256(), compute_dhash(), duplicate & face checks
    A->>DB: INSERT Photo + validation_results
    A->>V: capture_raw_exif_snapshot()
    A->>DB: INSERT RawExifRecord (raw_exif_b64 + parsed_exif_json)
    A-->>C: 200 OK (validation status, EXIF Date/Time, duplicate flags)
```

---

## 4. Data Model Overview

```mermaid
erDiagram
    USER ||--o{ PHOTO : owns
    USER ||--o{ USER_FACE_EMBEDDING : has
    PHOTO ||--o| USER_FACE_EMBEDDING : indexed_by
    PHOTO ||--o{ RAW_EXIF_RECORD : archived_in
    CAPTURE_SESSION ||--o{ CAPTURE_PHOTO : contains
    ADMIN_USER ||--o{ ADMIN_AUDIT : logs

    USER {
        int id PK
        string name
        string email
        string mobile_no
        date dob
        string country
        string gender
        string ethnicity
        bool is_approved
    }
    PHOTO {
        int id PK
        int user_id FK
        string photo_type
        string file_path
        string custom_filename
        int file_size
        text validation_results
        bool is_valid
    }
    RAW_EXIF_RECORD {
        int id PK
        int photo_id FK
        int user_id
        string photo_type
        string file_sha256
        text raw_exif_b64
        text parsed_exif_json
        string datetime_original
    }
```

---

## 5. Security, RBAC & Operational Controls

- **Admin RBAC (`routes.py`):** JWT-authenticated admin roles (`master_admin`, `admin`, `viewer`). Viewers have read-only access (PII masked, mutations/exports/restores blocked).
- **Duplicate & Fraud Controls:** Exact SHA-256 + perceptual dHash (`duplicate_detector.py`) and 128-d SFace face embeddings (`face_duplicate_detector.py`) with cross-worker cache invalidation (`FaceCacheRevision`).
- **Verification Suite (`backend/tests/`):** Automated `pytest` coverage across pagination/RBAC, AI triage sanitization, EXIF roundtrip, Phase 1 verification, and TELUS ZIP export.
