import os
import sqlite3
import numpy as np
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from flask.json.provider import DefaultJSONProvider
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash
try:
    from flask_compress import Compress as FlaskCompress
    _compress_available = True
except ImportError:
    _compress_available = False

from config import Config
from models import db, AdminUser, FaceCacheRevision
from routes import api
from routes_capture import capture_bp
from routes_export import export_bp

# Optimize SQLite performance with WAL mode, memory caching, and pragmas
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA cache_size = -64000")  # 64MB memory page cache
        cursor.execute("PRAGMA temp_store = MEMORY")  # Store temporary tables and sorts in RAM
        cursor.execute("PRAGMA mmap_size = 268435456") # 256MB memory-mapped I/O
        cursor.execute("PRAGMA busy_timeout = 30000") # Wait up to 30s for locks under load
        cursor.execute("PRAGMA threads = 4")          # Parallel execution threads
        cursor.execute("PRAGMA wal_autocheckpoint = 1000") # Maintain compact WAL
        cursor.close()

def ensure_indexes():
    """Ensure database indexes exist for high-speed queries."""
    indexes = [
        "CREATE INDEX IF NOT EXISTS idx_user_created_at_desc ON user(created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_user_is_approved ON user(is_approved)",
        "CREATE INDEX IF NOT EXISTS idx_user_referral_by ON user(referral_by)",
        "CREATE INDEX IF NOT EXISTS idx_user_name ON user(name)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_mobile_no ON user(mobile_no)",
        "CREATE INDEX IF NOT EXISTS idx_user_email ON user(email)",
        "CREATE INDEX IF NOT EXISTS idx_user_approved_created ON user(is_approved, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_photo_user_id ON photo(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_photo_user_type ON photo(user_id, photo_type)",
        "CREATE INDEX IF NOT EXISTS idx_photo_user_type_valid ON photo(user_id, photo_type, is_valid)",
        "CREATE INDEX IF NOT EXISTS idx_photo_user_id_id ON photo(user_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_photo_user_type_id_desc ON photo(user_id, photo_type, id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_photo_type ON photo(photo_type)",
        "CREATE INDEX IF NOT EXISTS idx_photo_is_valid ON photo(is_valid)",
        "CREATE INDEX IF NOT EXISTS idx_photo_uploaded_at ON photo(uploaded_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_example_photo_category ON example_photo(category)",
        "CREATE INDEX IF NOT EXISTS idx_capture_sessions_part_id ON capture_sessions(participant_id)",
        "CREATE INDEX IF NOT EXISTS idx_capture_sessions_created ON capture_sessions(created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_capture_photos_session ON capture_photos(session_id)",
        "CREATE INDEX IF NOT EXISTS idx_capture_photos_stage ON capture_photos(stage)",
        "CREATE INDEX IF NOT EXISTS idx_capture_photos_status ON capture_photos(status)",
        "CREATE INDEX IF NOT EXISTS idx_capture_photos_session_stage_pose ON capture_photos(session_id, stage, pose_number)",
        "CREATE INDEX IF NOT EXISTS idx_admin_user_username ON admin_user(username)",
        "CREATE INDEX IF NOT EXISTS idx_admin_audit_actor_at ON admin_audit(actor_id, at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_ufe_user_type ON user_face_embedding(user_id, photo_type)"
    ]
    with db.engine.connect() as conn:
        for idx_sql in indexes:
            try:
                conn.execute(db.text(idx_sql))
            except Exception:
                pass
        try:
            conn.execute(db.text("ANALYZE"))
            conn.execute(db.text("PRAGMA optimize"))
        except Exception:
            pass
        conn.commit()

class NumpyJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        elif isinstance(obj, np.floating):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, np.bool_):
            return bool(obj)
        return super().default(obj)

def create_app():
    # Configure Flask to serve the React app build folder
    frontend_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'photo-verification-frontend', 'build')
    app = Flask(__name__, static_folder=frontend_folder, static_url_path='/')
    app.json = NumpyJSONProvider(app)
    app.config.from_object(Config)
    
    # Serve React App
    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def serve(path):
        if path != "" and os.path.exists(os.path.join(app.static_folder, path)):
            return send_from_directory(app.static_folder, path)
        else:
            return send_from_directory(app.static_folder, 'index.html')
    
    # Initialize extensions
    db.init_app(app)
    CORS(app, origins=app.config.get('CORS_ORIGINS', '*'))

    if app.config.get('IS_PRODUCTION') and app.config.get('SECRET_KEY') == 'your-secret-key':
        print("[SECURITY WARNING] Running in production with default SECRET_KEY! Set SECRET_KEY in .env.")

    # Gzip / Brotli compress JSON API responses (skips binary types like images/zip)
    if _compress_available:
        app.config['COMPRESS_REGISTER'] = True
        app.config['COMPRESS_MIMETYPES'] = [
            'application/json',
            'text/html',
            'text/plain',
            'text/css',
            'application/javascript',
        ]
        app.config['COMPRESS_MIN_SIZE'] = 500  # only compress payloads > 500 bytes
        FlaskCompress(app)
    
    # Register blueprints
    app.register_blueprint(api, url_prefix='/api')
    app.register_blueprint(capture_bp, url_prefix='/api/capture')
    app.register_blueprint(export_bp, url_prefix='/api/export')
    
    # Error handlers
    @app.errorhandler(413)
    def request_entity_too_large(error):
        return jsonify({'error': 'Uploaded files are too large. Total request exceeds the 128MB limit.'}), 413

    return app

app = create_app()

# Create tables, indexes, and seed data
with app.app_context():
    db.create_all()
    ensure_indexes()

    # Ensure single shared revision row exists for cross-worker face-cache sync
    if not FaceCacheRevision.query.get(1):
        db.session.add(FaceCacheRevision(id=1, revision=1))
        db.session.commit()
    
    # Seed master admin if not exists
    master_admin = AdminUser.query.filter_by(username='master_admin').first()
    if not master_admin:
        hashed_pw = generate_password_hash('FrinksynAdmin123')
        new_master = AdminUser(username='master_admin', name='Master Admin', password_hash=hashed_pw, is_master=True)
        db.session.add(new_master)
        db.session.commit()
        print("Master admin seeded: username='master_admin', password='FrinksynAdmin123'")

if __name__ == '__main__':
    host = os.getenv('HOST', '0.0.0.0' if Config.IS_PRODUCTION else '127.0.0.1')
    port = int(os.getenv('PORT', 5000))
    print(f"Starting backend in {Config.APP_ENV.upper()} mode on http://{host}:{port}")
    app.run(debug=Config.DEBUG, host=host, port=port)
