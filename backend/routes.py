from flask import Blueprint, request, jsonify, current_app, send_file
from werkzeug.utils import secure_filename
from models import db, User, Photo, AdminUser, ExamplePhoto
from image_processing import ImageProcessor
import os
import io
import json
import zipfile
from datetime import datetime, timedelta
import jwt
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
import fitz  # PyMuPDF

api = Blueprint('api', __name__)
image_processor = ImageProcessor()

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

@api.route('/example-photos', methods=['GET'])
def get_example_photos():
    photos = ExamplePhoto.query.all()
    return jsonify({'photos': [p.to_dict() for p in photos]}), 200

@api.route('/example-photos', methods=['POST'])
def upload_example_photo():
    if 'photo' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    if 'category' not in request.form:
        return jsonify({'error': 'No category provided'}), 400
        
    file = request.files['photo']
    category = request.form['category']
    
    if not file or file.filename == '':
        return jsonify({'error': 'Empty file provided'}), 400
        
    if not allowed_file(file.filename):
        return jsonify({'error': 'Invalid file type'}), 400
        
    filename = secure_filename(f"example_{category}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{file.filename}")
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    
    new_photo = ExamplePhoto(category=category, file_path=filepath)
    db.session.add(new_photo)
    db.session.commit()
    
    return jsonify({'message': 'Example photo uploaded', 'photo': new_photo.to_dict()}), 201

@api.route('/example-photos/<int:photo_id>', methods=['DELETE'])
def delete_example_photo(photo_id):
    photo = ExamplePhoto.query.get(photo_id)
    if not photo:
        return jsonify({'error': 'Not found'}), 404
    if os.path.exists(photo.file_path):
        os.remove(photo.file_path)
    db.session.delete(photo)
    db.session.commit()
    return jsonify({'message': 'Deleted successfully'}), 200

@api.route('/example-photos/<int:photo_id>/file', methods=['GET'])
def get_example_photo_file(photo_id):
    photo = ExamplePhoto.query.get(photo_id)
    if not photo or not os.path.exists(photo.file_path):
        return jsonify({'error': 'Photo not found'}), 404
    return send_file(os.path.abspath(photo.file_path))

@api.route('/register', methods=['POST'])
def register_user():
    try:
        data = request.get_json(force=True, silent=True) or {}
        
        # Validate required fields
        required_fields = ['name', 'email', 'mobile_no', 'dob', 'android_version']
        if not all(field in data for field in required_fields):
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Check if user already exists
        existing_user = User.query.filter_by(email=data['email']).first()
        if existing_user:
            return jsonify({'error': 'User with this email already exists'}), 400
            
        existing_mobile = User.query.filter_by(mobile_no=data['mobile_no']).first()
        if existing_mobile:
            return jsonify({'error': 'User with this mobile number already exists'}), 400
        
        # Create new user
        user = User(
            name=data['name'],
            email=data['email'],
            mobile_no=data['mobile_no'],
            dob=datetime.strptime(data['dob'], '%Y-%m-%d').date(),
            android_version=data['android_version'],
            country=data.get('country', 'IN'),
            gender=data.get('gender', 'MALE'),
            ethnicity=data.get('ethnicity', 'south_asian'),
            referral_by=data.get('referral_by', '')
        )
        
        db.session.add(user)
        db.session.commit()
        
        return jsonify({
            'message': 'User registered successfully',
            'user_id': user.id,
            'name': user.name
        }), 201
        
    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        if 'UNIQUE constraint failed' in error_msg:
            if 'email' in error_msg:
                return jsonify({'error': 'This email is already registered.'}), 400
            if 'mobile_no' in error_msg:
                return jsonify({'error': 'This mobile number is already registered.'}), 400
            return jsonify({'error': 'A user with these details already exists.'}), 400
        return jsonify({'error': 'An internal error occurred during registration.'}), 500

@api.route('/login', methods=['POST'])
def login_user():
    try:
        data = request.get_json(force=True, silent=True) or {}
        
        required_fields = ['name', 'mobile_no', 'dob']
        if not all(field in data for field in required_fields):
            return jsonify({'error': 'Missing required fields'}), 400

        user = User.query.filter_by(mobile_no=data['mobile_no']).first()
        if not user:
            return jsonify({'error': 'Invalid mobile number or no account exists'}), 404

        # Validate name (case insensitive) and DOB
        db_dob_str = user.dob.strftime('%Y-%m-%d')
        if user.name.lower().strip() != data['name'].lower().strip() or db_dob_str != data['dob']:
            return jsonify({'error': 'Invalid login details provided. Please check your Name and DOB.'}), 401

        return jsonify({
            'message': 'Login successful',
            'user_id': user.id,
            'name': user.name
        }), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/user/<int:user_id>/profile', methods=['PUT'])
