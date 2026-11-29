import base64
import io
import os
import re
from datetime import datetime
from PIL import Image, ExifTags

try:
    import piexif
except ImportError:
    piexif = None

EXIF_IFD_POINTER = 0x8769
EXIF_TAG_DATETIME_ORIGINAL = 36867
EXIF_TAG_DATETIME_DIGITIZED = 36868
EXIF_TAG_DATETIME = 306


_NON_CAMERA_SOFTWARE_TOKENS = (
    "photoshop",
    "gimp",
    "lightroom",
    "exiftool",
    "snapseed",
    "picsart",
    "canva",
    "remini",
    "pixelmator",
    "affinity",
    "paint.net",
    "screenshot",
    "facebook",
    "instagram",
    "whatsapp",
    "telegram",
    "snapchat",
    "webcapture",
)


def _clean_exif_str(val):
    if val is None:
        return ""
    if isinstance(val, bytes):
        val = val.decode("utf-8", errors="ignore")
    return str(val).strip().strip("\x00").strip()


_DATE_ONLY_RE = re.compile(r"\d{4}[:\-/.]\d{1,2}[:\-/.]\d{1,2}[ T]*")


def _is_date_only(value_str):
    """True when an EXIF date string carries a calendar date but no time of day,
    e.g. '2023-02-15' or '2023:02:15'. ('2023:02:15 00:00:00' has a time component.)"""
    return bool(_DATE_ONLY_RE.fullmatch(value_str or ""))


def validate_exif_datetime_original(file_path, return_value=False):
    """
    Validate EXIF 'DateTimeOriginal' (tag 36867 / 0x9003) for historical photos.
    Checks Exif sub-IFD (0x8769) first, then main IFD.
    DateTimeOriginal alone is sufficient, matching validate_folders-final.py: camera
    Make (271) / Model (272) are NOT required.
    The value must include a time of day: a date-only value (e.g. '2023-02-15') is
    rejected with "Time is missing".
    Still rejects live web captures (Make=Imaginary / WebCapture) and images carrying
    non-camera/screenshot/social-media software tags even if DateTimeOriginal is present.
    Returns None (or (value, None) if return_value=True) when valid,
    or an error string (or (None, error) if return_value=True) when missing/invalid.
    """
    try:
        try:
            import pillow_heif

            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        with Image.open(file_path) as image:
            exif = image.getexif()
            if not exif:
                err = "EXIF date is missing"
                return (None, err) if return_value else err

            value = None
            try:
                value = exif.get_ifd(EXIF_IFD_POINTER).get(EXIF_TAG_DATETIME_ORIGINAL)
            except Exception:
                value = None
            if not value:
                value = exif.get(EXIF_TAG_DATETIME_ORIGINAL)

            clean_val = _clean_exif_str(value)
            if not clean_val:
                err = "EXIF date is missing"
                return (None, err) if return_value else err

            if _is_date_only(clean_val):
                err = "Time is missing"
                return (None, err) if return_value else err

            clean_make = _clean_exif_str(exif.get(271))
            clean_model = _clean_exif_str(exif.get(272))

            if clean_make.lower() == "imaginary" or "webcapture" in clean_model.lower():
                err = "EXIF date is missing (live web capture)"
                return (None, err) if return_value else err

            clean_software = _clean_exif_str(exif.get(305))
            if clean_software:
                sw_low = clean_software.lower()
                for tok in _NON_CAMERA_SOFTWARE_TOKENS:
                    if tok in sw_low:
                        err = f"EXIF date is missing (non-camera software: {clean_software})"
                        return (None, err) if return_value else err

            return (clean_val, None) if return_value else None
    except Exception:
        err = "EXIF date is missing"
        return (None, err) if return_value else err


