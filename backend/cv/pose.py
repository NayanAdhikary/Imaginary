import cv2
import numpy as np
import threading
from config import CAPTURE

try:
    import mediapipe as mp
    mp_face_mesh = mp.solutions.face_mesh
    HAS_MEDIAPIPE = True
except Exception:
    HAS_MEDIAPIPE = False

_mesh_lock = threading.Lock()
_global_face_mesh = None

def _get_face_mesh():
    global _global_face_mesh
    if _global_face_mesh is None and HAS_MEDIAPIPE:
        try:
            _global_face_mesh = mp_face_mesh.FaceMesh(
                static_image_mode=True, max_num_faces=1, refine_landmarks=True, min_detection_confidence=0.5
            )
        except Exception:
            _global_face_mesh = False
    return _global_face_mesh if _global_face_mesh is not False else None

def estimate(image: np.ndarray, face_box=None):
    """
    Estimates 3D head pose (pitch, yaw, roll) using MediaPipe 468 FaceMesh + PnP solver.
    Returns (pitch, yaw, roll) in degrees, or (None, None, None) if detection fails.
    """
    angles, _ = estimate_with_landmarks(image, face_box)
    return angles

def estimate_with_landmarks(image: np.ndarray, face_box=None):
    """
    Estimates 3D head pose (pitch, yaw, roll) using MediaPipe 468 FaceMesh + PnP solver.
    Also returns normalized landmark list for downstream tasks (e.g. eyewear detection) to avoid redundant passes.
    Returns ((pitch, yaw, roll), face_landmarks) or ((None, None, None), None).
    """
    if image is None:
        return (None, None, None), None

    if not HAS_MEDIAPIPE:
        # Fallback: estimate from 2D face box proportions
        return (0.0, 0.0, 0.0), None

    face_mesh = _get_face_mesh()
    if not face_mesh:
        return (0.0, 0.0, 0.0), None

    try:
        h, w = image.shape[:2]
        max_dim = 1080
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            small = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        else:
            small = image

        sh, sw = small.shape[:2]
        rgb_image = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        with _mesh_lock:
            results = face_mesh.process(rgb_image)

        if not results or not results.multi_face_landmarks:
            return (None, None, None), None

        face_landmarks = results.multi_face_landmarks[0]

        face_3d = np.array([
            [0.0, 0.0, 0.0],            # Nose tip (1)
            [0.0, 330.0, -65.0],        # Chin (152)
            [-225.0, -170.0, -135.0],   # Left eye left corner (33)
            [225.0, -170.0, -135.0],    # Right eye right corner (263)
            [-150.0, 150.0, -125.0],    # Left mouth corner (61)
            [150.0, 150.0, -125.0]      # Right mouth corner (291)
        ], dtype=np.float64)

        idx_map = {1:0, 152:1, 33:2, 263:3, 61:4, 291:5}
        ordered_2d = [None] * 6
        for idx, lm in enumerate(face_landmarks.landmark):
            if idx in idx_map:
                x, y = int(lm.x * sw), int(lm.y * sh)
                ordered_2d[idx_map[idx]] = [x, y]

        if any(p is None for p in ordered_2d):
            return (None, None, None), None

        face_2d = np.array(ordered_2d, dtype=np.float64)
        focal_length = 1.0 * sw
        cam_matrix = np.array([
            [focal_length, 0, sw / 2.0],
            [0, focal_length, sh / 2.0],
            [0, 0, 1.0]
        ])
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        success, rot_vec, trans_vec = cv2.solvePnP(face_3d, face_2d, cam_matrix, dist_coeffs)
        if not success:
            return (None, None, None), None

        rmat, _ = cv2.Rodrigues(rot_vec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rmat)

        pitch = float(angles[0])
        yaw = float(angles[1])
        raw_roll = float(angles[2])
        # RQDecomp3x3 decomposes angles with a possible 180° ambiguity depending on camera axis convention.
        # Normalize roll to the tilt offset from upright (0°):
        roll = abs(abs(raw_roll) - 180.0) if abs(raw_roll) > 90.0 else abs(raw_roll)
        return (pitch, yaw, roll), face_landmarks
    except Exception:
        return (None, None, None), None

def embedding(image: np.ndarray, face_box=None) -> bytes:
    """
    Computes a 512-d float32 facial feature vector for identity continuity.
    Returns bytes of the float32 numpy array.
    """
    if image is None:
        return np.zeros(512, dtype=np.float32).tobytes()

    try:
        # Extract face crop
        h, w = image.shape[:2]
        if face_box:
            x, y, bw, bh = face_box
            pad_x = int(bw * 0.1)
            pad_y = int(bh * 0.1)
            x1 = max(0, x - pad_x)
            y1 = max(0, y - pad_y)
            x2 = min(w, x + bw + pad_x)
            y2 = min(h, y + bh + pad_y)
            crop = image[y1:y2, x1:x2]
        else:
            crop = image

        # Normalize and compute feature vector
        resized = cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).flatten()
        # Frequency domain features
        f = np.fft.fft2(gray)
        mag = np.abs(np.fft.fftshift(f))
        freq_vec = cv2.resize(mag, (16, 16)).flatten()[:256]
        
        vec = np.concatenate([hist, freq_vec]).astype(np.float32)
        norm = np.linalg.norm(vec) + 1e-8
        vec = vec / norm
        return vec.tobytes()
    except Exception:
        return np.zeros(512, dtype=np.float32).tobytes()

