import io
import piexif
from datetime import datetime, timezone

def write_capture_exif(
    jpeg_bytes: bytes,
    session_id: str,
    stage: str,
    pose_number: int | None,
    captured_at: datetime,        # server receipt time, UTC
    actual_w: int,
    actual_h: int,
    ua_string: str = "",
) -> bytes:
    """
    Add EXIF to a webcam JPEG that has none.
    Forensically honest: declares Make=Imaginary, Model=WebCapture/1.0.
    Does NOT touch JPEG pixel data; inserts an APP1 segment.
    """
    if captured_at is None:
        captured_at = datetime.now(timezone.utc)
    elif captured_at.tzinfo is None:
        captured_at = captured_at.replace(tzinfo=timezone.utc)

    dt_local = captured_at.astimezone().strftime("%Y:%m:%d %H:%M:%S")

    ua_comment = (ua_string or "")[:200]

    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make:            b"Imaginary",
            piexif.ImageIFD.Model:           b"WebCapture/1.0",
            piexif.ImageIFD.Software:        b"Imaginary Capture v1.0",
            piexif.ImageIFD.DateTime:        dt_local.encode("utf-8"),
            piexif.ImageIFD.ImageDescription:
                f"session={session_id};stage={stage};pose={pose_number or 'NA'};res={actual_w}x{actual_h}".encode("utf-8"),
            piexif.ImageIFD.Orientation:     1,     # top-left, no rotation needed
            piexif.ImageIFD.XResolution:     (actual_w, 1),
            piexif.ImageIFD.YResolution:     (actual_h, 1),
            piexif.ImageIFD.ResolutionUnit:  2,     # inches
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal:  dt_local.encode("utf-8"),
            piexif.ExifIFD.DateTimeDigitized: dt_local.encode("utf-8"),
            piexif.ExifIFD.UserComment:
                b"ASCII\0\0\0" + ua_comment.encode("ascii", errors="ignore"),
            piexif.ExifIFD.ExifVersion:       b"0231",
            piexif.ExifIFD.ColorSpace:        1,    # sRGB
            piexif.ExifIFD.PixelXDimension:   int(actual_w),
            piexif.ExifIFD.PixelYDimension:   int(actual_h),
        },
        "GPS":       {},       # NEVER write GPS without explicit consent
        "1st":       {},
        "thumbnail": None,
    }

    try:
        exif_bytes = piexif.dump(exif_dict)
        buf = io.BytesIO()
        piexif.insert(exif_bytes, jpeg_bytes, buf)
        return buf.getvalue()
    except Exception as e:
        # Fallback if insertion encounters header abnormality
        return jpeg_bytes