def _safe_exif_val(val):
    if isinstance(val, bytes):
        if len(val) > 512:
            return f"<binary:{len(val)} bytes>"
        return val.decode("utf-8", errors="ignore").strip("\x00").strip()
    if isinstance(val, (tuple, list)):
        if len(val) > 32:
            return f"<list:{len(val)} items>"
        return [_safe_exif_val(x) for x in val]
    if isinstance(val, (int, float, str, bool)) or val is None:
        return val
    return str(val)


def capture_raw_exif_snapshot(file_path):
    """
    Extract both the raw binary EXIF segment (base64) and a structured JSON dict
    of all EXIF tags from the uploaded file on disk for archival/recovery.
    """
    snapshot = {
        "raw_exif_b64": None,
        "parsed_exif": {},
        "datetime_original": None,
        "camera_make": None,
        "camera_model": None,
    }
    try:
        try:
            import pillow_heif

            pillow_heif.register_heif_opener()
        except ImportError:
            pass

        with Image.open(file_path) as img:
            raw_exif_bytes = img.info.get("exif")
            if raw_exif_bytes:
                snapshot["raw_exif_b64"] = base64.b64encode(raw_exif_bytes).decode(
                    "ascii"
                )

            parsed = {}
            if piexif is not None and raw_exif_bytes:
                try:
                    ex_dict = piexif.load(raw_exif_bytes)
                    for ifd_name in ("0th", "Exif", "GPS", "1st"):
                        ifd = ex_dict.get(ifd_name) or {}
                        if not ifd:
                            continue
                        ifd_out = {}
                        tag_table = piexif.TAGS.get(ifd_name, {})
                        for tag_id, val in ifd.items():
                            tag_name = tag_table.get(tag_id, {}).get(
                                "name", str(tag_id)
                            )
                            ifd_out[tag_name] = _safe_exif_val(val)
                        if ifd_out:
                            parsed[ifd_name] = ifd_out
                except Exception:
                    parsed = {}

            if not parsed:
                exif_data = img.getexif()
                if exif_data:
                    main_out = {}
                    for tag_id, val in exif_data.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        main_out[tag_name] = _safe_exif_val(val)
                    if main_out:
                        parsed["0th"] = main_out
                    try:
                        sub_ifd = exif_data.get_ifd(EXIF_IFD_POINTER)
                        if sub_ifd:
                            sub_out = {}
                            for tag_id, val in sub_ifd.items():
                                tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                                sub_out[tag_name] = _safe_exif_val(val)
                            if sub_out:
                                parsed["Exif"] = sub_out
                    except Exception:
                        pass

            snapshot["parsed_exif"] = parsed
            ex_sec = parsed.get("Exif", {})
            z_sec = parsed.get("0th", {})
            snapshot["datetime_original"] = ex_sec.get("DateTimeOriginal") or z_sec.get(
                "DateTimeOriginal"
            )
            snapshot["camera_make"] = z_sec.get("Make")
            snapshot["camera_model"] = z_sec.get("Model")
    except Exception:
        pass
    return snapshot


def _parse_date_string(date_str):
    if not date_str:
        return None
    if isinstance(date_str, bytes):
        date_str = date_str.decode("utf-8", errors="ignore").strip("\x00")
    date_str = str(date_str).strip()
    # Normalize ISO separators like T, replace slashes
    date_clean = date_str.replace("T", " ").replace("/", ":")
    # Strip any trailing timezone offset or microseconds e.g. +05:30 or .123456
    date_clean = re.sub(r"([+-]\d{2}:?\d{2}|Z|\.\d+)$", "", date_clean).strip()

    for fmt in (
        "%Y:%m:%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y:%m:%d %H:%M",
        "%Y-%m-%d %H:%M",
        "%Y:%m:%d",
        "%Y-%m-%d",
        "%Y%m%d_%H%M%S",
        "%Y%m%d%H%M%S",
    ):
        try:
            return datetime.strptime(date_clean[:19], fmt)
        except (ValueError, TypeError):
            pass
    return None


