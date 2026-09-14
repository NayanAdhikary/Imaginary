from flask import Flask, jsonify
from flask_cors import CORS
from flask.json.provider import DefaultJSONProvider
import numpy as np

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
from models import db, AdminUser
from routes import api
from werkzeug.security import generate_password_hash
from config import Config

import os
from flask import Flask, jsonify, send_from_directory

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
    CORS(app)
    
    # Register blueprints
    app.register_blueprint(api, url_prefix='/api')
    
    # Error handlers
    @app.errorhandler(413)
    def request_entity_too_large(error):
        return jsonify({'error': 'Uploaded files are too large. Total request exceeds the 128MB limit.'}), 413

    return app

app = create_app()

# Create tables and seed data
with app.app_context():
    db.create_all()
    
    # Seed master admin if not exists
    master_admin = AdminUser.query.filter_by(username='master_admin').first()
    if not master_admin:
        hashed_pw = generate_password_hash('master123')
        new_master = AdminUser(username='master_admin', name='Master Admin', password_hash=hashed_pw, is_master=True)
        db.session.add(new_master)
        db.session.commit()
        print("Master admin seeded: username='master_admin', password='master123'")

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)