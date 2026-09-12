import os
from datetime import timedelta

class Config:
    SECRET_KEY = 'your-secret-key'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///photo_verification.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = 'uploads'
    MAX_CONTENT_LENGTH = 128 * 1024 * 1024  # 128MB max payload size
    
    # Image validation settings
    MIN_OLD_PHOTO_SIZE = 128 * 1024  # 128KB
    REQUIRED_PRESENT_PHOTOS = 6
    
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}