def _parse_gps_datetime(gps_date, gps_time=None):
    if not gps_date:
        return None
    try:
        if isinstance(gps_date, bytes):
            gps_date = gps_date.decode("utf-8", errors="ignore").strip("\x00")
        gps_date = str(gps_date).strip().replace("-", ":").replace("/", ":")
        parts = gps_date.split(":")
        if len(parts) == 3:
            year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
            hour, minute, second = 12, 0, 0
            if gps_time and isinstance(gps_time, (tuple, list)) and len(gps_time) >= 3:
                try:

                    def _to_num(val):
                        if isinstance(val, (int, float)):
                            return int(val)
                        if isinstance(val, tuple) and len(val) == 2 and val[1] != 0:
                            return int(val[0] / val[1])
                        return int(val)

                    hour = _to_num(gps_time[0])
                    minute = _to_num(gps_time[1])
                    second = _to_num(gps_time[2])
                except Exception:
                    pass
            return datetime(year, month, day, hour, minute, second)
    except Exception:
        pass
    return None


def _extract_date_from_xmp(raw):
    if not raw:
        return None
    try:
        if isinstance(raw, bytes):
            snippet = raw[:65536].decode("utf-8", errors="ignore")
        else:
            snippet = str(raw)

        patterns = [
            r"<(?:xmp:CreateDate|photoshop:DateCreated|exif:DateTimeOriginal|xmp:ModifyDate)>([^<]+)<",
            r'(?:CreateDate|DateTimeOriginal|DateCreated)="([^"]+)"',
        ]
        for pat in patterns:
            m = re.search(pat, snippet)
            if m:
                dt = _parse_date_string(m.group(1))
                if dt:
                    return dt
    except Exception:
        pass
    return None


def parse_date_from_filename(filename_or_path: str, return_source=False):
    """
    Extract genuine capture dates from mobile device camera filenames,
    WhatsApp media downloads, screenshots, and standard camera timestamp conventions.
    """
    if not filename_or_path:
        return (None, None) if return_source else None
    basename = os.path.basename(str(filename_or_path))
    # Strip server-generated prefixes like u1388_20261120_142725_old_1_ or 20261120_142725_old_1_
    clean_name = re.sub(
        r"^(?:u\d+_)?\d{8}_\d{6}_[a-f0-9]*_?(?:old|present|replaced|post_[ab]|live_capture)?_?\d*_?",
        "",
        basename,
    )

    # 1. WhatsApp: IMG-YYYYMMDD-WA... or VID-YYYYMMDD-WA... or WhatsApp Image YYYY-MM-DD...
    m = re.search(
        r"(?:IMG|VID)[-_]?(19\d\d|20\d\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])[-_]WA\d+",
        clean_name,
        re.IGNORECASE,
    )
    if not m:
        m = re.search(
            r"WhatsApp[-_ ]Image[-_ ](19\d\d|20\d\d)[-_](0[1-9]|1[0-2])[-_](0[1-9]|[12]\d|3[01])",
            clean_name,
            re.IGNORECASE,
        )
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dt = datetime(year, month, day, 12, 0, 0)
            if 1950 <= dt.year <= datetime.now().year + 1:
                return (dt, "whatsapp_filename") if return_source else dt
        except ValueError:
            pass

    # 2. Standard format: YYYY-MM-DD-HH-MM-SS or YYYYMMDD_HHMMSS or YYYYMMDDHHMMSS or YYYY:MM:DD HH:MM:SS
    # Matches: IMG_20260614_230917, 2026-05-10-14-56-54-839, 2022-04-10-17-57-14-215, IMG20261016144303
    m = re.search(
        r"(19\d\d|20\d\d)[-_:]?(0[1-9]|1[0-2])[-_:]?(0[1-9]|[12]\d|3[01])(?:[-_ ]?([01]\d|2[0-3])[-_:]?([0-5]\d)[-_:]?([0-5]\d)?)?",
        clean_name,
    )
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hour = int(m.group(4)) if m.group(4) else 12
        minute = int(m.group(5)) if m.group(5) else 0
        second = int(m.group(6)) if m.group(6) else 0
        try:
            dt = datetime(year, month, day, hour, minute, second)
            if 1950 <= dt.year <= datetime.now().year + 1:
                return (dt, "camera_filename") if return_source else dt
        except ValueError:
            pass

    # 3. Unix epoch in filename (e.g., FB_IMG_1715345678000.jpg, 1715345678.jpg)
    m = re.search(r"(?:FB_IMG_|Screenshot_)?(1[5-7]\d{8})(?:\d{3})?", clean_name)
    if m:
        try:
            epoch = int(m.group(1))
            dt = datetime.fromtimestamp(epoch)
            if 2010 <= dt.year <= datetime.now().year + 1:
                return (dt, "camera_filename") if return_source else dt
        except Exception:
            pass

    return (None, None) if return_source else None


