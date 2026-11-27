import cv2
import numpy as np

def detect_from_landmarks(image: np.ndarray, face_landmarks) -> bool:
    """
    Ultra-fast eyewear detection using pre-computed face landmarks.
    Zero redundant neural network inference.
    """
    if image is None or face_landmarks is None:
        return False
    try:
        h, w = image.shape[:2]
        landmarks = face_landmarks.landmark
        x_coords = [int(landmarks[33].x * w), int(landmarks[263].x * w)]
        y_coords = [int(landmarks[27].y * h), int(landmarks[145].y * h)]
        x_min = max(0, min(x_coords) - 20)
        x_max = min(w, max(x_coords) + 20)
        y_min = max(0, min(y_coords) - 20)
        y_max = min(h, max(y_coords) + 20)

        if x_max > x_min and y_max > y_min:
            eye_region = image[y_min:y_max, x_min:x_max]
            gray = cv2.cvtColor(eye_region, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, 100, 200)
            edge_density = float(np.sum(edges > 0) / (edges.size + 1e-8))
            return edge_density > 0.08
    except Exception:
        pass
    return False

def detect(image: np.ndarray, face_box=None, landmarks=None) -> bool:
    """
    Detects whether the person in the image is wearing glasses/eyewear.
    Uses Canny edge density across the orbital / bridge region.
    Returns True if glasses detected, False otherwise.
    """
    if image is None:
        return False

    if landmarks is not None:
        return detect_from_landmarks(image, landmarks)

    h, w = image.shape[:2]

    # Method 1: Use cached FaceMesh from pose module
    try:
        from . import pose
        mesh = pose._get_face_mesh()
        if mesh:
            max_dim = 1080
            if max(h, w) > max_dim:
                scale = max_dim / float(max(h, w))
                small = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            else:
                small = image
            sh, sw = small.shape[:2]
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            with pose._mesh_lock:
                results = mesh.process(rgb)
            if results and results.multi_face_landmarks:
                return detect_from_landmarks(small, results.multi_face_landmarks[0])
    except Exception:
        pass

    # Method 2: Geometric face box fallback
    if face_box:
        try:
            fx, fy, fw, fh = face_box
            # The eye region typically spans roughly y + 0.2*fh to y + 0.5*fh
            ey1 = int(fy + fh * 0.2)
            ey2 = int(fy + fh * 0.5)
            ex1 = int(fx + fw * 0.15)
            ex2 = int(fx + fw * 0.85)
            if ey2 > ey1 and ex2 > ex1 and ey2 <= h and ex2 <= w:
                crop = image[ey1:ey2, ex1:ex2]
                gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 100, 200)
                edge_density = float(np.sum(edges > 0) / (edges.size + 1e-8))
                return edge_density > 0.09
        except Exception:
            pass

    return False