def update_user_profile(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404

        data = request.json
        if 'name' in data: user.name = data['name']
        if 'email' in data: user.email = data['email']
        if 'mobile_no' in data: user.mobile_no = data['mobile_no']
        if 'dob' in data: 
            user.dob = datetime.strptime(data['dob'], '%Y-%m-%d').date()
        if 'android_version' in data: user.android_version = data['android_version']
        if 'country' in data: user.country = data['country']
        if 'gender' in data: user.gender = data['gender']
        if 'ethnicity' in data: user.ethnicity = data['ethnicity']
        if 'referral_by' in data: user.referral_by = data['referral_by']

        db.session.commit()
        return jsonify({'message': 'Profile updated successfully', 'user': user.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        if 'UNIQUE constraint failed' in error_msg:
            return jsonify({'error': 'Email or mobile number already in use.'}), 400
        return jsonify({'error': str(e)}), 500

@api.route('/photos/<int:photo_id>/file', methods=['GET'])
def get_photo_file(photo_id):
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({'error': 'Photo not found'}), 404
        
        file_path = photo.file_path
        if not os.path.exists(file_path):
            norm = file_path.replace('\\', '/')
            candidates = [
                os.path.join(current_app.root_path, file_path),
                os.path.join(current_app.root_path, norm),
                os.path.join(current_app.root_path, '..', file_path),
                os.path.join(current_app.root_path, 'uploads', os.path.basename(file_path)),
                os.path.join(current_app.root_path, 'uploads', 'old_photos', os.path.basename(file_path)),
                os.path.join(current_app.root_path, 'uploads', 'present_photos', os.path.basename(file_path))
            ]
            for cand in candidates:
                if os.path.exists(cand):
                    file_path = cand
                    break

        if not os.path.exists(file_path):
            return jsonify({'error': f'Photo file not found on disk: {photo.file_path}'}), 404

        return send_file(os.path.abspath(file_path))
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/photos/<int:photo_id>/replace', methods=['PUT'])
def replace_photo(photo_id):
    """Replace a rejected photo with a new file and re-validate it."""
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({'error': 'Photo not found'}), 404

        if 'photo' not in request.files:
            return jsonify({'error': 'No replacement file provided'}), 400

        file = request.files['photo']
        if not file or file.filename == '':
            return jsonify({'error': 'Empty file provided'}), 400

        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type'}), 400

        # Delete old file from disk
        if os.path.exists(photo.file_path):
            try:
                os.remove(photo.file_path)
            except Exception:
                pass

        # Save new file in same directory as the original
        upload_dir = os.path.dirname(photo.file_path)
        os.makedirs(upload_dir, exist_ok=True)

        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
        filename = f"{timestamp}replaced_{filename}"
        new_filepath = os.path.join(upload_dir, filename)
        file.save(new_filepath)

        # Re-validate based on photo type
        if photo.photo_type == 'old':
            validation = image_processor.validate_old_photo(new_filepath)
        elif photo.photo_type == 'present':
            # For present photos, compare against other present photos of same user
            other_photos = Photo.query.filter(
                Photo.user_id == photo.user_id,
                Photo.photo_type == 'present',
                Photo.id != photo_id
            ).all()
            existing_paths = [p.file_path for p in other_photos]
            validation = image_processor.validate_present_photo(new_filepath, existing_paths)
        else:
            # Post VariationA (optional, no validation)
            validation = {'is_valid': True, 'rejection_reasons': []}

        # Update the DB record
        photo.file_path = new_filepath
        photo.file_size = os.path.getsize(new_filepath)
        photo.is_valid = validation['is_valid']
        photo.set_validation_results(validation)

        db.session.commit()

        return jsonify({
            'message': 'Photo replaced successfully',
            'photo_id': photo.id,
            'is_valid': photo.is_valid,
            'validation_results': photo.get_validation_results()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/photos/<int:photo_id>', methods=['DELETE'])
def delete_photo(photo_id):
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({'error': 'Photo not found'}), 404
            
        filepath = photo.file_path
        if os.path.exists(filepath):
            os.remove(filepath)
            
        db.session.delete(photo)
        db.session.commit()
        
        return jsonify({'message': 'Photo deleted successfully'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/photos/<int:photo_id>/override-pose', methods=['POST'])
def override_photo_pose(photo_id):
    try:
        data = request.json
        pose = data.get('pose')
        if not pose or pose not in ['UP', 'LEFT', 'DOWN', 'RIGHT', 'UP-LEFT', 'UP-RIGHT', 'DOWN-LEFT', 'DOWN-RIGHT']:
            return jsonify({'error': 'Invalid pose provided.'}), 400

        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({'error': 'Photo not found'}), 404

        photo.is_valid = True
        
        validation = photo.get_validation_results()
        if not validation:
            validation = {}
        validation['is_valid'] = True
        validation['detected_pose'] = pose
        
        photo.set_validation_results(validation)
        db.session.commit()
        
        return jsonify({'message': 'Photo pose manually overridden successfully.'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/upload/old-photo', methods=['POST'])
@api.route('/upload/old-photos', methods=['POST'])
def upload_old_photo():
    try:
        files = []
        if 'photos' in request.files:
            files = request.files.getlist('photos')
        elif 'photo' in request.files:
            files = request.files.getlist('photo')
            
        if not files or len(files) == 0:
            return jsonify({'error': 'No photo files provided'}), 400
        
        user_id = request.form.get('user_id')
        if not user_id:
            return jsonify({'error': 'User ID required'}), 400
        
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        upload_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'old_photos')
        os.makedirs(upload_dir, exist_ok=True)
        
        existing_old_photos_count = Photo.query.filter_by(user_id=user_id, photo_type='old').count()
        
        uploaded_photos = []
        validation_results = []
        
        for i, file in enumerate(files):
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
                filename = f"{timestamp}old_{i+1}_{filename}"
                
                filepath = os.path.join(upload_dir, filename)
                file.save(filepath)
                
                # Validate the photo
                validation = image_processor.validate_old_photo(filepath)
                
                # Save photo record
                custom_name = f"historic_{existing_old_photos_count + i + 1}.jpg"
                photo = Photo(
                    user_id=user_id,
                    photo_type='old',
                    file_path=filepath,
                    custom_filename=custom_name,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation['is_valid']
                )
                photo.set_validation_results(validation)
                
                db.session.add(photo)
                db.session.flush() # Flush to get photo.id
                
                photo_item = {
                    'id': photo.id,
                    'file_path': filepath,
                    'url': f'/photos/{photo.id}/file',
                    'validation_results': validation,
                    'is_valid': validation['is_valid']
                }
                uploaded_photos.append(photo_item)
                validation_results.append(validation)
            else:
                return jsonify({'error': f'Invalid file type for photo: {file.filename}'}), 400
        
        db.session.commit()
        
        has_valid_photo = any(r['is_valid'] for r in validation_results)
        
        return jsonify({
            'message': f'{len(uploaded_photos)} old photo(s) uploaded and validated',
            'uploaded_count': len(uploaded_photos),
            'has_valid_photo': has_valid_photo,
            'validation_results': validation_results if len(validation_results) > 1 else validation_results[0],
            'all_validations': validation_results,
            'photos': uploaded_photos
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/upload/present-photos', methods=['POST'])
def upload_present_photos():
    try:
        files = []
        if 'photos' in request.files:
            files = request.files.getlist('photos')
        elif 'photo' in request.files:
            files = request.files.getlist('photo')
            
        if not files or len(files) == 0:
            return jsonify({'error': 'No photo files provided'}), 400
        
        user_id = request.form.get('user_id')
        if not user_id:
            return jsonify({'error': 'User ID required'}), 400
        
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Create upload directory if it doesn't exist
        upload_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'present_photos')
        os.makedirs(upload_dir, exist_ok=True)
        
        uploaded_photos = []
        validation_results = []
        
        # Get existing present photos for background comparison
        existing_photos = Photo.query.filter_by(
            user_id=user_id, 
            photo_type='present'
        ).all()
        existing_paths = [photo.file_path for photo in existing_photos]
        
        for i, file in enumerate(files):
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
                filename = f"{timestamp}present_{len(existing_photos)+i+1}_{filename}"
                
                filepath = os.path.join(upload_dir, filename)
                file.save(filepath)
                
                # Validate the photo
                current_validation = image_processor.validate_present_photo(
                    filepath, 
                    existing_paths + [photo['file_path'] for photo in uploaded_photos]
                )
                
                # Save photo record
                photo = Photo(
                    user_id=user_id,
                    photo_type='present',
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=current_validation['is_valid']
                )
                photo.set_validation_results(current_validation)
                
                db.session.add(photo)
                db.session.flush() # Flush to get photo.id
                
                photo_item = {
                    'id': photo.id,
                    'file_path': filepath,
                    'url': f'/photos/{photo.id}/file',
                    'validation_results': current_validation,
                    'is_valid': current_validation['is_valid']
                }
                uploaded_photos.append(photo_item)
                validation_results.append(current_validation)
            else:
                return jsonify({'error': f'Invalid file type for photo {file.filename}'}), 400
        
        db.session.commit()
        
        # Check overall status for user
        all_user_present_photos = Photo.query.filter_by(user_id=user_id, photo_type='present').all()
        total_present_count = len(all_user_present_photos)
        valid_present_count = len([p for p in all_user_present_photos if p.is_valid])
        
        all_valid = total_present_count >= 6 and valid_present_count >= 6
        
        return jsonify({
            'message': f'{len(uploaded_photos)} present photo(s) uploaded and validated',
            'uploaded_count': len(uploaded_photos),
            'total_present_count': total_present_count,
            'valid_present_count': valid_present_count,
            'all_valid': all_valid,
            'validation_results': validation_results,
            'photos': uploaded_photos
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/upload/post-a-photos', methods=['POST'])
def upload_post_a_photos():
    try:
        user_id = request.form.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id is required'}), 400
            
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        if 'photos' not in request.files:
            return jsonify({'error': 'No photos provided'}), 400
            
        files = request.files.getlist('photos')
        if not files or files[0].filename == '':
            return jsonify({'error': 'Empty files provided'}), 400
            
        upload_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], str(user_id), 'post_a')
        os.makedirs(upload_dir, exist_ok=True)
        
        uploaded_photos = []
        for file in files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
                filepath = os.path.join(upload_dir, f"{timestamp}{filename}")
                file.save(filepath)
                
                # Validation checks EXIF date but skips strict face angle checks
                validation = image_processor.validate_post_a_photo(filepath)
                
                photo = Photo(
                    user_id=user_id,
                    photo_type='post_a',
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation['is_valid']
                )
                photo.set_validation_results(validation)
                db.session.add(photo)
                db.session.flush()
                
                uploaded_photos.append({
                    'id': photo.id,
                    'file_path': filepath,
                    'url': f'/photos/{photo.id}/file',
                    'is_valid': validation['is_valid'],
                    'validation_results': validation
                })
        
        db.session.commit()
        
        return jsonify({
            'message': f'{len(uploaded_photos)} post VariationA photo(s) uploaded',
            'uploaded_count': len(uploaded_photos),
            'photos': uploaded_photos
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/upload/post-b-photos', methods=['POST'])
def upload_post_b_photos():
    try:
        user_id = request.form.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id is required'}), 400
            
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        if 'photos' not in request.files:
            return jsonify({'error': 'No photos provided'}), 400
            
        files = request.files.getlist('photos')
        if not files or files[0].filename == '':
            return jsonify({'error': 'Empty files provided'}), 400
            
        upload_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], str(user_id), 'post_b')
        os.makedirs(upload_dir, exist_ok=True)
        
        uploaded_photos = []
        for file in files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
                filepath = os.path.join(upload_dir, f"{timestamp}{filename}")
                file.save(filepath)
                
                # Validation checks EXIF date but skips strict face angle checks
                validation = image_processor.validate_post_b_photo(filepath)
                
                photo = Photo(
                    user_id=user_id,
                    photo_type='post_b',
                    file_path=filepath,
                    file_size=os.path.getsize(filepath),
                    is_valid=validation['is_valid']
                )
                photo.set_validation_results(validation)
                db.session.add(photo)
                db.session.flush()
                
                uploaded_photos.append({
                    'id': photo.id,
                    'file_path': filepath,
                    'url': f'/photos/{photo.id}/file',
                    'is_valid': validation['is_valid'],
                    'validation_results': validation
                })
        
        db.session.commit()
        
        return jsonify({
            'message': f'{len(uploaded_photos)} post VariationB photo(s) uploaded',
            'uploaded_count': len(uploaded_photos),
            'photos': uploaded_photos
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/user/<int:user_id>/status', methods=['GET'])
def get_user_status(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Get photo statistics
        old_photos = Photo.query.filter_by(user_id=user_id, photo_type='old').all()
        present_photos = Photo.query.filter_by(user_id=user_id, photo_type='present').all()
        
        old_photo_valid = any(photo.is_valid for photo in old_photos)
        
        present_photos_count = len(present_photos)
        
        # New logic: Count how many present photos do NOT have glasses
        # The JSON validation_results might have 'has_glasses': True/False
        photos_without_glasses = 0
        for p in present_photos:
            res = p.get_validation_results()
            if not res.get('has_glasses', False):
                photos_without_glasses += 1
                
        # We consider present photos section valid if we have 6 photos AND all are valid AND at least 3 don't have glasses
        all_individual_valid = all(p.is_valid for p in present_photos)
        present_photos_valid_aggregate = present_photos_count >= 6 and photos_without_glasses >= 3 and all_individual_valid
        
        return jsonify({
            'user': user.to_dict(),
            'old_photo_status': {
                'uploaded': len(old_photos) > 0,
                'valid': old_photo_valid,
                'photos': [
                    {
                        'id': photo.id,
                        'url': f'/photos/{photo.id}/file',
                        'custom_filename': photo.custom_filename,
                        'is_valid': photo.is_valid,
                        'validation_results': photo.get_validation_results(),
                        'uploaded_at': photo.uploaded_at.isoformat()
                    } for photo in old_photos
                ]
            },
            'present_photos_status': {
                'uploaded_count': present_photos_count,
                'without_glasses_count': photos_without_glasses,
                'required_count': 6,
                'all_uploaded': present_photos_count >= 6,
                'all_valid': present_photos_valid_aggregate,
                'photos': [
                    {
                        'id': photo.id,
                        'url': f'/photos/{photo.id}/file',
                        'custom_filename': photo.custom_filename,
                        'is_valid': photo.is_valid,
                        'validation_results': photo.get_validation_results(),
                        'uploaded_at': photo.uploaded_at.isoformat()
                    } for photo in present_photos
                ]
            },
            'post_a_status': {
                'uploaded_count': len(Photo.query.filter_by(user_id=user_id, photo_type='post_a').all()),
                'photos': [
                    {
                        'id': photo.id,
                        'url': f'/photos/{photo.id}/file',
                        'custom_filename': photo.custom_filename,
                        'is_valid': photo.is_valid,
                        'validation_results': photo.get_validation_results(),
                        'uploaded_at': photo.uploaded_at.isoformat()
                    } for photo in Photo.query.filter_by(user_id=user_id, photo_type='post_a').all()
                ]
            },
            'post_b_status': {
                'uploaded_count': len(Photo.query.filter_by(user_id=user_id, photo_type='post_b').all()),
                'photos': [
                    {
                        'id': photo.id,
                        'url': f'/photos/{photo.id}/file',
                        'custom_filename': photo.custom_filename,
                        'is_valid': photo.is_valid,
                        'validation_results': photo.get_validation_results(),
                        'uploaded_at': photo.uploaded_at.isoformat()
                    } for photo in Photo.query.filter_by(user_id=user_id, photo_type='post_b').all()
                ]
            }
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/user/by-name/<string:name>/status', methods=['GET'])
def get_user_status_by_name(name):
    try:
        user = User.query.filter_by(name=name).first()
        if not user:
            return jsonify({'error': 'User not found'}), 404
        # Reuse existing logic by just redirecting or extracting
        # Since logic is tied into get_user_status, let's just delegate to it internally
        return get_user_status(user.id)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/user/<int:user_id>/approve', methods=['POST'])
def approve_user_photos(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        old_photos = Photo.query.filter_by(user_id=user_id, photo_type='old').all()
        present_photos = Photo.query.filter_by(user_id=user_id, photo_type='present').all()
        
        old_photo_valid = any(photo.is_valid for photo in old_photos)
        present_photos_count = len(present_photos)
        
        photos_without_glasses = sum(1 for p in present_photos if not p.get_validation_results().get('has_glasses', False))
        
        if not old_photo_valid:
            return jsonify({'error': 'Cannot approve: Valid old photo is required'}), 400
            
        all_individual_valid = all(p.is_valid for p in present_photos)
        if present_photos_count < 6 or photos_without_glasses < 3 or not all_individual_valid:
            return jsonify({'error': 'Cannot approve: 6 valid present photos are required, and at least 3 must not have glasses'}), 400
            
        user.is_approved = True
        db.session.commit()
        
        return jsonify({'message': 'Photos approved successfully', 'user': user.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# --- Admin Authentication & Management ---

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token or not token.startswith('Bearer '):
            return jsonify({'error': 'Token is missing or invalid'}), 401
        try:
            token = token.split(' ')[1]
            data = jwt.decode(token, current_app.config['SECRET_KEY'], algorithms=["HS256"])
            current_admin = AdminUser.query.get(data['admin_id'])
            if not current_admin:
                raise Exception("Admin not found")
        except Exception as e:
            return jsonify({'error': 'Token is invalid'}), 401
        return f(current_admin, *args, **kwargs)
    return decorated

@api.route('/user/<int:user_id>/force-approve', methods=['POST'])
@admin_required
def force_approve_user_photos(current_admin, user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        user.is_approved = True
        
        # Mark all photos as valid so they appear verified
        photos = Photo.query.filter_by(user_id=user_id).all()
        for p in photos:
            p.is_valid = True
            
        db.session.commit()
        
        return jsonify({'message': 'User forcefully approved', 'user': user.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/admin/photos/<int:photo_id>/rename', methods=['POST'])
@admin_required
def admin_rename_photo(current_admin, photo_id):
    try:
        photo = Photo.query.get(photo_id)
        if not photo:
            return jsonify({'error': 'Photo not found'}), 404
            
        data = request.json
        
        # Handle filename rename
        if 'custom_filename' in data:
            photo.custom_filename = data['custom_filename']
            
        # Handle manual capture date override
        if 'capture_date' in data:
            val_results = photo.get_validation_results() or {}
            val_results['exif_date'] = data['capture_date']
            photo.set_validation_results(val_results)
            
        db.session.commit()
        
        return jsonify({'message': 'Photo updated successfully'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/admin/user/<int:user_id>/consent-form', methods=['GET'])
@admin_required
def download_consent_form(current_admin, user_id):
    if not current_admin.is_master:
        return jsonify({'error': 'Unauthorized. Master admin required.'}), 403
        
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        raw_pdf_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'raw_pdf', 'Image Sourcing Concent form (1).pdf')
        if not os.path.exists(raw_pdf_path):
            return jsonify({'error': 'Consent form template not found on server.'}), 404
            
        doc = fitz.open(raw_pdf_path)
        last_page = doc[-1]
        
        # Search for "Participant Signature" or similar text
        text_instances = last_page.search_for("Participant  Signature :")
        if not text_instances:
            text_instances = last_page.search_for("Participant Signature :")
        if not text_instances:
            text_instances = last_page.search_for("Participant Signature:")
            
        if text_instances:
            # We found the text. Let's insert the name just to the right of it.
            # text_instances returns a list of Rect objects.
            rect = text_instances[0]
            # rect coordinates are: x0, y0, x1, y1
            # We want to insert the name to the right of the signature text.
            x_insert = rect.x1 + 10
            y_insert = rect.y1 - 2 # slightly adjust to align nicely
            
            # insert_text signature: insert_text(point, text, fontsize, fontname, color)
            last_page.insert_text(fitz.Point(x_insert, y_insert), user.name, fontsize=12, color=(0, 0, 0))
        else:
            # Fallback if text not found: insert at the bottom somewhere
            last_page.insert_text(fitz.Point(100, 750), f"Participant Name: {user.name}", fontsize=12, color=(0, 0, 0))
            
        pdf_bytes = doc.write()
        doc.close()
        
        memory_file = io.BytesIO(pdf_bytes)
        
        return send_file(
            memory_file,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"consent_form_{user.name.replace(' ', '_')}.pdf"
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/admin/user/<int:user_id>/export', methods=['GET'])
@admin_required
def export_user_data(current_admin, user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        photos = Photo.query.filter_by(user_id=user_id).all()
        
        memory_file = io.BytesIO()
        historic_capture_dates = {}

        with zipfile.ZipFile(memory_file, 'w', zipfile.ZIP_DEFLATED) as zf:
            for photo in photos:
                if os.path.exists(photo.file_path):
                    filename = os.path.basename(photo.file_path)
                    
                    if photo.photo_type == 'old':
                        arcname = photo.custom_filename or filename
                        val_res = photo.get_validation_results()
                        exif_date = val_res.get('exif_date', '') if val_res else ''
                        if exif_date:
                            historic_capture_dates[arcname] = exif_date
                    else:
                        arcname = f"{photo.photo_type}/{photo.custom_filename or filename}"
                        
                    zf.write(photo.file_path, arcname)
            
            export_data = {
                "country": user.country or "",
                "date_of_birth": user.dob.strftime('%Y-%m') if user.dob else "",
                "gender": user.gender or "",
                "ethnicity": user.ethnicity or "",
                "device_os": user.android_version or "",
                "historic_capture_dates": historic_capture_dates
            }
            zf.writestr('metadata.json', json.dumps(export_data, indent=2))
            
            # Generate and add the consent form if user is approved
            raw_pdf_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'raw_pdf', 'Image Sourcing Concent form (1).pdf')
            if os.path.exists(raw_pdf_path) and user.is_approved:
                try:
                    doc = fitz.open(raw_pdf_path)
                    last_page = doc[-1]
                    text_instances = last_page.search_for("Participant  Signature :")
                    if not text_instances:
                        text_instances = last_page.search_for("Participant Signature :")
                    if not text_instances:
                        text_instances = last_page.search_for("Participant Signature:")
                        
                    if text_instances:
                        rect = text_instances[0]
                        x_insert = rect.x1 + 10
                        y_insert = rect.y1 - 2
                        last_page.insert_text(fitz.Point(x_insert, y_insert), user.name, fontsize=12, color=(0, 0, 0))
                    else:
                        last_page.insert_text(fitz.Point(100, 750), f"Participant Name: {user.name}", fontsize=12, color=(0, 0, 0))
                        
                    pdf_bytes = doc.write()
                    doc.close()
                    zf.writestr(f"consent_form_{user.name.replace(' ', '_')}.pdf", pdf_bytes)
                except Exception:
                    pass

        memory_file.seek(0)
        zip_filename = f"user_{user_id}_data.zip"
        
        return send_file(
            memory_file,
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_filename
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/admin/user/<int:user_id>/export-metadata', methods=['GET'])
@admin_required
def get_user_export_metadata(current_admin, user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        photos = Photo.query.filter_by(user_id=user_id).all()
        historic_capture_dates = {}

        for photo in photos:
            if os.path.exists(photo.file_path):
                filename = os.path.basename(photo.file_path)
                if photo.photo_type == 'old':
                    arcname = photo.custom_filename or filename
                    val_res = photo.get_validation_results()
                    exif_date = val_res.get('exif_date', '') if val_res else ''
                    if exif_date:
                        historic_capture_dates[arcname] = exif_date
        
        export_data = {
            "country": user.country or "",
            "date_of_birth": user.dob.strftime('%Y-%m') if user.dob else "",
            "gender": user.gender or "",
            "ethnicity": user.ethnicity or "",
            "device_os": user.android_version or "",
            "historic_capture_dates": historic_capture_dates
        }
        
        return jsonify(export_data), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/admin/user/<int:user_id>/export-metadata', methods=['PUT'])
@admin_required
def update_user_export_metadata(current_admin, user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
            
        data = request.json
        
        # Update User fields
        if 'country' in data: user.country = data['country']
        if 'date_of_birth' in data and data['date_of_birth']:
            try:
                # Handle YYYY-MM by appending -01, or use as is if YYYY-MM-DD
                dob_str = data['date_of_birth']
                if len(dob_str) == 7:
                    dob_str += '-01'
                user.dob = datetime.strptime(dob_str, '%Y-%m-%d').date()
            except ValueError:
                pass
        if 'gender' in data: user.gender = data['gender']
        if 'ethnicity' in data: user.ethnicity = data['ethnicity']
        if 'device_os' in data: user.android_version = data['device_os']
        
        # Update historic capture dates
        if 'historic_capture_dates' in data:
            historic_dates = data['historic_capture_dates']
            old_photos = Photo.query.filter_by(user_id=user_id, photo_type='old').all()
            for photo in old_photos:
                filename = os.path.basename(photo.file_path)
                arcname = photo.custom_filename or filename
                if arcname in historic_dates:
                    val_res = photo.get_validation_results() or {}
                    val_res['exif_date'] = historic_dates[arcname]
                    photo.set_validation_results(val_res)

        db.session.commit()
        return jsonify({'message': 'Metadata updated successfully'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@api.route('/admin/login', methods=['POST'])
def admin_login():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    
    admin = AdminUser.query.filter_by(username=username).first()
    if admin and check_password_hash(admin.password_hash, password):
        token = jwt.encode({
            'admin_id': admin.id,
            'is_master': admin.is_master,
            'exp': datetime.utcnow() + timedelta(hours=24)
        }, current_app.config['SECRET_KEY'], algorithm="HS256")
        return jsonify({'token': token, 'is_master': admin.is_master, 'username': admin.username}), 200
        
    return jsonify({'error': 'Invalid username or password'}), 401

@api.route('/admin/users', methods=['GET'])
@admin_required
def get_all_users(current_admin):
    try:
        users = User.query.order_by(User.created_at.desc()).all()
        user_list = []
        for user in users:
            old_photos = Photo.query.filter_by(user_id=user.id, photo_type='old').count()
            present_photos = Photo.query.filter_by(user_id=user.id, photo_type='present').count()
            post_a_photos = Photo.query.filter_by(user_id=user.id, photo_type='post_a').count()
            post_b_photos = Photo.query.filter_by(user_id=user.id, photo_type='post_b').count()
            
            user_data = user.to_dict()
            user_data['stats'] = {
                'old_photos': old_photos,
                'present_photos': present_photos,
                'post_a_photos': post_a_photos,
                'post_b_photos': post_b_photos,
                'total_photos': old_photos + present_photos + post_a_photos + post_b_photos
            }
            user_list.append(user_data)
            
        return jsonify({'users': user_list}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api.route('/admin/manage/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(current_admin, user_id):
    if not current_admin.is_master:
        return jsonify({'error': 'Unauthorized. Master admin required.'}), 403
        
    user_to_delete = User.query.get(user_id)
    if not user_to_delete:
        return jsonify({'error': 'User not found.'}), 404
        
    # Delete associated photos
    photos = Photo.query.filter_by(user_id=user_id).all()
    for photo in photos:
        if os.path.exists(photo.file_path):
            try:
                os.remove(photo.file_path)
            except Exception:
                pass
        db.session.delete(photo)
        
    db.session.delete(user_to_delete)
    db.session.commit()
    
    return jsonify({'message': 'User deleted successfully.'}), 200

@api.route('/admin/manage/admins', methods=['GET'])
@admin_required
def get_all_admins(current_admin):
    if not current_admin.is_master:
        return jsonify({'error': 'Unauthorized. Master admin required.'}), 403
    admins = AdminUser.query.all()
    return jsonify({'admins': [a.to_dict() for a in admins]}), 200

@api.route('/admin/manage/admins', methods=['POST'])
@admin_required
def create_admin(current_admin):
    if not current_admin.is_master:
        return jsonify({'error': 'Unauthorized. Master admin required.'}), 403
        
    data = request.json
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Username and password required.'}), 400
        
    if AdminUser.query.filter_by(username=username).first():
        return jsonify({'error': 'Username already exists.'}), 400
        
    new_admin = AdminUser(
        username=username,
        password_hash=generate_password_hash(password),
        is_master=False
    )
    db.session.add(new_admin)
    db.session.commit()
    
    return jsonify({'message': 'Admin created successfully', 'admin': new_admin.to_dict()}), 201

@api.route('/admin/manage/admins/<int:admin_id>', methods=['DELETE'])
@admin_required
def delete_admin(current_admin, admin_id):
    if not current_admin.is_master:
        return jsonify({'error': 'Unauthorized. Master admin required.'}), 403
        
    admin_to_delete = AdminUser.query.get(admin_id)
    if not admin_to_delete:
        return jsonify({'error': 'Admin not found.'}), 404
        
    if admin_to_delete.is_master:
        return jsonify({'error': 'Cannot delete master admin.'}), 400
        
    db.session.delete(admin_to_delete)
    db.session.commit()
    
    return jsonify({'message': 'Admin deleted successfully.'}), 200