def datetime_original(raw_or_path, original_filename=None, return_source=False):
    """
    Extracts DateTimeOriginal / DateTimeDigitized / DateTime EXIF timestamp from an image (bytes or filepath).
    Also checks GPS timestamp, XMP packet, and original filename timestamp.
    Returns a datetime object (or (dt, source) if return_source=True) or None if missing / unparseable.
    """
    filepath = None
    data = None
    try:
        if isinstance(raw_or_path, (str, bytes, os.PathLike)) and os.path.exists(
            str(raw_or_path)
        ):
            filepath = str(raw_or_path)
            with open(filepath, "rb") as f:
                data = f.read()
        elif isinstance(raw_or_path, (bytes, bytearray)):
            data = bytes(raw_or_path)
        else:
            return (None, None) if return_source else None

        # 1. Try piexif for JPEG bytes (fast & robust)
        if piexif and data:
            try:
                exif_dict = piexif.load(data)
                # Check Exif IFD
                exif_ifd = exif_dict.get("Exif", {})
                for tag in (
                    piexif.ExifIFD.DateTimeOriginal,
                    piexif.ExifIFD.DateTimeDigitized,
                ):
                    if tag in exif_ifd and exif_ifd[tag]:
                        dt = _parse_date_string(exif_ifd[tag])
                        if dt:
                            return (dt, "camera") if return_source else dt

                # Check 0th IFD DateTime
                zeroth_ifd = exif_dict.get("0th", {})
                if (
                    piexif.ImageIFD.DateTime in zeroth_ifd
                    and zeroth_ifd[piexif.ImageIFD.DateTime]
                ):
                    dt = _parse_date_string(zeroth_ifd[piexif.ImageIFD.DateTime])
                    if dt:
                        return (dt, "camera") if return_source else dt

                # Check GPS IFD
                gps_ifd = exif_dict.get("GPS", {})
                if gps_ifd and piexif.GPSIFD.GPSDateStamp in gps_ifd:
                    dt = _parse_gps_datetime(
                        gps_ifd[piexif.GPSIFD.GPSDateStamp],
                        gps_ifd.get(piexif.GPSIFD.GPSTimeStamp),
                    )
                    if dt:
                        return (dt, "camera") if return_source else dt
            except Exception:
                pass

        # 2. Try PIL Image getexif and _getexif
        if data:
            try:
                with Image.open(io.BytesIO(data)) as img:
                    # Check _getexif() dict directly
                    if hasattr(img, "_getexif"):
                        try:
                            raw_exif = img._getexif()
                            if raw_exif:
                                for tag in (
                                    EXIF_TAG_DATETIME_ORIGINAL,
                                    EXIF_TAG_DATETIME_DIGITIZED,
                                    EXIF_TAG_DATETIME,
                                ):
                                    if tag in raw_exif and raw_exif[tag]:
                                        dt = _parse_date_string(raw_exif[tag])
                                        if dt:
                                            return (
                                                (dt, "camera") if return_source else dt
                                            )
                        except Exception:
                            pass

                    # Check getexif()
                    exif_data = img.getexif()
                    if exif_data:
                        if EXIF_IFD_POINTER in exif_data:
                            try:
                                sub_ifd = exif_data.get_ifd(EXIF_IFD_POINTER)
                                if sub_ifd:
                                    for tag in (
                                        EXIF_TAG_DATETIME_ORIGINAL,
                                        EXIF_TAG_DATETIME_DIGITIZED,
                                    ):
                                        if tag in sub_ifd and sub_ifd[tag]:
                                            dt = _parse_date_string(sub_ifd[tag])
                                            if dt:
                                                return (
                                                    (dt, "camera")
                                                    if return_source
                                                    else dt
                                                )
                            except Exception:
                                pass

                        for tag in (
                            EXIF_TAG_DATETIME_ORIGINAL,
                            EXIF_TAG_DATETIME_DIGITIZED,
                            EXIF_TAG_DATETIME,
                        ):
                            if tag in exif_data and exif_data[tag]:
                                dt = _parse_date_string(exif_data[tag])
                                if dt:
                                    return (dt, "camera") if return_source else dt

                    # Check XMP metadata in PIL image info
                    for xmp_key in ("xmp", "XML:com.adobe.xmp"):
                        xmp_val = img.info.get(xmp_key)
                        if xmp_val:
                            dt = _extract_date_from_xmp(xmp_val)
                            if dt:
                                return (dt, "camera") if return_source else dt
            except Exception:
                pass

        # 3. Check raw bytes for XMP packet if present
        if data:
            dt = _extract_date_from_xmp(data)
            if dt:
                return (dt, "camera") if return_source else dt

        # 4. Filename-based timestamp detection (ONLY for genuine client filenames, NEVER server paths)
        if original_filename:
            dt, src = parse_date_from_filename(original_filename, return_source=True)
            if dt:
                return (dt, src) if return_source else dt

    except Exception:
        pass

    return (None, None) if return_source else None


