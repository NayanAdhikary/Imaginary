import cv2
import numpy as np
import io
import threading
from PIL import Image

# Initialize MediaPipe Face Detection (Google AI) for high precision & false-positive rejection
try:
    import mediapipe as mp
    mp_face = mp.solutions.face_detection
    HAS_MEDIAPIPE = True
except Exception:
    HAS_MEDIAPIPE = False

_detector_lock = threading.Lock()
_global_face_detector = None

def _get_face_detector():
    global _global_face_detector
    if _global_face_detector is None and HAS_MEDIAPIPE:
        try:
            _global_face_detector = mp_face.FaceDetection(model_selection=1, min_detection_confidence=0.55)
        except Exception:
            _global_face_detector = False
    return _global_face_detector if _global_face_detector is not False else None

# Fallback Haar Cascades
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
profile_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_profileface.xml')

def decode(raw_bytes: bytes):
    """
    Decodes raw image bytes into an OpenCV BGR numpy array.
    Supports JPEG, PNG, WebP, TIFF, and HEIC (via PIL).
    Returns None if decoding fails.
    """
    if not raw_bytes or len(raw_bytes) == 0:
        return None
    try:
        # Fast path: cv2 imdecode
        np_arr = np.frombuffer(raw_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is not None:
            return img
    except Exception:
        pass

    try:
        # PIL fallback for alpha PNG, WebP, or HEIC
        with Image.open(io.BytesIO(raw_bytes)) as pil_img:
            rgb = pil_img.convert('RGB')
            return cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
    except Exception:
        return None

def short_side(img: np.ndarray) -> int:
    """Returns the shortest dimension (in pixels) of the image."""
    if img is None:
        return 0
    h, w = img.shape[:2]
    return min(h, w)

def laplacian_var(img: np.ndarray) -> float:
    """Measures image sharpness / blur variance using cv2.Laplacian."""
    if img is None:
        return 0.0
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())
    except Exception:
        return 0.0

def filter_dominant_faces(boxes, img_shape):
    """
    Filters detected bounding boxes to isolate genuine human faces
    and remove background garland, floral, fabric, or artifact false detections.
    """
    if not boxes or len(boxes) <= 1:
        return boxes

    h, w = img_shape
    total_area = h * w

    # Calculate (box, area)
    box_areas = [(b, b[2] * b[3]) for b in boxes]
    max_area = max(a for b, a in box_areas)

    filtered = []
    for b, a in box_areas:
        # Keep if it is not a tiny background artifact (< 0.5% of total image or < 20% of dominant face)
        if (a / total_area) >= 0.005 or (a / max_area) >= 0.20:
            filtered.append(b)

    return filtered if len(filtered) > 0 else boxes

def detect_faces(img: np.ndarray):
    """
    Detects faces in the image.
    Uses MediaPipe Face Detection for high accuracy and resistance to false positives
    from decorative floral backgrounds, saree prints, or jewelry.
    Falls back to OpenCV Haar cascades if necessary.
    Returns a list of bounding boxes: [(x, y, w, h), ...]
    """
    if img is None:
        return []

    h, w = img.shape[:2]

    # 1. Primary: MediaPipe BlazeFace (Google AI) with persistent singleton & dynamic inference downscaling
    if HAS_MEDIAPIPE:
        detector = _get_face_detector()
        if detector:
            try:
                max_dim = 1080
                if max(h, w) > max_dim:
                    scale = max_dim / float(max(h, w))
                    small = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
                    inv_scale = 1.0 / scale
                else:
                    small = img
                    scale = 1.0
                    inv_scale = 1.0

                sh, sw = small.shape[:2]
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                with _detector_lock:
                    results = detector.process(rgb)

                if results and results.detections:
                    boxes = []
                    for det in results.detections:
                        score = det.score[0]
                        if score < 0.55:
                            continue
                        bb = det.location_data.relative_bounding_box
                        x = max(0, int(bb.xmin * sw * inv_scale))
                        y = max(0, int(bb.ymin * sh * inv_scale))
                        bw = min(w - x, int(bb.width * sw * inv_scale))
                        bh = min(h - y, int(bb.height * sh * inv_scale))
                        if bw > 15 and bh > 15:
                            boxes.append((x, y, bw, bh))

                    if len(boxes) > 0:
                        return filter_dominant_faces(boxes, (h, w))
            except Exception:
                pass

    # 2. Fallback: OpenCV Haar Cascade with dominant face filtering
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        min_dim = max(40, int(min(h, w) * 0.08))
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(min_dim, min_dim))
        if len(faces) == 0:
            faces = profile_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_dim, min_dim))
        boxes = [tuple(box) for box in faces]
        return filter_dominant_faces(boxes, (h, w))
    except Exception:
        return []
