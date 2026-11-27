import piexif
from datetime import datetime

def _dec(v):
    if isinstance(v, bytes):
        return v.decode("ascii", errors="ignore").strip("\x00 \t\r\n")
    return v

def _parse_exif_dt(raw_val):
    if not raw_val:
        return None
    s = _dec(raw_val)
    if not s:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None

def read_original_exif(jpeg_bytes: bytes) -> dict:
    """
    Read-only. NEVER modify historical photo bytes.
    Returns raw EXIF attributes including DateTimeOriginal, CreateDate (DateTimeDigitized),
    ModifyDate (DateTime), Make, Model, and Software for validation and admin review.
    """
    default_res = {
        "present": False,
        "date": None,
        "create_date": None,
        "modify_date": None,
        "make": None,
        "model": None,
        "software": None
    }
    try:
        exif_dict = piexif.load(jpeg_bytes)
    except Exception:
        return default_res

    exif = exif_dict.get("Exif") or {}
    zeroth = exif_dict.get("0th") or {}

    dto = _parse_exif_dt(exif.get(piexif.ExifIFD.DateTimeOriginal))
    create_dt = _parse_exif_dt(exif.get(piexif.ExifIFD.DateTimeDigitized))
    modify_dt = _parse_exif_dt(zeroth.get(piexif.ImageIFD.DateTime))

    has_data = bool(dto or create_dt or modify_dt or zeroth.get(piexif.ImageIFD.Make) or zeroth.get(piexif.ImageIFD.Model))

    return {
        "present": has_data,
        "date": dto,
        "create_date": create_dt,
        "modify_date": modify_dt,
        "make": _dec(zeroth.get(piexif.ImageIFD.Make)),
        "model": _dec(zeroth.get(piexif.ImageIFD.Model)),
        "software": _dec(zeroth.get(piexif.ImageIFD.Software)),
    }

