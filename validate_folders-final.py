import os
import re
import json
import difflib
import argparse
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image
from tqdm import tqdm

try:
    import pillow_heif
    pillow_heif.register_heif_opener()  # lets PIL open/save HEIC & HEIF files
    HEIF_SUPPORT = True
except ImportError:
    HEIF_SUPPORT = False

FILE_COUNT_RULES = {
    "present_neutral": {"min": 2},
    "pose_variation_a": {"min": 2},
    "pose_variation_b": {"min": 2},
    "historical": {"min": 5}
}
ALLOWED_EXTENSIONS = {'.png', '.jpeg', '.jpg'}
POSE_VARIATION_A_NUMBERS = {1, 2, 3, 4}
POSE_VARIATION_B_NUMBERS = {5, 6, 7, 8}
REQUIRED_METADATA_FIELDS = {
    "country", "date_of_birth", "gender", "ethnicity", "device_os"
}
VALID_ETHNICITIES = {
    "white", "black", "coloured", "middle_eastern", "north_african",
    "hispanic", "south_asian", "central_asian", "east_asian",
    "southeast_asian", "pacific_islander", "maori", "aboriginal_australian",
    "native_american", "indigenous_south_american", "other"
}

KNOWN_FOLDERS = {
    "present_neutral", "pose_variation_a",
    "pose_variation_b", "historical"
}

FOLDER_CANONICAL_NAMES = {
    "present_neutral": "Present_Neutral",
    "pose_variation_a": "Pose_Variation_A",
    "pose_variation_b": "Pose_Variation_B",
    "historical": "Historical",
}

FOLDER_FILENAME_PATTERNS = {
    "historical": r"^historic_\d+$",
    "pose_variation_a": r"^pose_\d+$",
    "pose_variation_b": r"^pose_\d+$",
    "present_neutral": r"^selfie_\d+$",
}

FOLDER_FILENAME_PREFIX = {
    "historical": "historic",
    "pose_variation_a": "pose",
    "pose_variation_b": "pose",
    "present_neutral": "selfie",
}

EXTENSION_VS_FORMAT = {
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".png": "png"
}

MIN_FILE_SIZE_BYTES = 128 * 1024  # 128 KB

# EXIF tag IDs used by the DateTimeOriginal check
EXIF_IFD_POINTER = 0x8769          # pointer to the Exif sub-IFD
EXIF_TAG_DATETIME_ORIGINAL = 36867 # 0x9003 "DateTimeOriginal"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_extension(filename):
    _, ext = os.path.splitext(filename.lower())
    return ext


def normalize_folder_name(name):
    return name.lower().strip()


def extract_numeric_suffix(filename):
    """Finds the number that identifies the file (before the extension).
    Handles separators like '_', '-', ' ', or none at all.

    OS-appended duplicate markers, like the ' (1)' Windows/Mac add to a
    second copy of the same file (e.g. 'pose_3 (1).jpg'), are stripped
    first so they aren't mistaken for the real number."""
    name_no_ext = os.path.splitext(os.path.basename(filename))[0]

    # Strip a trailing duplicate-copy marker, e.g. 'pose_3 (1)' -> 'pose_3'
    stripped = re.sub(r'\s*\(\d+\)\s*$', '', name_no_ext)

    matches = re.findall(r'\d+', stripped)
    if not matches:
        return None
    try:
        return int(matches[-1])
    except ValueError:
        return None


