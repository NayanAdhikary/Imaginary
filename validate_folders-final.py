import os
import shutil
import cv2
import re
from PIL import Image, ExifTags
import pillow_heif

# Register HEIF opener for PIL just in case iPhone users upload HEIC photos
pillow_heif.register_heif_opener()

# Configuration
MIN_FILE_SIZE_KB = 128
MIN_BLUR_SCORE = 100.0  # Adjust if needed for blur sensitivity

# Expected folder names mapping (Auto-fix dictionary)
EXPECTED_FOLDERS = {
    'present': ['prsent', 'presnt', 'present_photos', 'present photo', 'presen'],
    'old_photos': ['old', 'old photos', 'old_photo', 'old_pic', 'historic', 'historical'],
    'post_a': ['post a', 'posta', 'post_a_photos', 'post-a'],
    'post_b': ['post b', 'postb', 'post_b_photos', 'post-b']
}

def auto_fix_folder_name(folder_name):
    lower_name = folder_name.lower().strip()
    if lower_name in EXPECTED_FOLDERS.keys():
        return folder_name # Already correct
        
    for correct, misspellings in EXPECTED_FOLDERS.items():
        if lower_name in misspellings:
            return correct
    return folder_name # Cannot auto-fix

def check_file_size(filepath):
    size_kb = os.path.getsize(filepath) / 1024
    return size_kb >= MIN_FILE_SIZE_KB, size_kb

def check_blur(filepath):
    try:
        image = cv2.imread(filepath)
        if image is None:
            return False, 0
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        fm = cv2.Laplacian(gray, cv2.CV_64F).var()
        return fm >= MIN_BLUR_SCORE, fm
    except Exception as e:
        return False, 0

def check_exif_date(filepath):
    try:
        img = Image.open(filepath)
        exif = img._getexif()
        if not exif:
            return False, "No EXIF data found"
        
        # 36867 is DateTimeOriginal
        for tag_id, value in exif.items():
            tag = ExifTags.TAGS.get(tag_id, tag_id)
            if tag == 'DateTimeOriginal':
                return True, value
                
        # 306 is DateTime (modification time) as fallback
        if 306 in exif:
            return True, exif[306]
            
        return False, "No DateTime tag found in EXIF"
    except Exception as e:
        return False, f"Error reading EXIF: {str(e)}"

def validate_participant_folder(participant_dir):
    print(f"\nScanning Participant Folder: {participant_dir}")
    errors = []
    
    # 1. Auto-fix folder typos
    folders = [d for d in os.listdir(participant_dir) if os.path.isdir(os.path.join(participant_dir, d))]
    for folder in folders:
        corrected = auto_fix_folder_name(folder)
        if corrected != folder:
            old_path = os.path.join(participant_dir, folder)
            new_path = os.path.join(participant_dir, corrected)
            try:
                os.rename(old_path, new_path)
                print(f"  [FIXED] Renamed folder '{folder}' -> '{corrected}'")
            except Exception as e:
                errors.append(f"Could not rename folder '{folder}': {str(e)}")
    
    # Re-list after potential renaming
    folders = [d for d in os.listdir(participant_dir) if os.path.isdir(os.path.join(participant_dir, d))]
    
    # 2. Check for missing folders
    required_folders = ['present', 'old_photos', 'post_a', 'post_b']
    for req in required_folders:
        if req not in folders:
            errors.append(f"Missing required folder: '{req}'")
            
    # 3. Validate Photos
    for folder in folders:
        folder_path = os.path.join(participant_dir, folder)
        files = [f for f in os.listdir(folder_path) if f.lower().endswith(('.png', '.jpg', '.jpeg', '.heic'))]
        
        if not files:
            errors.append(f"Folder '{folder}' is empty.")
            continue
            
        for file in files:
            filepath = os.path.join(folder_path, file)
            
            # File size check
            valid_size, size_kb = check_file_size(filepath)
            if not valid_size:
                errors.append(f"File too small: {folder}/{file} ({size_kb:.1f} KB, minimum is {MIN_FILE_SIZE_KB} KB)")
                
            # Blur check
            valid_blur, blur_score = check_blur(filepath)
            if not valid_blur:
                errors.append(f"Blurry photo detected: {folder}/{file} (score: {blur_score:.1f}, minimum is {MIN_BLUR_SCORE})")
                
            # EXIF Date check for old photos
            if folder == 'old_photos':
                has_date, date_val = check_exif_date(filepath)
                if not has_date:
                    errors.append(f"Missing actual EXIF date in old photo: {folder}/{file} ({date_val})")
                    
    if not errors:
        print("  [SUCCESS] All checks passed! 100% compliant.")
    else:
        print("  [FAILED] Errors found:")
        for err in errors:
            print(f"     - {err}")

def main():
    print("="*60)
    print(" TELUS Digital — TrueFace Project: Vendor Validation Tool")
    print("="*60)
    
    base_dir = input("Enter the path to the root directory containing participant folders: ").strip()
    if not os.path.exists(base_dir):
        print("Error: Directory does not exist.")
        return
        
    participant_dirs = [os.path.join(base_dir, d) for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]
    
    if not participant_dirs:
        print("No participant folders found in the given directory.")
        return
        
    for p_dir in participant_dirs:
        validate_participant_folder(p_dir)
        
    print("\nValidation Complete.")

if __name__ == '__main__':
    main()