def is_older_than_one_year(dt: datetime) -> bool:
    """Checks if a datetime is at least 365 days prior to today."""
    if not dt:
        return False
    try:
        now = datetime.utcnow()
        return (now - dt).days >= 365
    except Exception:
        return False


_EDITING_SOFTWARE_TOKENS = (
    "photoshop",
    "gimp",
    "lightroom",
    "exiftool",
    "snapseed",
    "picsart",
    "canva",
    "remini",
    "pixelmator",
    "affinity",
    "paint.net",
)


def _extract_all_xmp_dates(raw: bytes) -> dict:
    found = {}
    if not raw:
        return found
    try:
        snippet = raw[:131072].decode("utf-8", errors="ignore")
        tags = (
            "xmp:CreateDate",
            "xmp:ModifyDate",
            "photoshop:DateCreated",
            "exif:DateTimeOriginal",
        )
        for tag in tags:
            m = re.search(rf"<{tag}>([^<]+)<", snippet)
            if not m:
                short = tag.split(":", 1)[1]
                m = re.search(
                    rf'(?:\b|exif:|xmp:|photoshop:){short}="([^"]+)"', snippet
                )
            if m:
                dt = _parse_date_string(m.group(1))
                if dt:
                    found[tag] = dt
    except Exception:
        pass
    return found