def fix_folder_name(entry_name, entry_path, fix_notes):
    """
    Attempts to normalize a participant sub-folder to the canonical name.
    - Exact match (case/whitespace aside) -> renamed to canonical casing.
    - Close typo (e.g. 'historic', 'Present_Nuetral') -> fuzzy-matched and renamed.
    - No confident match -> left untouched (flagged later as unknown folder).

    Returns (resolved_path, folder_key) where folder_key is the normalized
    key to use for the rest of validation.
    """
    normalized = normalize_folder_name(entry_name)

    if normalized in KNOWN_FOLDERS:
        canonical = FOLDER_CANONICAL_NAMES[normalized]
        if entry_name != canonical:
            new_path = os.path.join(os.path.dirname(entry_path), canonical)
            if not os.path.exists(new_path):
                os.rename(entry_path, new_path)
                fix_notes.append(
                    f"Renamed folder '{entry_path}' to '{new_path}' (standardized casing)"
                )
                return new_path, normalized
        return entry_path, normalized

    # Not a known folder name - see if it's a likely typo/shorthand of one
    close = difflib.get_close_matches(normalized, KNOWN_FOLDERS, n=1, cutoff=0.6)
    if close:
        matched_key = close[0]
        canonical = FOLDER_CANONICAL_NAMES[matched_key]
        new_path = os.path.join(os.path.dirname(entry_path), canonical)
        if not os.path.exists(new_path):
            os.rename(entry_path, new_path)
            fix_notes.append(
                f"Renamed folder '{entry_path}' to '{new_path}' "
                f"(best-guess match for '{entry_name}')"
            )
            return new_path, matched_key

    return entry_path, normalized


def fix_filename(file_path, folder_key, fix_notes):
    """
    Renames a file to the required pattern (e.g. 'historic_3.jpg') when a
    number can be confidently extracted from its existing name. If no number
    is found at all, the file is left untouched for manual review.
    """
    pattern = FOLDER_FILENAME_PATTERNS.get(folder_key)
    prefix = FOLDER_FILENAME_PREFIX.get(folder_key)
    if pattern is None or prefix is None:
        return file_path  # not a folder type we standardize filenames for

    filename = os.path.basename(file_path)
    name_no_ext, ext = os.path.splitext(filename)
    if re.match(pattern, name_no_ext, re.IGNORECASE):
        return file_path  # already matches, leave as-is

    n = extract_numeric_suffix(file_path)
    if n is None:
        return file_path  # can't confidently determine the right number

    new_name = f"{prefix}_{n}{ext.lower()}"
    dirname = os.path.dirname(file_path)
    new_path = os.path.join(dirname, new_name)

    if os.path.abspath(new_path) == os.path.abspath(file_path):
        return file_path

    if os.path.exists(new_path):
        fix_notes.append(
            f"Could not rename '{file_path}' to '{new_name}': "
            f"a file with that name already exists"
        )
        return file_path

    try:
        os.rename(file_path, new_path)
        fix_notes.append(f"Renamed '{file_path}' to '{new_path}'")
        return new_path
    except OSError as e:
        fix_notes.append(f"Could not rename '{file_path}' to '{new_name}': {e}")
        return file_path


def fix_image_format(file_path):
    """
    If the file's real image format doesn't match its extension, converts
    it to the expected format and overwrites the same path. Preserves the
    original EXIF data (camera info, timestamp, orientation, etc.) if any.

    Returns (fixed: bool, message: str or None)
      fixed=True   -> conversion happened successfully
      fixed=False  -> nothing needed fixing, or it could not be fixed
                       (message explains why, e.g. HEIC/corrupt file)
    """
    ext = get_extension(file_path)
    expected_format = EXTENSION_VS_FORMAT.get(ext)
    if expected_format is None:
        return False, None  # unsupported extension - handled elsewhere

    image_bytes = None
    try:
        with open(file_path, "rb") as f:
            image_bytes = f.read()
        image = Image.open(BytesIO(image_bytes))
        actual_format = image.format.lower()

        if actual_format == expected_format:
            return False, None  # already correct, nothing to do

        # Grab the original EXIF (camera info, timestamp, orientation, etc.)
        # before doing anything else to the image, so it can be reattached.
        exif_bytes = image.info.get("exif", b"")

        # JPEG can't store an alpha channel / palette - flatten to RGB first
        if expected_format == "jpeg" and image.mode in ("RGBA", "P", "LA"):
            image = image.convert("RGB")

        pillow_format = "JPEG" if expected_format == "jpeg" else "PNG"
        save_kwargs = {"format": pillow_format}
        if exif_bytes:
            save_kwargs["exif"] = exif_bytes
        image.save(file_path, **save_kwargs)

        exif_note = " (EXIF preserved)" if exif_bytes else " (no EXIF found in original)"
        return True, (
            f"Fixed '{file_path}': converted from '{actual_format}' "
            f"to '{expected_format}' (overwritten in place){exif_note}"
        )
    except Exception as e:
        header = image_bytes[:20] if image_bytes else b""
        if b'ftypheic' in header or b'ftypheif' in header:
            return False, (
                f"Could not auto-fix '{file_path}': file is HEIC/HEIF, "
                f"which cannot be auto-converted without an extra library"
            )
        return False, f"Could not auto-fix '{file_path}': {str(e)}"


