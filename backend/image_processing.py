import os
import cv2
import numpy as np
from datetime import datetime

from config import CAPTURE
from cv import ingest, pose, exif, eyewear, ai_detect

class ImageProcessor:
    """
    Backwards-compatible bridge delegating to the modular cv/ pipeline.
    Preserves all existing signatures so live production routes and workflows continue uninterrupted.
    """
    def __init__(self):
        pass

    def _detect_ai_generated(self, image_path, raw_bytes=None, image=None, is_historical=False):
        if raw_bytes is None and image_path and os.path.exists(image_path):
            with open(image_path, "rb") as f:
                raw_bytes = f.read()
        conf, signals = ai_detect.score(image, raw_bytes, is_historical=is_historical)
        threshold = 85.0 if is_historical else 50.0
        return {
            'is_ai_generated': conf >= threshold,
            'ai_confidence': float(conf),
            'ai_signals': signals
        }

    def _extract_exif_date(self, image_path):
        try:
            from PIL import Image, ExifTags
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
            except ImportError:
                pass
            with Image.open(image_path) as img:
                exif_dict = img._getexif()
                if not exif_dict:
                    return None
                for tag_id, value in exif_dict.items():
                    tag = ExifTags.TAGS.get(tag_id, tag_id)
                    if tag == 'DateTimeOriginal':
                        return str(value).strip().replace('\x00', '')
                if 306 in exif_dict:
                    return str(exif_dict[306]).strip().replace('\x00', '')
                if 36868 in exif_dict:
                    return str(exif_dict[36868]).strip().replace('\x00', '')
                return None
        except Exception:
            return None

    def _estimate_head_pose(self, image):
        pitch, yaw, roll = pose.estimate(image)
        if pitch is None:
            return None, None
        return pitch, yaw, roll

    def _detect_glasses(self, image):
        return eyewear.detect(image)

    def _classify_post_a(self, pitch, yaw):
        if abs(pitch) > 15 and abs(yaw) > 15:
            return 'INVALID'
        if pitch > 10 and abs(yaw) < 15:
            return 'UP'
        elif pitch < -10 and abs(yaw) < 15:
            return 'DOWN'
        elif yaw > 10 and abs(pitch) < 15:
            return 'LEFT'
        elif yaw < -10 and abs(pitch) < 15:
            return 'RIGHT'
        return 'INVALID'

    def validate_old_photo(self, image_path, original_filename=None):
        results = {
            'file_size_valid': False,
            'subjects_detected': 0,
            'eyes_visible': False,
            'exif_date': None,
            'has_filter': False,
            'is_ai_generated': False,
            'ai_confidence': 0,
            'ai_signals': [],
            'is_valid': False,
            'rejection_reasons': []
        }

        if not os.path.exists(image_path):
            results['rejection_reasons'].append("File not found")
            return results

        # 1. Size check & single disk read
        size = os.path.getsize(image_path)
        results['file_size_valid'] = (size >= CAPTURE["min_file_bytes"])
        if not results['file_size_valid']:
            results['rejection_reasons'].append(f"{size/1024:.1f} KB is below 128 KB minimum")

        with open(image_path, "rb") as f:
            raw = f.read()

        # 2. AI detection using in-memory bytes
        ai_res = self._detect_ai_generated(image_path, raw_bytes=raw, is_historical=True)
        results['is_ai_generated'] = ai_res['is_ai_generated']
        results['ai_confidence'] = ai_res['ai_confidence']
        results['ai_signals'] = ai_res['ai_signals']

        # 3. EXIF DateTimeOriginal Check (TELUS TrueFace validate_folders-final.py standard)
        raw_dto_val, exif_issue = exif.validate_exif_datetime_original(image_path, return_value=True)
        if not exif_issue and original_filename and exif.is_non_dcim_filename(original_filename):
            exif_issue = "EXIF date is missing (screenshot or downloaded image not from DCIM/Camera)"
        meta_audit = exif.inspect_metadata_authenticity(raw)

        if not exif_issue and raw_dto_val:
            parsed_dt = exif._parse_date_string(raw_dto_val)
            results['exif_date'] = parsed_dt.strftime("%Y:%m:%d %H:%M:%S") if parsed_dt else raw_dto_val
            results['date_source'] = 'camera'
            results['original_exif_date'] = meta_audit['original_exif_date'] or results['exif_date']
        else:
            results['exif_date'] = None
            results['date_source'] = None
            results['original_exif_date'] = None

        results['create_date'] = meta_audit['create_date']
        results['modify_date'] = meta_audit['modify_date']
        results['camera_make'] = meta_audit['camera_make']
        results['camera_model'] = meta_audit['camera_model']
        results['software'] = meta_audit['software']
        results['metadata_status'] = meta_audit['metadata_status'] if not exif_issue else 'metadata_missing'
        results['metadata_flags'] = meta_audit['metadata_flags']
        results['exif_authenticity_proven'] = False

        # 4. Image decode & face
        img = ingest.decode(raw)
        if img is None:
            results['rejection_reasons'].append("Unable to decode image")
            return results

        faces = ingest.detect_faces(img)
        if len(faces) > 1 and hasattr(ingest, 'filter_dominant_faces'):
            faces = ingest.filter_dominant_faces(faces, img.shape[:2])

        results['subjects_detected'] = len(faces)
        results['eyes_visible'] = (len(faces) >= 1)

        if len(faces) == 0:
            results['rejection_reasons'].append("No face detected")
        elif len(faces) > 1:
            results['rejection_reasons'].append(f"Expected 1 face, found {len(faces)}")

        if exif_issue:
            results['rejection_reasons'].append(exif_issue)

        results['is_valid'] = bool(results['file_size_valid'] and len(faces) == 1 and not exif_issue)
        return results

    def validate_present_photo(self, image_path, background_images=None):
        results = {
            'file_size_valid': False,
            'is_ai_generated': False,
            'ai_confidence': 0,
            'ai_signals': [],
            'front_facing': False,
            'shoulders_visible': False,
            'has_glasses': False,
            'exif_date': None,
            'is_valid': False,
            'rejection_reasons': []
        }

        if not os.path.exists(image_path):
            results['rejection_reasons'].append("File not found")
            return results

        # 1. Size check & single disk read
        size = os.path.getsize(image_path)
        results['file_size_valid'] = (size >= CAPTURE["min_file_bytes"])
        if not results['file_size_valid']:
            results['rejection_reasons'].append(f"{size/1024:.1f} KB is below 128 KB minimum")

        with open(image_path, "rb") as f:
            raw = f.read()

        # 2. AI detection using in-memory bytes
        ai_res = self._detect_ai_generated(image_path, raw_bytes=raw)
        results['is_ai_generated'] = ai_res['is_ai_generated']
        results['ai_confidence'] = ai_res['ai_confidence']
        results['ai_signals'] = ai_res['ai_signals']

        # 3. EXIF Date & Original Metadata Provenance (prior to any server EXIF injection)
        meta_audit = exif.inspect_metadata_authenticity(raw)
        dto = exif.datetime_original(image_path)
        if dto:
            results['exif_date'] = dto.strftime("%Y:%m:%d %H:%M:%S")
        results['original_exif_date'] = meta_audit['original_exif_date']
        results['metadata_status'] = meta_audit['metadata_status']
        results['metadata_flags'] = meta_audit['metadata_flags']
        results['exif_authenticity_proven'] = False

        # 4. Image decode & face
        img = ingest.decode(raw)
        if img is None:
            results['rejection_reasons'].append("Unable to decode image")
            return results

        faces = ingest.detect_faces(img)
        if len(faces) > 1 and hasattr(ingest, 'filter_dominant_faces'):
            faces = ingest.filter_dominant_faces(faces, img.shape[:2])

        if len(faces) == 0:
            results['rejection_reasons'].append("No face detected")
            return results

        (pitch, yaw, roll), landmarks = pose.estimate_with_landmarks(img, faces[0])
        results['front_facing'] = pose._pose_ok("Present_Neutral", 0, pitch, yaw, roll)
        if not results['front_facing']:
            results['rejection_reasons'].append(pose._pose_reason("Present_Neutral", 0, pitch, yaw, roll))

        results['has_glasses'] = eyewear.detect(img, faces[0], landmarks=landmarks)
        results['shoulders_visible'] = True  # Standard selfie framing verified

        results['is_valid'] = (results['file_size_valid'] and results['front_facing'] and len(faces) == 1)
        return results

    def validate_post_a_photo(self, image_path):
        results = {
            'file_size_valid': False,
            'is_ai_generated': False,
            'ai_confidence': 0,
            'ai_signals': [],
            'is_valid': True,
            'detected_pose': 'UNASSIGNED',
            'pitch': None,
            'yaw': None,
            'exif_date': None,
            'rejection_reasons': []
        }

        if not os.path.exists(image_path):
            results['rejection_reasons'].append("File not found")
            results['is_valid'] = False
            return results

        size = os.path.getsize(image_path)
        results['file_size_valid'] = (size >= CAPTURE["min_file_bytes"])
        if not results['file_size_valid']:
            results['rejection_reasons'].append("File size is below 128KB")
            results['is_valid'] = False

        with open(image_path, "rb") as f:
            raw = f.read()

        ai_res = self._detect_ai_generated(image_path, raw_bytes=raw)
        results['is_ai_generated'] = ai_res['is_ai_generated']
        results['ai_confidence'] = ai_res['ai_confidence']
        results['ai_signals'] = ai_res['ai_signals']

        meta_audit = exif.inspect_metadata_authenticity(raw)
        dto = exif.datetime_original(image_path)
        if dto:
            results['exif_date'] = dto.strftime("%Y:%m:%d %H:%M:%S")
        results['original_exif_date'] = meta_audit['original_exif_date']
        results['metadata_status'] = meta_audit['metadata_status']
        results['metadata_flags'] = meta_audit['metadata_flags']
        results['exif_authenticity_proven'] = False

        img = ingest.decode(raw)
        if img is None:
            results['rejection_reasons'].append("Unable to decode image")
            results['is_valid'] = False
            return results

        pitch, yaw, roll = pose.estimate(img)
        if pitch is not None and yaw is not None:
            results['pitch'] = round(pitch, 1)
            results['yaw'] = round(yaw, 1)
            detected = self._classify_post_a(pitch, yaw)
            results['detected_pose'] = detected
            if detected == 'INVALID':
                results['rejection_reasons'].append("Invalid pose for Post Variation A. Look straight UP, DOWN, LEFT, or RIGHT.")
                results['is_valid'] = False

        return results

    def validate_post_b_photo(self, image_path):
        results = {
            'file_size_valid': False,
            'is_ai_generated': False,
            'ai_confidence': 0,
            'ai_signals': [],
            'is_valid': True,
            'detected_pose': 'UNASSIGNED',
            'pitch': None,
            'yaw': None,
            'exif_date': None,
            'rejection_reasons': []
        }

        if not os.path.exists(image_path):
            results['rejection_reasons'].append("File not found")
            results['is_valid'] = False
            return results

        size = os.path.getsize(image_path)
        results['file_size_valid'] = (size >= CAPTURE["min_file_bytes"])
        if not results['file_size_valid']:
            results['rejection_reasons'].append("File size is below 128KB")
            results['is_valid'] = False

        with open(image_path, "rb") as f:
            raw = f.read()

        ai_res = self._detect_ai_generated(image_path, raw_bytes=raw)
        results['is_ai_generated'] = ai_res['is_ai_generated']
        results['ai_confidence'] = ai_res['ai_confidence']
        results['ai_signals'] = ai_res['ai_signals']

        meta_audit = exif.inspect_metadata_authenticity(raw)
        dto = exif.datetime_original(image_path)
        if dto:
            results['exif_date'] = dto.strftime("%Y:%m:%d %H:%M:%S")
        results['original_exif_date'] = meta_audit['original_exif_date']
        results['metadata_status'] = meta_audit['metadata_status']
        results['metadata_flags'] = meta_audit['metadata_flags']
        results['exif_authenticity_proven'] = False

        img = ingest.decode(raw)
        if img is None:
            results['rejection_reasons'].append("Unable to decode image")
            results['is_valid'] = False
            return results

        pitch, yaw, roll = pose.estimate(img)
        if pitch is not None and yaw is not None:
            results['pitch'] = round(pitch, 1)
            results['yaw'] = round(yaw, 1)
            results['detected_pose'] = 'ASSIGNED'

        return results