def inspect_metadata_authenticity(raw_or_path, server_time: datetime = None) -> dict:
    """
    Read-only inspection of EXIF & XMP timestamps and camera/software tags.
    Does NOT claim authenticity from consistent EXIF (EXIF can be edited).
    Flags timestamp inconsistencies, editing software signatures, and missing metadata.
    """
    data = None
    if isinstance(raw_or_path, (bytes, bytearray)):
        data = bytes(raw_or_path)
    elif isinstance(raw_or_path, (str, os.PathLike)) and os.path.exists(
        str(raw_or_path)
    ):
        try:
            with open(str(raw_or_path), "rb") as f:
                data = f.read()
        except Exception:
            data = None

    now_ref = server_time or datetime.utcnow()
    if now_ref.tzinfo is not None:
        now_ref = now_ref.replace(tzinfo=None)

    dto = None
    create_dt = None
    modify_dt = None
    make = None
    model = None
    software = None

    def _clean_text(val):
        if val is None:
            return None
        if isinstance(val, bytes):
            val = val.decode("utf-8", errors="ignore")
        s = str(val).strip("\x00 \t\r\n")
        return s or None

    if data:
        if piexif:
            try:
                ed = piexif.load(data)
                ex = ed.get("Exif") or {}
                z0 = ed.get("0th") or {}
                dto = _parse_date_string(ex.get(piexif.ExifIFD.DateTimeOriginal))
                create_dt = _parse_date_string(ex.get(piexif.ExifIFD.DateTimeDigitized))
                modify_dt = _parse_date_string(z0.get(piexif.ImageIFD.DateTime))
                make = _clean_text(z0.get(piexif.ImageIFD.Make))
                model = _clean_text(z0.get(piexif.ImageIFD.Model))
                software = _clean_text(z0.get(piexif.ImageIFD.Software))
            except Exception:
                pass

        if (
            dto is None
            or create_dt is None
            or modify_dt is None
            or make is None
            or software is None
        ):
            try:
                with Image.open(io.BytesIO(data)) as img:
                    raw_exif = img._getexif() if hasattr(img, "_getexif") else None
                    if raw_exif:
                        dto = dto or _parse_date_string(
                            raw_exif.get(EXIF_TAG_DATETIME_ORIGINAL)
                        )
                        create_dt = create_dt or _parse_date_string(
                            raw_exif.get(EXIF_TAG_DATETIME_DIGITIZED)
                        )
                        modify_dt = modify_dt or _parse_date_string(
                            raw_exif.get(EXIF_TAG_DATETIME)
                        )
                        make = make or _clean_text(raw_exif.get(271))
                        model = model or _clean_text(raw_exif.get(272))
                        software = software or _clean_text(raw_exif.get(305))
            except Exception:
                pass

    xmp_dates = _extract_all_xmp_dates(data) if data else {}
    flags = []

    if dto and modify_dt and (dto - modify_dt).total_seconds() > 60:
        flags.append("ModifyDate precedes DateTimeOriginal")

    if dto and create_dt and abs((dto - create_dt).total_seconds()) > 60:
        flags.append("DateTimeOriginal differs from DateTimeDigitized")

    if dto:
        if (dto - now_ref).total_seconds() > 86400:
            flags.append("DateTimeOriginal is in the future relative to server time")
        for xtag, xdt in xmp_dates.items():
            if abs((dto - xdt).total_seconds()) > 120:
                flags.append(f"EXIF DateTimeOriginal differs from XMP {xtag}")

    if software:
        sw_low = software.lower()
        for tok in _EDITING_SOFTWARE_TOKENS:
            if tok in sw_low:
                flags.append(f"Editing software tag detected ({software})")
                break

    if dto is None:
        status = "metadata_missing"
    elif flags:
        status = "metadata_inconsistent"
    else:
        status = "metadata_present"

    fmt = lambda d: d.strftime("%Y:%m:%d %H:%M:%S") if d else None
    return {
        "original_exif_date": fmt(dto),
        "create_date": fmt(create_dt),
        "modify_date": fmt(modify_dt),
        "camera_make": make,
        "camera_model": model,
        "software": software,
        "xmp_dates": {k: fmt(v) for k, v in xmp_dates.items()},
        "metadata_status": status,
        "metadata_flags": flags,
        "exif_authenticity_proven": False,
    }