def validate_actual_image_format(file_path, fix=False, fix_notes=None):
    """Reads the file from local disk and checks its real image format
    matches its extension (rather than trusting the file name).

    If fix=True, attempts to auto-correct a mismatch (overwriting the file)
    before reporting an issue. Any fix performed is appended to fix_notes.
    """
    if fix:
        fixed, message = fix_image_format(file_path)
        if message:
            (fix_notes if fix_notes is not None else []).append(message)
        if fixed:
            return None  

    image_bytes = None
    try:
        with open(file_path, "rb") as f:
            image_bytes = f.read()
        image = Image.open(BytesIO(image_bytes))
        actual_format = image.format.lower()
        ext = get_extension(file_path)
        expected_format = EXTENSION_VS_FORMAT.get(ext)
        if expected_format != actual_format:
            return (
                f"File '{file_path}' has extension '{ext}' "
                f"but actual format is '{actual_format}'"
            )
    except Exception as e:
        header = image_bytes[:20] if image_bytes else b""
        if b'ftypheic' in header or b'ftypheif' in header:
            return (
                f"File '{file_path}' has extension '{get_extension(file_path)}' "
                f"but actual binary format is HEIC/HEIF"
            )
        return f"File '{file_path}' could not be validated: {str(e)}"
    return None


def validate_file_size(file_path):
    """Flags files under MIN_FILE_SIZE_BYTES. This is validation-only —
    file size can't be safely auto-fixed by re-encoding, since that could
    silently degrade image quality."""
    try:
        size = os.path.getsize(file_path)
        if size < MIN_FILE_SIZE_BYTES:
            return (
                f"File '{file_path}' is {size / 1024:.1f} KB, "
                f"below the required minimum of {MIN_FILE_SIZE_BYTES / 1024:.0f} KB"
            )
    except OSError as e:
        return f"File '{file_path}' could not be read for size check: {str(e)}"
    return None


def validate_exif_datetime_original(file_path):
    """Flags images that have no EXIF 'DateTimeOriginal' value.
    This is validation-only — the capture date can't be invented.

    DateTimeOriginal normally lives in the Exif sub-IFD (0x8769), but some
    tools write it into the main IFD, so both places are checked."""
    try:
        with Image.open(file_path) as image:
            exif = image.getexif()
            if not exif:
                return f"File '{file_path}' has no EXIF data (DateTimeOriginal missing)"

            value = None
            try:
                value = exif.get_ifd(EXIF_IFD_POINTER).get(EXIF_TAG_DATETIME_ORIGINAL)
            except Exception:
                value = None
            if not value:
                value = exif.get(EXIF_TAG_DATETIME_ORIGINAL)

            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="ignore")
            if not value or not str(value).strip().strip("\x00"):
                return f"File '{file_path}' is missing EXIF DateTimeOriginal"
    except Exception as e:
        return f"File '{file_path}' could not be read for EXIF check: {str(e)}"
    return None


def validate_filenames(normalized):
    issues = []
    patterns = {
        "historical": r"^historic_\d+$",
        "pose_variation_a": r"^pose_\d+$",
        "pose_variation_b": r"^pose_\d+$",
        "present_neutral": r"^selfie_\d+$",
    }
    for folder_name, files in normalized.items():
        if folder_name not in patterns:
            continue
        pattern = patterns[folder_name]
        for file_path in files:
            filename = os.path.basename(file_path)
            filename_without_ext = os.path.splitext(filename)[0]
            if not re.match(pattern, filename_without_ext, re.IGNORECASE):
                issues.append(f"Invalid filename '{filename}' in folder '{folder_name}'")
    return issues


