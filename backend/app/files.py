"""Checks an uploaded file and removes hidden details such as the GPS position in a photo."""
import io
from datetime import datetime, timezone

from PIL import Image, ImageCms, ImageOps

MAX_BYTES = {"photo": 12_000_000, "voice": 8_000_000}
Image.MAX_IMAGE_PIXELS = 60_000_000


class BadFile(Exception):
    pass


def clean_photo(data: bytes) -> dict:
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("JPEG", "PNG", "WEBP"):
            raise BadFile("photo_type_not_supported")
        if img.width * img.height > Image.MAX_IMAGE_PIXELS:
            raise BadFile("photo_too_large")
        exif = img.getexif()
        taken = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        profile = img.info.get("icc_profile")
        img = ImageOps.exif_transpose(img)
        if profile and img.mode in ("RGB", "L"):
            try:
                img = ImageCms.profileToProfile(img, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                                ImageCms.createProfile("sRGB"), outputMode="RGB")
            except (ImageCms.PyCMSError, OSError):
                pass  # a broken colour profile is no reason to lose the photo
        img = img.convert("RGB")
    except BadFile:
        raise
    except Exception as e:
        raise BadFile("photo_not_readable") from e
    if min(img.size) < 200:
        raise BadFile("photo_too_small")
    # Copy only the pixels into a new file. Nothing else from the original is carried over.
    out, plain = io.BytesIO(), Image.new("RGB", img.size)
    plain.paste(img)
    plain.save(out, "JPEG", quality=92)
    return {"data": out.getvalue(), "mime": "image/jpeg", "ext": "jpg", "width": img.width, "height": img.height,
            "taken": _exif_time(taken)}


def _exif_time(value) -> datetime | None:
    try:  # EXIF has no time zone; growers in the pilot are all in India
        return datetime.strptime(str(value) + "+0530", "%Y:%m:%d %H:%M:%S%z").astimezone(timezone.utc)
    except ValueError:
        return None


def check_voice(data: bytes) -> dict:
    if data[:4] == b"\x1aE\xdf\xa3":
        mime, ext = "audio/webm", "webm"
    elif data[:4] == b"OggS":
        mime, ext = "audio/ogg", "ogg"
    elif data[4:8] == b"ftyp":
        mime, ext = "audio/mp4", "m4a"
    else:
        raise BadFile("voice_type_not_supported")
    if b"\xa9xyz" in data or b"com.apple.quicktime.location" in data:
        raise BadFile("voice_holds_location")
    return {"data": data, "mime": mime, "ext": ext, "width": None, "height": None, "taken": None}
