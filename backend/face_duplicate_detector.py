import os
import threading
import numpy as np
import cv2


class FaceDuplicateDetector:
    """
    Deep Face Recognition & Cross-User Duplicate Face Detector using
    OpenCV YuNet (detection + 5-landmark alignment) and SFace (128-d L2-normalized embedding).

    Compares each registered user's representative face profile against all other users
    to detect whether the same person's face appears under multiple user IDs.

    Cache synchronization across Gunicorn workers uses a shared database revision counter
    (FaceCacheRevision.revision) committed transactionally on embedding/user/photo changes.
    """

    # Provisional cosine similarity threshold; configurable per calibration dataset
    DEFAULT_SIMILARITY_THRESHOLD = 0.61
    MIN_DET_SCORE = 0.70
    MIN_FACE_BOX_PX = 36
    MAX_IMAGE_DIM = 800

    def __init__(self):
        self._model_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._detector = None
        self._recognizer = None
        self._models_checked = False
        self._models_available = False

        # Process-local cache keyed by (shared DB revision, threshold)
        self._cached_sig = None
        self._cached_matches = {}

    def _ensure_models(self):
        with self._model_lock:
            if self._models_checked:
                return self._models_available
            self._models_checked = True
            base_dir = os.path.dirname(os.path.abspath(__file__))
            yunet_path = os.path.join(base_dir, 'models_cv', 'face_detection_yunet_2023mar.onnx')
            sface_path = os.path.join(base_dir, 'models_cv', 'face_recognition_sface_2021dec.onnx')

            if not (os.path.exists(yunet_path) and os.path.exists(sface_path)):
                self._models_available = False
                return False

            if not (hasattr(cv2, 'FaceDetectorYN') and hasattr(cv2, 'FaceRecognizerSF')):
                self._models_available = False
                return False

            try:
                self._detector = cv2.FaceDetectorYN.create(
                    yunet_path, "", (320, 320), self.MIN_DET_SCORE, 0.3, 5000
                )
                self._recognizer = cv2.FaceRecognizerSF.create(sface_path, "")
                self._models_available = True
            except Exception as e:
                print(f"FaceDuplicateDetector model init error: {e}")
                self._models_available = False
            return self._models_available

    @staticmethod
    def _resolve_path(filepath):
        if not filepath:
            return None
        if os.path.exists(filepath):
            return filepath
        base_dir = os.path.dirname(os.path.abspath(__file__))
        cand = os.path.join(base_dir, filepath)
        if os.path.exists(cand):
            return cand
        return None

    def extract_embedding(self, filepath):
        """
        Extract 128-d float32 L2-normalized SFace face embedding bytes for the dominant face,
        enforcing minimum detection score and bounding box size quality gates.
        Returns (emb_bytes, face_count, det_score) or (None, face_count, det_score).
        """
        if not self._ensure_models():
            return None, 0, 0.0

        resolved = self._resolve_path(filepath)
        if not resolved:
            return None, 0, 0.0

        try:
            img = cv2.imread(resolved)
            if img is None:
                return None, 0, 0.0

            h, w = img.shape[:2]
            if max(h, w) > self.MAX_IMAGE_DIM:
                scale = self.MAX_IMAGE_DIM / max(h, w)
                img = cv2.resize(
                    img,
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    interpolation=cv2.INTER_AREA
                )
                h, w = img.shape[:2]

            with self._model_lock:
                self._detector.setInputSize((w, h))
                _, faces = self._detector.detect(img)
                if faces is None or len(faces) == 0:
                    return None, 0, 0.0

                face_count = len(faces)
                # Prefer high-confidence, large faces
                best_face = max(
                    faces,
                    key=lambda f: (float(f[2]) * float(f[3])) * (float(f[14]) if len(f) > 14 else 1.0)
                )
                bw, bh = float(best_face[2]), float(best_face[3])
                det_score = float(best_face[14]) if len(best_face) > 14 else 0.0
                if det_score < self.MIN_DET_SCORE or min(bw, bh) < self.MIN_FACE_BOX_PX:
                    return None, face_count, det_score

                aligned = self._recognizer.alignCrop(img, best_face)
                feat = self._recognizer.feature(aligned).flatten().astype(np.float32)

            norm = float(np.linalg.norm(feat))
            if norm <= 1e-8:
                return None, face_count, det_score
            feat = feat / norm
            return feat.tobytes(), face_count, det_score
        except Exception:
            return None, 0, 0.0

    @staticmethod
    def _ensure_revision_row(db_session, rev_model):
        row = db_session.get(rev_model, 1)
        if row is None:
            row = rev_model(id=1, revision=1)
            db_session.add(row)
            db_session.flush()
        return row

    def get_revision(self, db_session, rev_model):
        try:
            row = db_session.get(rev_model, 1)
            return int(row.revision) if row else 0
        except Exception:
            return 0

    def bump_revision(self, db_session, rev_model):
        """
        Increment the shared DB cache revision counter inside the active transaction
        so all Gunicorn workers detect inserts, updates, deletes, and name changes.
        """
        try:
            row = self._ensure_revision_row(db_session, rev_model)
            row.revision = int(row.revision or 0) + 1
            self.invalidate_cache()
        except Exception:
            self.invalidate_cache()

    def invalidate_cache(self):
        with self._cache_lock:
            self._cached_sig = None

    def upsert_photo_embedding(self, db_session, emb_model, rev_model, photo_id, user_id, photo_type, filepath):
        """
        Compute and persist up to 3 face embeddings per photo_type for this user,
        and transactionally increment FaceCacheRevision.
        """
        try:
            if photo_type not in ('present', 'post_a', 'post_b', 'old'):
                return False

            limit = 3
            existing = emb_model.query.filter_by(photo_id=photo_id).first()
            if not existing:
                count_for_type = emb_model.query.filter_by(user_id=user_id, photo_type=photo_type).count()
                if count_for_type >= limit:
                    return False

            emb_bytes, face_count, det_score = self.extract_embedding(filepath)
            if not emb_bytes:
                if existing:
                    db_session.delete(existing)
                    self.bump_revision(db_session, rev_model)
                    db_session.commit()
                return False

            if existing:
                existing.embedding = emb_bytes
                existing.face_count = face_count
                existing.det_score = det_score
                existing.photo_type = photo_type
                existing.user_id = user_id
            else:
                rec = emb_model(
                    user_id=user_id,
                    photo_id=photo_id,
                    photo_type=photo_type,
                    embedding=emb_bytes,
                    face_count=face_count,
                    det_score=det_score,
                )
                db_session.add(rec)

            self.bump_revision(db_session, rev_model)
            db_session.commit()
            return True
        except Exception:
            try:
                db_session.rollback()
            except Exception:
                pass
            return False

    @staticmethod
    def _average_consistent_embeddings(vecs):
        """
        Filter out outlier embeddings (e.g. a background face or mis-framed frame)
        before averaging and L2-normalizing the user's representative vector.
        """
        if not vecs:
            return None
        selected = vecs[:3]
        if len(selected) >= 2:
            anchor = selected[0]
            consistent = [v for v in selected if float(np.dot(anchor, v)) >= 0.45]
            if not consistent:
                consistent = [anchor]
        else:
            consistent = selected

        mean_vec = np.mean(consistent, axis=0).astype(np.float32)
        norm = float(np.linalg.norm(mean_vec))
        if norm <= 1e-8:
            return None
        return mean_vec / norm

    def get_all_user_face_matches(self, db_session, emb_model, user_model, rev_model, threshold=None):
        """
        Compare every user's representative face profile against all other users in the database.
        Uses shared FaceCacheRevision.revision so all Gunicorn workers stay synchronized.
        Returns: {user_id: [{'user_id': other_id, 'name': other_name, 'similarity': float, 'similarity_pct': int}, ...]}
        """
        if threshold is None:
            threshold = self.DEFAULT_SIMILARITY_THRESHOLD

        rev = self.get_revision(db_session, rev_model)
        sig = (rev, float(threshold))

        with self._cache_lock:
            if rev > 0 and self._cached_sig == sig:
                return self._cached_matches

        users_rows = db_session.query(user_model.id, user_model.name).all()
        user_names = {int(uid): (uname or f"User #{uid}") for uid, uname in users_rows}

        emb_rows = db_session.query(
            emb_model.user_id,
            emb_model.photo_type,
            emb_model.embedding,
            emb_model.face_count,
            emb_model.det_score
        ).order_by(emb_model.det_score.desc()).all()

        if not emb_rows:
            return {}

        # Priority selection:
        # 1. present (live selfies) -> 2. post_a/post_b -> 3. solo old -> 4. multi-face old
        by_user = {}
        for uid, ptype, emb_blob, face_count, det_score in emb_rows:
            uid = int(uid)
            if uid not in user_names or not emb_blob or len(emb_blob) != 512:
                continue
            vec = np.frombuffer(emb_blob, dtype=np.float32)
            if vec.shape[0] != 128:
                continue
            bucket = by_user.setdefault(uid, {'present': [], 'pose': [], 'old_solo': [], 'old_multi': []})
            if ptype == 'present':
                bucket['present'].append(vec)
            elif ptype in ('post_a', 'post_b'):
                bucket['pose'].append(vec)
            elif ptype == 'old':
                if (face_count or 1) == 1:
                    bucket['old_solo'].append(vec)
                else:
                    bucket['old_multi'].append(vec)

        user_ids = []
        profile_vecs = []

        for uid, bucket in by_user.items():
            chosen = (
                bucket['present']
                or bucket['pose']
                or bucket['old_solo']
                or bucket['old_multi']
            )
            mean_vec = self._average_consistent_embeddings(chosen)
            if mean_vec is None:
                continue
            user_ids.append(uid)
            profile_vecs.append(mean_vec)

        matches_by_user = {}
        if len(user_ids) >= 2:
            mat = np.vstack(profile_vecs)  # (U, 128)
            sim_mat = mat @ mat.T          # (U, U) cosine similarity
            np.fill_diagonal(sim_mat, -1.0)

            rows_idx, cols_idx = np.where(sim_mat >= float(threshold))
            temp_matches = {}
            for i, j in zip(rows_idx.tolist(), cols_idx.tolist()):
                u1 = user_ids[i]
                u2 = user_ids[j]
                if u1 == u2:
                    continue
                score = float(sim_mat[i, j])
                temp_matches.setdefault(u1, []).append({
                    'user_id': u2,
                    'name': user_names.get(u2, f"User #{u2}"),
                    'similarity': round(score, 4),
                    'similarity_pct': min(100, max(0, int(round(score * 100))))
                })

            for uid, mlist in temp_matches.items():
                mlist.sort(key=lambda x: x['similarity'], reverse=True)
                matches_by_user[uid] = mlist

        with self._cache_lock:
            self._cached_sig = sig
            self._cached_matches = matches_by_user

        return matches_by_user


face_duplicate_detector = FaceDuplicateDetector()