def validate_present_neutral(files, fix=False, fix_notes=None):
    issues = []
    rules = FILE_COUNT_RULES["present_neutral"]
    count = len(files)
    if count < rules["min"]:
        issues.append(f"Present_Neutral: Expected {rules['min']} files, found {count}")
    for f in files:
        ext = get_extension(f)
        if ext not in ALLOWED_EXTENSIONS:
            issues.append(
                f"Present_Neutral: Invalid extension '{ext}' in '{f}' "
                f"(allowed: .png, .jpeg, .jpg)"
            )
            continue
        format_issue = validate_actual_image_format(f, fix=fix, fix_notes=fix_notes)
        if format_issue:
            issues.append(format_issue)
        size_issue = validate_file_size(f)
        if size_issue:
            issues.append(f"Present_Neutral: {size_issue}")
        exif_issue = validate_exif_datetime_original(f)
        if exif_issue:
            issues.append(f"Present_Neutral: {exif_issue}")
    return issues


def validate_pose_variation(files, variation, fix=False, fix_notes=None):
    issues = []
    folder_key = f"pose_variation_{variation}"
    rules = FILE_COUNT_RULES[folder_key]
    folder_label = f"Pose_Variation_{variation.upper()}"
    allowed_numbers = (
        POSE_VARIATION_A_NUMBERS if variation.lower() == 'a'
        else POSE_VARIATION_B_NUMBERS
    )
    count = len(files)
    if count < rules["min"]:
        issues.append(f"{folder_label}: Expected {rules['min']} files, found {count}")

    found_numbers = set()
    for f in files:
        ext = get_extension(f)
        if ext not in ALLOWED_EXTENSIONS:
            issues.append(
                f"{folder_label}: Invalid extension '{ext}' in '{f}' "
                f"(allowed: .png, .jpeg, .jpg)"
            )
            continue
        format_issue = validate_actual_image_format(f, fix=fix, fix_notes=fix_notes)
        if format_issue:
            issues.append(format_issue)
        size_issue = validate_file_size(f)
        if size_issue:
            issues.append(f"{folder_label}: {size_issue}")
        exif_issue = validate_exif_datetime_original(f)
        if exif_issue:
            issues.append(f"{folder_label}: {exif_issue}")
        n = extract_numeric_suffix(f)
        if n is None:
            issues.append(
                f"{folder_label}: File '{f}' does not match naming pattern pose_N.<ext>"
            )
        else:
            if n not in allowed_numbers:
                issues.append(
                    f"{folder_label}: Pose number {n} in '{f}' is not valid "
                    f"for Variation {variation.upper()} (allowed: {sorted(allowed_numbers)})"
                )
            if n in found_numbers:
                issues.append(f"{folder_label}: Duplicate pose number {n} in '{f}'")
            found_numbers.add(n)
    return issues


def validate_historical(files, fix=False, fix_notes=None):
    issues = []
    rules = FILE_COUNT_RULES["historical"]
    count = len(files)
    if count < rules["min"]:
        issues.append(f"Historical: Expected {rules['min']} files, found {count}")
    for f in files:
        ext = get_extension(f)
        if ext not in ALLOWED_EXTENSIONS:
            issues.append(
                f"Historical: Invalid extension '{ext}' in '{f}' "
                f"(allowed: .png, .jpeg, .jpg)"
            )
            continue
        format_issue = validate_actual_image_format(f, fix=fix, fix_notes=fix_notes)
        if format_issue:
            issues.append(format_issue)
        size_issue = validate_file_size(f)
        if size_issue:
            issues.append(f"Historical: {size_issue}")
        exif_issue = validate_exif_datetime_original(f)
        if exif_issue:
            issues.append(f"Historical: {exif_issue}")
    return issues