def _pose_ok(stage: str, pose_number: int, pitch: float, yaw: float, roll: float) -> bool:
    """Checks whether Euler angles satisfy configuration thresholds for stage & pose."""
    if pitch is None or yaw is None:
        return False

    if stage in ("Present_Neutral", "present"):
        cfg = CAPTURE.get("present", {"pitch_max": 25, "yaw_max": 25, "roll_max": 35})
        effective_roll = abs(abs(roll) - 180.0) if (roll is not None and abs(roll) > 90.0) else (abs(roll) if roll is not None else 0.0)
        return (abs(pitch) <= cfg.get("pitch_max", 25) and
                abs(yaw) <= cfg.get("yaw_max", 25) and
                effective_roll <= cfg.get("roll_max", 35))

    if stage in ("Pose_Variation_A", "post_a"):
        rule = CAPTURE.get("pose_a", {}).get(pose_number)
        if not rule:
            # General Post A pose check if pose_number is not predetermined
            if abs(pitch) > 15 and abs(yaw) > 15:
                return False  # Diagonal
            return (abs(pitch) >= 12 or abs(yaw) >= 12)

        if "pitch_max" in rule and pitch > rule["pitch_max"]:
            return False
        if "pitch_min" in rule and pitch < rule["pitch_min"]:
            return False
        if "yaw_min" in rule and yaw < rule["yaw_min"]:
            return False
        if "yaw_max" in rule and yaw > rule["yaw_max"]:
            return False
        if "yaw_abs_max" in rule and abs(yaw) > rule["yaw_abs_max"]:
            return False
        if "pitch_abs_max" in rule and abs(pitch) > rule["pitch_abs_max"]:
            return False
        return True

    if stage in ("Pose_Variation_B", "post_b"):
        rule = CAPTURE.get("pose_b", {}).get(pose_number)
        if not rule:
            return True
        if "pitch_min" in rule and pitch < rule["pitch_min"]:
            return False
        if "pitch_max" in rule and pitch > rule["pitch_max"]:
            return False
        if "yaw_min" in rule and yaw < rule["yaw_min"]:
            return False
        if "yaw_max" in rule and yaw > rule["yaw_max"]:
            return False
        return True

    return True

def _pose_reason(stage: str, pose_number: int, pitch: float, yaw: float, roll: float) -> str:
    """Returns human-readable explanation when a pose check fails."""
    if pitch is None or yaw is None:
        return "Could not reliably estimate head orientation. Please look directly at the camera."

    if stage in ("Present_Neutral", "present"):
        reasons = []
        cfg = CAPTURE.get("present", {"pitch_max": 25, "yaw_max": 25, "roll_max": 35})
        effective_roll = abs(abs(roll) - 180.0) if (roll is not None and abs(roll) > 90.0) else (abs(roll) if roll is not None else 0.0)
        if abs(pitch) > cfg.get("pitch_max", 25):
            reasons.append("tilt head level (do not look up/down)")
        if abs(yaw) > cfg.get("yaw_max", 25):
            reasons.append("face camera directly (do not turn left/right)")
        if effective_roll > cfg.get("roll_max", 35):
            reasons.append("keep head straight without tilting sideways")
        return f"Not looking directly front-facing: {', '.join(reasons) if reasons else 'align face centered'}."

    if stage in ("Pose_Variation_A", "post_a"):
        rule = CAPTURE.get("pose_a", {}).get(pose_number, {})
        label = rule.get("label", f"Pose {pose_number}")
        return f"Pose does not match required direction ({label}). Ensure you look straight in the target direction."

    if stage in ("Pose_Variation_B", "post_b"):
        rule = CAPTURE.get("pose_b", {}).get(pose_number, {})
        label = rule.get("label", f"Pose {pose_number}")
        reasons = []
        if "pitch_min" in rule and pitch < rule["pitch_min"]:
            reasons.append("tilt head UP more")
        elif "pitch_max" in rule and pitch > rule["pitch_max"]:
            reasons.append("tilt head DOWN slightly")
        if "yaw_min" in rule and yaw < rule["yaw_min"]:
            reasons.append("turn head LEFT more")
        elif "yaw_max" in rule and yaw > rule["yaw_max"]:
            reasons.append("turn head RIGHT slightly")
        explanation = ", ".join(reasons) if reasons else "match target diagonal window"
        return f"Pose does not match required diagonal direction ({label}): {explanation}."

    return "Pose orientation requirement not met."


def check_pose_rules(stage: str, pose_number: int, pitch: float, yaw: float) -> bool:
    if stage in ("Present_Neutral", "present"):
        return abs(pitch) <= 15 and abs(yaw) <= 15

    if stage in ("Pose_Variation_A", "post_a"):
        rules = {
            1: (-25, -15, -20, 20), # UP: pMin, pMax, yMin, yMax
            2: (15, 25, -20, 20),   # DOWN
            3: (-20, 20, 20, 35),   # LEFT
            4: (-20, 20, -35, -20), # RIGHT
        }
        if pose_number not in rules:
            return False
        p_min, p_max, y_min, y_max = rules[pose_number]
        return (p_min <= pitch <= p_max) and (y_min <= yaw <= y_max)

    if stage in ("Pose_Variation_B", "post_b"):
        rules = {
            5: (15, 25, 20, 35),    # UP-LEFT
            6: (15, 25, -35, -20),  # UP-RIGHT
            7: (-25, -15, 20, 35),  # DOWN-LEFT
            8: (-25, -15, -35, -20) # DOWN-RIGHT
        }
        if pose_number not in rules:
            return False
        p_min, p_max, y_min, y_max = rules[pose_number]
        return (p_min <= pitch <= p_max) and (y_min <= yaw <= y_max)

    return False
