import cv2
import mediapipe as mp
import numpy as np
from PIL import Image
import os
from sklearn.cluster import KMeans


class ImageProcessor:
    def __init__(self):
        self.mp_face_detection = mp.solutions.face_detection
        self.mp_face_mesh = mp.solutions.face_mesh
        self.mp_pose = mp.solutions.pose
        self.mp_drawing = mp.solutions.drawing_utils

    def _generate_advanced_metadata(self, image_path, image, num_faces, base_results):
        meta = {
            "image_id": os.path.basename(image_path),
            "face_detected": num_faces > 0,
            "num_faces": num_faces,
            "face_bbox": None,
            "yaw": 0,
            "pitch": 0,
            "roll": 0,
            "eyes_open": base_results.get('eyes_visible', False),
            "face_occlusion": False,
            "blur_score": 0,
            "brightness": 0,
            "resolution": f"{image.shape[1]}x{image.shape[0]}",
            "face_size_percent": 0,
            "centered": False,
            "quality_score": 0,
            "validation_status": "FAIL"
        }

        # Calculate Brightness
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        meta["brightness"] = int(np.mean(hsv[:, :, 2]))

        # Calculate Blur
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        meta["blur_score"] = int(cv2.Laplacian(gray, cv2.CV_64F).var())

        # Head Pose and BBox
        head_pose = self._estimate_head_pose(image)
        if head_pose[0] is not None:
            p, y, r = head_pose
            r = (r + 180) % 360
            if r > 180: r -= 360
            meta["pitch"] = round(p, 1)
            meta["yaw"] = round(y, 1)
            meta["roll"] = round(r, 1)

        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with self.mp_face_detection.FaceDetection(model_selection=0, min_detection_confidence=0.5) as face_detection:
            results = face_detection.process(rgb_image)
            if results.detections:
                bboxC = results.detections[0].location_data.relative_bounding_box
                img_h, img_w, _ = image.shape
                x = int(bboxC.xmin * img_w)
                y = int(bboxC.ymin * img_h)
                w = int(bboxC.width * img_w)
                h = int(bboxC.height * img_h)
                meta["face_bbox"] = [x, y, w, h]
                
                # Face size percent
                face_area = w * h
                img_area = img_w * img_h
                meta["face_size_percent"] = round((face_area / img_area) * 100, 1)

                # Centered
                center_x, center_y = x + w/2, y + h/2
                dist_from_center = np.sqrt(((center_x - img_w/2)/img_w)**2 + ((center_y - img_h/2)/img_h)**2)
                meta["centered"] = bool(dist_from_center < 0.2)

        # Face Occlusion
        meta["face_occlusion"] = bool(self._detect_glasses(image))

        # Quality Score
        qs = 0
        if meta["blur_score"] > 70: qs += 30
        if 80 < meta["brightness"] < 200: qs += 20
        if meta["centered"]: qs += 25
        if meta["face_size_percent"] > 10: qs += 25
        meta["quality_score"] = qs

        # Validation Rule
        if abs(meta["roll"]) < 10 and meta["blur_score"] > 70 and meta["eyes_open"]:
            meta["validation_status"] = "PASS"
        else:
            meta["validation_status"] = "FAIL"

        return meta

    # ------------------------------------------------------------------ #
    #  Public validators                                                   #
    # ------------------------------------------------------------------ #

    def _extract_exif_date(self, image_path):
        try:
            from PIL import Image, ExifTags
            import pillow_heif
            pillow_heif.register_heif_opener()
            img = Image.open(image_path)
            exif = img._getexif()
            if not exif:
                return None
            for tag_id, value in exif.items():
                tag = ExifTags.TAGS.get(tag_id, tag_id)
                if tag == 'DateTimeOriginal':
                    return str(value)
            if 306 in exif:
                return str(exif[306])
            return None
        except Exception:
            return None

    def validate_old_photo(self, image_path):
        """Validate old photo:
        - File >= 128 KB
        - At least one face detected
        - Eyes clearly visible
        """
        results = {
            'file_size_valid': False,
            'subjects_detected': 0,
            'eyes_visible': False,
            'exif_date': None,
            'is_valid': False,
            'rejection_reasons': []
        }

        # Extract EXIF date
        results['exif_date'] = self._extract_exif_date(image_path)

        # File size check
        file_size = os.path.getsize(image_path)
        results['file_size_valid'] = file_size >= (128 * 1024)

        # Load image and run detections
        image = cv2.imread(image_path)
        if image is not None:
            face_count, eyes_visible = self._detect_faces_and_eyes(image)
            results['subjects_detected'] = face_count
            results['eyes_visible'] = eyes_visible

        # Cast to native Python bool to avoid numpy.bool_ JSON serialization errors
        results['file_size_valid'] = bool(results['file_size_valid'])
        results['eyes_visible']    = bool(results['eyes_visible'])
        
        # Generate advanced JSON metadata if valid EXIF date is found
        if results['exif_date']:
            advanced_metadata = self._generate_advanced_metadata(image_path, image, face_count, results)
            results['advanced_metadata'] = advanced_metadata

        # Check if actual date exists for old photos
        if not results['exif_date']:
            results['is_valid'] = False
        else:
            results['is_valid'] = bool(
                results['file_size_valid'] and
                results['subjects_detected'] > 0 and
                results['eyes_visible']
            )

        reasons = []
        if not results['file_size_valid']:
            reasons.append("File size is below 128KB")
        if results['subjects_detected'] == 0:
            reasons.append("No person or face detected in the photo")
        if not results['eyes_visible']:
            reasons.append("Eyes are not clearly visible or unobstructed")
        if not results['exif_date']:
            reasons.append("Missing actual Date (EXIF DateTimeOriginal) on the device")
        results['rejection_reasons'] = reasons

        return results

    def validate_present_photo(self, image_path, background_images=None):
        """Validate present photo:
        - Must be straight looking (front-facing) using strict pitch/yaw
        - Both shoulders must be visible
        - Detect if person is wearing glasses (for the 50% rule)
        """
        results = {
            'front_facing': False,
            'shoulders_visible': False,
            'has_glasses': False,
            'exif_date': None,
            'is_valid': False,
            'rejection_reasons': []
        }
        
        results['exif_date'] = self._extract_exif_date(image_path)

        image = cv2.imread(image_path)
        if image is None:
            results['rejection_reasons'] = ["Unable to read image file"]
            return results

        # Convert to RGB early for multiple checks
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        reasons = []

        # 1. Check face front using head pose estimation (pitch, yaw, roll)
        head_pose = self._estimate_head_pose(image)
        if head_pose[0] is None:
            front_facing = False
            reasons.append("No face detected.")
        else:
            pitch, yaw, roll = head_pose
            
            # Normalize roll just like pitch was normalized in the pose estimator
            roll = (roll + 180) % 360
            if roll > 180:
                roll -= 360
                
            # Face is straight if pitch, yaw, and roll are within +/- 25 degrees
            front_facing = bool(-25 <= pitch <= 25 and -25 <= yaw <= 25 and -25 <= roll <= 25)
            if not front_facing:
                reasons.append("Face must be straight to camera.")
        
        results['front_facing'] = front_facing

        # 2. Check shoulder visibility
        shoulders_visible = self._check_shoulder_visibility(rgb_image)
        results['shoulders_visible'] = shoulders_visible
        if not shoulders_visible:
            reasons.append("Both shoulders are not clearly visible in the frame.")

        # 3. Detect glasses
        results['has_glasses'] = bool(self._detect_glasses(image))

        if not results['exif_date']:
            reasons.append("Missing actual Date (EXIF DateTimeOriginal) on the device")

        # Determine validity
        is_valid = front_facing and shoulders_visible and bool(results['exif_date'])

        results['is_valid'] = is_valid
        results['rejection_reasons'] = reasons

        return results

    def _classify_post_a(self, pitch, yaw):
        if pitch > 15 and abs(yaw) < 15:
            return 'UP'
        elif pitch < -15 and abs(yaw) < 15:
            return 'DOWN'
        elif yaw > 15 and abs(pitch) < 15:
            return 'LEFT'
        elif yaw < -15 and abs(pitch) < 15:
            return 'RIGHT'
        else:
            if abs(pitch) > abs(yaw):
                return 'UP' if pitch > 0 else 'DOWN'
            else:
                return 'LEFT' if yaw > 0 else 'RIGHT'

    def _classify_post_b(self, pitch, yaw):
        p_dir = 'UP' if pitch >= 0 else 'DOWN'
        y_dir = 'LEFT' if yaw >= 0 else 'RIGHT'
        return f"{p_dir}-{y_dir}"

    def validate_post_a_photo(self, image_path):
        results = {
            'is_valid': True,
            'detected_pose': 'UNASSIGNED',
            'pitch': None,
            'yaw': None,
            'exif_date': None,
            'rejection_reasons': []
        }

        results['exif_date'] = self._extract_exif_date(image_path)

        image = cv2.imread(image_path)
        if image is None:
            results['rejection_reasons'] = ["Unable to read image file"]
            results['is_valid'] = False
            return results

        head_pose = self._estimate_head_pose(image)
        if head_pose[0] is not None:
            pitch, yaw, _ = head_pose
            results['pitch'] = round(pitch, 1)
            results['yaw'] = round(yaw, 1)
            results['detected_pose'] = self._classify_post_a(pitch, yaw)
            
        if not results['exif_date']:
            results['rejection_reasons'].append("Missing actual Date (EXIF DateTimeOriginal) on the device")
            results['is_valid'] = False

        return results

    def validate_post_b_photo(self, image_path):
        results = {
            'is_valid': True,
            'detected_pose': 'UNASSIGNED',
            'pitch': None,
            'yaw': None,
            'exif_date': None,
            'rejection_reasons': []
        }

        results['exif_date'] = self._extract_exif_date(image_path)

        image = cv2.imread(image_path)
        if image is None:
            results['rejection_reasons'] = ["Unable to read image file"]
            results['is_valid'] = False
            return results

        head_pose = self._estimate_head_pose(image)
        if head_pose[0] is not None:
            pitch, yaw, _ = head_pose
            results['pitch'] = round(pitch, 1)
            results['yaw'] = round(yaw, 1)
            results['detected_pose'] = self._classify_post_b(pitch, yaw)

        if not results['exif_date']:
            results['rejection_reasons'].append("Missing actual Date (EXIF DateTimeOriginal) on the device")
            results['is_valid'] = False

        return results

    # ------------------------------------------------------------------ #
    #  Private helpers                                                     #
    # ------------------------------------------------------------------ #

    def _detect_glasses(self, image):
        """Simple heuristic to detect glasses using edge detection around the eye region."""
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with self.mp_face_mesh.FaceMesh(
            static_image_mode=True, max_num_faces=1, refine_landmarks=True, min_detection_confidence=0.5
        ) as face_mesh:
            results = face_mesh.process(rgb_image)
            if not results.multi_face_landmarks:
                return False  # No face detected
                
            landmarks = results.multi_face_landmarks[0].landmark
            h, w = image.shape[:2]
            
            # Get bounding box around both eyes and nose bridge
            # Landmark 33 (left eye outer), 263 (right eye outer), 27 (nose bridge top), 152 (chin)
            # We'll isolate the rectangular region containing the eyes
            x_coords = [int(landmarks[33].x * w), int(landmarks[263].x * w)]
            y_coords = [int(landmarks[27].y * h), int(landmarks[145].y * h)] # 145 is bottom of left eye
            
            x_min = max(0, min(x_coords) - 20)
            x_max = min(w, max(x_coords) + 20)
            y_min = max(0, min(y_coords) - 20)
            y_max = min(h, max(y_coords) + 20)
            
            if x_max <= x_min or y_max <= y_min:
                return False
                
            # Crop the eye region
            eye_region = image[y_min:y_max, x_min:x_max]
            gray = cv2.cvtColor(eye_region, cv2.COLOR_BGR2GRAY)
            
            # Apply Canny edge detection
            edges = cv2.Canny(gray, 100, 200)
            
            # Calculate edge density
            edge_density = np.sum(edges > 0) / edges.size
            
            # Glasses frames typically introduce many sharp edges in this region
            return edge_density > 0.08  # Threshold for glasses

    def _estimate_head_pose(self, image):
        """Estimates head pitch and yaw using MediaPipe FaceMesh."""
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with self.mp_face_mesh.FaceMesh(
            static_image_mode=True, max_num_faces=1, min_detection_confidence=0.5
        ) as face_mesh:
            results = face_mesh.process(rgb_image)
            if not results.multi_face_landmarks:
                return None, None

            face_landmarks = results.multi_face_landmarks[0]
            img_h, img_w, _ = image.shape

            face_2d = []
            face_3d = np.array([
                [0.0, 0.0, 0.0],            # Nose tip (1)
                [0.0, 330.0, -65.0],        # Chin (152) - Positive Y is DOWN in image coords
                [-225.0, -170.0, -135.0],   # Left eye left corner (33)
                [225.0, -170.0, -135.0],    # Right eye right corner (263)
                [-150.0, 150.0, -125.0],    # Left Mouth corner (61)
                [150.0, 150.0, -125.0]      # Right mouth corner (291)
            ], dtype=np.float64)

            for idx, lm in enumerate(face_landmarks.landmark):
                if idx in [1, 152, 33, 263, 61, 291]:
                    x, y = int(lm.x * img_w), int(lm.y * img_h)
                    face_2d.append([x, y])
            
            # Ensure the points correspond exactly to the 3D model ordering
            idx_map = {1:0, 152:1, 33:2, 263:3, 61:4, 291:5}
            ordered_2d = [None] * 6
            for idx, lm in enumerate(face_landmarks.landmark):
                if idx in idx_map:
                    x, y = int(lm.x * img_w), int(lm.y * img_h)
                    ordered_2d[idx_map[idx]] = [x, y]
                    
            face_2d = np.array(ordered_2d, dtype=np.float64)

            focal_length = 1 * img_w
            cam_matrix = np.array([
                [focal_length, 0, img_w / 2],
                [0, focal_length, img_h / 2],
                [0, 0, 1]
            ])
            dist_coeffs = np.zeros((4, 1), dtype=np.float64)

            success, rot_vec, trans_vec = cv2.solvePnP(face_3d, face_2d, cam_matrix, dist_coeffs)

            rmat, jac = cv2.Rodrigues(rot_vec)
            angles, mtxR, mtxQ, Qx, Qy, Qz = cv2.RQDecomp3x3(rmat)

            pitch = angles[0]
            yaw = angles[1]
            roll = angles[2]

            # Do not invert pitch and yaw. The raw angles correctly correspond to:
            # + pitch = UP, - pitch = DOWN
            # + yaw = LEFT, - yaw = RIGHT (Subject's perspective)
            # (Based on visual testing)

            return pitch, yaw, roll

    def _detect_faces_and_eyes(self, image):
        """Detect face count and eye visibility (used for old photos)."""
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        with self.mp_face_detection.FaceDetection(
            model_selection=0, min_detection_confidence=0.5
        ) as face_detection:
            det_results = face_detection.process(rgb_image)

            face_count = 0
            eyes_visible = False

            if det_results.detections:
                face_count = len(det_results.detections)

                with self.mp_face_mesh.FaceMesh(
                    static_image_mode=True,
                    max_num_faces=1,
                    refine_landmarks=True,
                    min_detection_confidence=0.5
                ) as face_mesh:
                    mesh_results = face_mesh.process(rgb_image)
                    if mesh_results.multi_face_landmarks:
                        landmarks = mesh_results.multi_face_landmarks[0]
                        eyes_visible = self._check_eye_visibility(landmarks, image.shape)

            return face_count, eyes_visible

    def _check_face_front_and_eyes(self, rgb_image, image_shape):
        """Single face-mesh pass: check front-facing alignment and eye openness."""
        with self.mp_face_mesh.FaceMesh(
            static_image_mode=True,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5
        ) as face_mesh:
            results = face_mesh.process(rgb_image)
            if not results.multi_face_landmarks:
                return False, False

            landmarks = results.multi_face_landmarks[0]
            h, w = image_shape[:2]

            # Front-facing: nose tip should be close to mouth midpoint horizontally
            nose_tip    = landmarks.landmark[1]
            left_mouth  = landmarks.landmark[61]
            right_mouth = landmarks.landmark[291]

            nose_x       = nose_tip.x * w
            mouth_center = ((left_mouth.x + right_mouth.x) / 2) * w
            front_facing = bool(abs(nose_x - mouth_center) < 20)

            # Eye visibility
            eyes_visible = bool(self._check_eye_visibility(landmarks, image_shape))

        return front_facing, eyes_visible

    def _check_shoulder_visibility(self, rgb_image):
        """Verify both left and right shoulders are in-frame using MediaPipe Pose."""
        with self.mp_pose.Pose(
            static_image_mode=True,
            model_complexity=1,
            min_detection_confidence=0.5
        ) as pose:
            results = pose.process(rgb_image)
            if not results.pose_landmarks:
                return False

            lm = results.pose_landmarks.landmark
            LEFT  = mp.solutions.pose.PoseLandmark.LEFT_SHOULDER
            RIGHT = mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER

            l = lm[LEFT]
            r = lm[RIGHT]

            # Both must have decent visibility score AND lie inside the image bounds
            vis_ok   = bool(l.visibility >= 0.5 and r.visibility >= 0.5)
            frame_ok = bool(0.0 < l.x < 1.0 and 0.0 < l.y < 1.0 and
                            0.0 < r.x < 1.0 and 0.0 < r.y < 1.0)

            return bool(vis_ok and frame_ok)

    def _check_eye_visibility(self, landmarks, image_shape):
        """Check that both eyes have enough visible landmarks and are open."""
        h, w = image_shape[:2]

        left_eye_points  = [33, 7, 163, 144, 145, 153, 154, 155,
                            133, 173, 157, 158, 159, 160, 161, 246]
        right_eye_points = [362, 382, 381, 380, 374, 373, 390, 249,
                            263, 466, 388, 387, 386, 385, 384, 398]

        def get_coords(pts):
            return [(int(landmarks.landmark[p].x * w),
                     int(landmarks.landmark[p].y * h)) for p in pts]

        def eye_openness(coords):
            ys = [c[1] for c in coords]
            return max(ys) - min(ys) if ys else 0

        lc = get_coords(left_eye_points)
        rc = get_coords(right_eye_points)

        return bool(len(lc) > 8 and len(rc) > 8 and
                     eye_openness(lc) > 3 and eye_openness(rc) > 3)

    def _check_background_difference(self, current_image, other_images):
        """Compare background colour (bottom 40% of frame) against all other photos.
        Returns False if any photo has a too-similar background.
        """
        if not other_images:
            return True

        h = current_image.shape[0]
        bg_start = int(h * 0.6)
        current_colors = self._get_dominant_colors(current_image[bg_start:, :])

        for path in other_images:
            other = cv2.imread(path)
            if other is None:
                continue
            oh = other.shape[0]
            other_colors = self._get_dominant_colors(other[int(oh * 0.6):, :])
            if self._color_similarity(current_colors, other_colors) > 0.85:
                return False

        return True

    def _get_dominant_colors(self, image, k=5):
        """K-means dominant colours from an image region."""
        small = cv2.resize(image, (100, 100))
        data  = np.float32(small.reshape((-1, 3)))
        km    = KMeans(n_clusters=k, random_state=42, n_init=10)
        km.fit(data)
        return km.cluster_centers_

    def _color_similarity(self, colors1, colors2):
        """Normalised similarity score [0, 1] between two dominant-colour sets."""
        min_dists = []
        for c1 in colors1:
            dists = [np.linalg.norm(c1 - c2) for c2 in colors2]
            min_dists.append(min(dists))
        avg = np.mean(min_dists)
        return 1 / (1 + avg / 100)

    def _check_image_quality(self, image):
        """Sharpness (Laplacian variance) and brightness check."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
        brightness = np.mean(gray)
        return bool(lap_var > 80 and 40 < brightness < 220)

    def _detect_filter(self, image):
        """Detect heavy saturation or blur filters (legacy helper, unused)."""
        hsv  = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        if np.mean(hsv[:, :, 1]) > 150:
            return True
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if cv2.Laplacian(gray, cv2.CV_64F).var() < 100:
            return True
        return False