def validate_metadata(metadata_file):
    issues = []

    if metadata_file is None:
        issues.append("metadata.json: File is missing")
        return issues

    try:
        with open(metadata_file, "r", encoding="utf-8") as f:
            metadata = json.load(f)
        if isinstance(metadata, list):
            if len(metadata) == 0:
                issues.append("metadata JSON: Empty list")
                return issues
            metadata = metadata[0]
    except Exception:
        issues.append("metadata JSON: Invalid File: check formatting")
        return issues

    missing_fields = REQUIRED_METADATA_FIELDS - set(metadata.keys())
    if missing_fields:
        issues.append(f"metadata.json: Missing required fields: {', '.join(sorted(missing_fields))}")

    country = metadata.get("country")
    if country is not None:
        if not re.fullmatch(r'[A-Z]{2}', str(country)):
            issues.append(
                f"metadata.json: 'country' must be a 2-letter ISO code (e.g. 'DE'), got '{country}'"
            )

    dob = metadata.get("date_of_birth")
    if dob is not None:
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(dob)):
            issues.append(
                f"metadata.json: 'date_of_birth' must be in YYYY-MM format, got '{dob}'"
            )

    ethnicity = metadata.get("ethnicity")
    if ethnicity is not None:
        if str(ethnicity).lower() not in VALID_ETHNICITIES:
            issues.append(
                f"metadata.json: 'ethnicity' value '{ethnicity}' is not in the allowed list. "
                f"Allowed values: {', '.join(sorted(VALID_ETHNICITIES))}"
            )

    return issues


def validate_participant(participant_id, participant_data, fix=False):
    issues = []
    fix_notes = []
    normalized = {
        normalize_folder_name(k): list(v)
        for k, v in participant_data.items() if k != "metadata"
    }
    metadata_file = participant_data["metadata"][0] if participant_data.get("metadata") else None

    # Auto-fix filenames first (renaming happens on disk), so later checks
    # (pattern validation, pose numbering) see the corrected names.
    if fix:
        for folder_key in ("present_neutral", "pose_variation_a", "pose_variation_b", "historical"):
            if folder_key in normalized:
                normalized[folder_key] = [
                    fix_filename(f, folder_key, fix_notes) for f in normalized[folder_key]
                ]

    for folder_name in normalized:
        if folder_name not in KNOWN_FOLDERS:
            issues.append(f"Unknown folder: '{folder_name}'")

    for required in ("present_neutral", "historical"):
        if required not in normalized:
            issues.append(f"Missing required folder: '{required.title()}'")

    has_a = "pose_variation_a" in normalized
    has_b = "pose_variation_b" in normalized
    if not has_a and not has_b:
        issues.append("Missing pose variation folder (Pose_Variation_A or Pose_Variation_B)")

    issues.extend(validate_filenames(normalized))

    if "present_neutral" in normalized:
        issues.extend(validate_present_neutral(normalized["present_neutral"], fix=fix, fix_notes=fix_notes))

    if has_a:
        issues.extend(validate_pose_variation(normalized["pose_variation_a"], "a", fix=fix, fix_notes=fix_notes))

    if has_b:
        issues.extend(validate_pose_variation(normalized["pose_variation_b"], "b", fix=fix, fix_notes=fix_notes))

    if "historical" in normalized:
        issues.extend(validate_historical(normalized["historical"], fix=fix, fix_notes=fix_notes))

    issues.extend(validate_metadata(metadata_file))

    return {"participant": participant_id, "issues": issues, "fixes_applied": fix_notes}


def validate_all_participants(all_participant_data, fix=False):
    report = {"valid": [], "invalid": []}

    def process(item):
        participant_id, participant_data = item
        return participant_id, validate_participant(participant_id, participant_data, fix=fix)

    with ThreadPoolExecutor(max_workers=64) as executor:
        futures = [executor.submit(process, item) for item in all_participant_data.items()]
        for future in tqdm(as_completed(futures), total=len(futures)):
            participant_id, result = future.result()
            if result["issues"]:
                report["invalid"].append(result)
            else:
                report["valid"].append(participant_id)
    return report


