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

def create_app():
    app = Flask(__name__)
    app.json = NumpyJSONProvider(app)
    app.config.from_object(Config)
    
    # Initialize extensions
    db.init_app(app)
    CORS(app)
    
    # Register blueprints
    app.register_blueprint(api, url_prefix='/api')
    
    # Error handlers
    @app.errorhandler(413)
    def request_entity_too_large(error):
        return jsonify({'error': 'Uploaded files are too large. Total request exceeds the 128MB limit.'}), 413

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
    
    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, host='0.0.0.0', port=5000)