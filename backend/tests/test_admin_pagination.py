from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import numpy as np

from app import app
from models import AdminUser, Photo, User, db


def _make_tok(admin):
    return jwt.encode(
        {
            "admin_id": admin.id,
            "is_master": admin.is_master,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        app.config["SECRET_KEY"],
        algorithm="HS256",
    )


def test_admin_users_pagination_search_and_rbac():
    created_user_ids = []
    created_admin_ids = []

    try:
        with app.app_context():
            norm_adm = AdminUser(
                username="pag_test_norm",
                password_hash="x",
                is_master=False,
                role="admin",
            )
            view_adm = AdminUser(
                username="pag_test_view",
                password_hash="x",
                is_master=False,
                role="viewer",
            )
            db.session.add_all([norm_adm, view_adm])
            db.session.flush()
            created_admin_ids.extend([norm_adm.id, view_adm.id])

            base_time = datetime(2099, 1, 1, 12, 0, 0)
            specs = [
                ("PagAlpha One", "alpha_secret_pag@example.com", "9100000001", "REF_PAG_X", True, 0),
                ("PagBeta Two", "beta_secret_pag@example.com", "9100000002", "REF_PAG_X", False, 1),
                ("PagGamma Three", "gamma_secret_pag@example.com", "9100000003", "REF_PAG_Y", True, 2),
                ("PagDelta Four", "delta_secret_pag@example.com", "9100000004", "REF_PAG_X", True, 3),
            ]
            users = []
            for name, email, mobile, ref, approved, offset_min in specs:
                u = User(
                    name=name,
                    email=email,
                    mobile_no=mobile,
                    dob=datetime(1994, 5, 10).date(),
                    android_version="Android 14",
                    referral_by=ref,
                    is_approved=approved,
                    created_at=base_time + timedelta(minutes=offset_min),
                )
                db.session.add(u)
                users.append(u)
            db.session.flush()
            created_user_ids.extend([u.id for u in users])

            p = Photo(
                user_id=users[0].id,
                photo_type="old",
                file_path="pag_dummy.jpg",
                file_size=150000,
                is_valid=True,
            )
            db.session.add(p)
            db.session.commit()

            tok_norm = _make_tok(norm_adm)
            tok_view = _make_tok(view_adm)
            u_target = users[1]  # PagBeta Two

            fake_face_map = {
                users[0].id: [
                    {"user_id": users[2].id, "name": users[2].name, "similarity": 0.88, "similarity_pct": 88}
                ],
                users[2].id: [
                    {"user_id": users[0].id, "name": users[0].name, "similarity": 0.88, "similarity_pct": 88}
                ],
            }

            app.config["TESTING"] = True
            with app.test_client() as client, patch(
                "routes.face_duplicate_detector.get_all_user_face_matches",
                return_value=fake_face_map,
            ):
                # 1. Paginated filter by unique referral -> 3 matching items, 2 pages of per_page=2
                r1 = client.get(
                    "/api/admin/users?page=1&per_page=2&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r1.status_code == 200
                d1 = r1.json
                assert d1["pagination"] == {
                    "page": 1,
                    "per_page": 2,
                    "total_items": 3,
                    "total_pages": 2,
                    "has_prev": False,
                    "has_next": True,
                }
                assert [u["name"] for u in d1["users"]] == ["PagDelta Four", "PagBeta Two"]

                # Page 2 returns remaining item
                r2 = client.get(
                    "/api/admin/users?page=2&per_page=2&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r2.status_code == 200
                assert r2.json["pagination"]["has_prev"] is True
                assert r2.json["pagination"]["has_next"] is False
                assert [u["name"] for u in r2.json["users"]] == ["PagAlpha One"]

                # 2. Clamping: out-of-range page=99 clamps cleanly to last page (2)
                r_clamp = client.get(
                    "/api/admin/users?page=99&per_page=2&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_clamp.status_code == 200
                assert r_clamp.json["pagination"]["page"] == 2
                assert [u["name"] for u in r_clamp.json["users"]] == ["PagAlpha One"]

                # 3. Combined referral + approved status filter
                r_status = client.get(
                    "/api/admin/users?page=1&per_page=10&referral=REF_PAG_X&status=approved",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_status.status_code == 200
                assert r_status.json["pagination"]["total_items"] == 2
                assert all(u["is_approved"] for u in r_status.json["users"])

                # 4. Search by '#ID' works accurately
                r_id = client.get(
                    f"/api/admin/users?page=1&per_page=10&search=%23{u_target.id}",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_id.status_code == 200
                assert any(u["id"] == u_target.id for u in r_id.json["users"])

                # 5. Duplicate faces filter for Normal admin returns only flagged users
                r_dups = client.get(
                    "/api/admin/users?page=1&per_page=10&status=duplicate_faces&referral=REF_PAG_",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_dups.status_code == 200
                assert r_dups.json["pagination"]["total_items"] == 2
                assert {u["id"] for u in r_dups.json["users"]} == {users[0].id, users[2].id}

                # 6. Viewer RBAC: cannot enumerate emails via search & never sees duplicate_faces
                r_view_email = client.get(
                    "/api/admin/users?page=1&per_page=10&search=alpha_secret_pag",
                    headers={"Authorization": f"Bearer {tok_view}"},
                )
                assert r_view_email.status_code == 200
                assert r_view_email.json["pagination"]["total_items"] == 0

                r_view_dups = client.get(
                    "/api/admin/users?page=1&per_page=10&status=duplicate_faces&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_view}"},
                )
                assert r_view_dups.status_code == 200
                assert r_view_dups.json["pagination"]["total_items"] == 3
                assert all("duplicate_faces" not in u for u in r_view_dups.json["users"])

                # 7. Backward compatibility without page/per_page omits pagination block
                r_compat = client.get(
                    "/api/admin/users?referral=REF_PAG_Y",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_compat.status_code == 200
                assert "pagination" not in r_compat.json
                assert [u["name"] for u in r_compat.json["users"]] == ["PagGamma Three"]

                # 8. Max per_page range supports up to 5000 and clamps larger values to 5000
                r_5000 = client.get(
                    "/api/admin/users?page=1&per_page=5000&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_5000.status_code == 200
                assert r_5000.json["pagination"]["per_page"] == 5000

                r_over = client.get(
                    "/api/admin/users?page=1&per_page=99999&referral=REF_PAG_X",
                    headers={"Authorization": f"Bearer {tok_norm}"},
                )
                assert r_over.status_code == 200
                assert r_over.json["pagination"]["per_page"] == 5000
    finally:
        with app.app_context():
            db.session.rollback()
            for uid in created_user_ids:
                u = db.session.get(User, uid)
                if u:
                    db.session.delete(u)
            for aid in created_admin_ids:
                a = db.session.get(AdminUser, aid)
                if a:
                    db.session.delete(a)
            db.session.commit()