def print_report(report):
    width = 60
    print(f"\n{'=' * width}")
    print("VALIDATION SUMMARY")
    print(f"{'=' * width}")
    print(f"Valid participants  : {len(report['valid'])}")
    strictly_invalid = [r for r in report['invalid'] if r['issues']]
    print(f"Invalid participants: {len(strictly_invalid)}")

    any_fixes = any(r.get('fixes_applied') for r in report['invalid'])
    folder_fixes = report.get('folder_fixes', {})
    if any_fixes or folder_fixes:
        print(f"\n{'=' * width}")
        print("FIXES APPLIED")
        print(f"{'=' * width}")
        for pid, notes in folder_fixes.items():
            for note in notes:
                print(f"  [{pid}] {note}")
        for item in report['invalid']:
            for note in item.get('fixes_applied', []):
                print(f"  [{item['participant']}] {note}")

    if strictly_invalid:
        print(f"\n{'=' * width}")
        print("REMAINING ISSUES")
        print(f"{'=' * width}")
        for item in strictly_invalid:
            print(f"\n  Participant: {item['participant']}")
            for issue in item['issues']:
                print(f"    {issue}")
    print(f"\n{'=' * width}\n")

def scan_main_folder(main_folder, fix=False):
    """
    Walks `main_folder`, treating each immediate sub-folder as one participant.
    Inside each participant folder, every sub-folder becomes a "folder" key
    (e.g. Present_Neutral, Pose_Variation_A, Historical) mapped to a list of
    full file paths inside it. A top-level 'metadata.json' (case-insensitive)
    is collected under the special "metadata" key.

    If fix=True, folder names are standardized/typo-corrected on disk as
    they're encountered (see fix_folder_name).

    Returns: (all_participant_data, scan_fixes)
      all_participant_data: { participant_id: { "present_neutral": [...], "metadata": [...], ... }, ... }
      scan_fixes: { participant_id: [fix message, ...], ... }
    """
    all_participant_data = {}
    scan_fixes = {}

    if not os.path.isdir(main_folder):
        raise NotADirectoryError(f"'{main_folder}' is not a directory")

    for participant_id in sorted(os.listdir(main_folder)):
        participant_path = os.path.join(main_folder, participant_id)
        if not os.path.isdir(participant_path):
            continue
        participant_data = {"metadata": []}
        participant_fix_notes = []
        for entry in sorted(os.listdir(participant_path)):
            entry_path = os.path.join(participant_path, entry)
            if os.path.isdir(entry_path):
                if fix:
                    entry_path, folder_key = fix_folder_name(entry, entry_path, participant_fix_notes)
                else:
                    folder_key = normalize_folder_name(entry)
                files = [
                    os.path.join(entry_path, fname)
                    for fname in sorted(os.listdir(entry_path))
                    if os.path.isfile(os.path.join(entry_path, fname))
                ]
                participant_data[folder_key] = files
            elif os.path.isfile(entry_path):
                if entry.lower() == "metadata.json":
                    if fix and entry != "metadata.json":
                        new_path = os.path.join(participant_path, "metadata.json")
                        if not os.path.exists(new_path):
                            os.rename(entry_path, new_path)
                            participant_fix_notes.append(
                                f"Renamed '{entry_path}' to '{new_path}' (standardized casing)"
                            )
                            entry_path = new_path
                    participant_data["metadata"] = [entry_path]
        scan_fixes[participant_id] = participant_fix_notes
        all_participant_data[participant_id] = participant_data
    return all_participant_data, scan_fixes


def main():
    parser = argparse.ArgumentParser(
        description="Validate (and optionally auto-fix) participant data folders in a local directory."
    )
    parser.add_argument("main_folder", help="Path to the main folder containing participant sub-folders")
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Auto-correct image format mismatches, fixable filenames, and folder "
             "names by renaming/overwriting in place. Without this flag, the "
             "script only reports issues and changes nothing."
    )
    args = parser.parse_args()

    if args.fix:
        print("Running in --fix mode: files/folders may be renamed or overwritten in place.\n")
        if not HEIF_SUPPORT:
            print(
                "Note: 'pillow-heif' is not installed, so HEIC/HEIF files will be "
                "flagged but NOT auto-converted. Install it with:\n"
                "  pip install pillow-heif --break-system-packages\n"
            )
    all_participant_data, scan_fixes = scan_main_folder(args.main_folder, fix=args.fix)
    report = validate_all_participants(all_participant_data, fix=args.fix)
    report["folder_fixes"] = {pid: notes for pid, notes in scan_fixes.items() if notes}
    print_report(report)


if __name__ == "__main__":
    main()
