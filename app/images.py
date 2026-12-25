import uuid
from io import BytesIO

from PIL import Image, ImageOps

from app import config

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 60_000_000


def clean_image(upload, keep_alpha=False):
    """Return the upload as a fresh, upright image without any metadata (incl. GPS)."""
    raw = upload.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("too_big")
    try:
        img = Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"])  # checks the content
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("too many pixels")
        img.draft("RGB", (1600, 1600))
        img = ImageOps.exif_transpose(img).convert("RGBA")
        img.thumbnail((1600, 1600))
    except Exception as e:  # Pillow raises many types on broken files
        raise ValueError("bad_image") from e
    # A new image carries no metadata.
    clean = Image.new("RGBA" if keep_alpha else "RGB", img.size, (255, 255, 255, 0) if keep_alpha else "white")
    clean.paste(img, mask=None if keep_alpha else img.getchannel("A"))
    out = BytesIO()
    if keep_alpha:
        clean.save(out, "PNG")
    else:
        clean.save(out, "JPEG", quality=85)
    return out.getvalue()


def store(company_id, data, suffix):
    path = f"files/{company_id}/{uuid.uuid4().hex}.{suffix}"
    target = config.DATA_DIR / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return path


def remove(path):
    if path:
        (config.DATA_DIR / path).unlink(missing_ok=True)
