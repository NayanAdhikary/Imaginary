from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import json

db = SQLAlchemy()

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    mobile_no = db.Column(db.String(15), unique=True, nullable=False)
    dob = db.Column(db.Date, nullable=False)
    android_version = db.Column(db.String(50), nullable=False)
    country = db.Column(db.String(50), nullable=True, default="IN")
    gender = db.Column(db.String(20), nullable=True, default="MALE")
    ethnicity = db.Column(db.String(50), nullable=True, default="south_asian")
    referral_by = db.Column(db.String(100), nullable=True)
    is_approved = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    photos = db.relationship('Photo', backref='user', lazy=True)
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'email': self.email,
            'mobile_no': self.mobile_no,
            'dob': self.dob.isoformat(),
            'android_version': self.android_version,
            'country': self.country,
            'gender': self.gender,
            'ethnicity': self.ethnicity,
            'referral_by': self.referral_by,
            'is_approved': self.is_approved,
            'created_at': self.created_at.isoformat()
        }

class Photo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    photo_type = db.Column(db.String(20), nullable=False)  # 'old' or 'present'
    file_path = db.Column(db.String(500), nullable=False)
    custom_filename = db.Column(db.String(255), nullable=True)
    file_size = db.Column(db.Integer, nullable=False)
    validation_results = db.Column(db.Text)  # JSON string
    is_valid = db.Column(db.Boolean, default=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def set_validation_results(self, results):
        self.validation_results = json.dumps(results)
    
    def get_validation_results(self):
        if self.validation_results:
            return json.loads(self.validation_results)
        return {}

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'photo_type': self.photo_type,
            'file_path': self.file_path,
            'custom_filename': self.custom_filename,
            'file_size': self.file_size,
            'is_valid': self.is_valid,
            'validation_results': self.get_validation_results(),
            'uploaded_at': self.uploaded_at.isoformat()
        }

class AdminUser(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_master = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'name': self.name,
            'is_master': self.is_master,
            'created_at': self.created_at.isoformat()
        }

class ExamplePhoto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False) # e.g. 'Male', 'Female'
    file_path = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'category': self.category,
            'file_path': self.file_path,
            'created_at': self.created_at.isoformat()
        }