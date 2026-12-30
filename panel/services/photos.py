from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_SIDE = 1200
WEBP_QUALITY = 82
ACCEPTED_FORMATS = ("JPEG", "PNG", "WEBP")
DECODE_ERRORS = (OSError, SyntaxError, ValueError, Image.DecompressionBombError)

TOO_HEAVY = "Esta foto é pesada demais. O limite é 8 MB."
TOO_LARGE = "Esta foto é grande demais. Tire outra com menos resolução."
UNREADABLE = "Não consegui abrir este arquivo. Envie uma foto JPG, PNG ou WebP."


class InvalidPhoto(Exception):
    pass


def process_photo(upload: UploadedFile) -> ContentFile:
    if upload.size > MAX_UPLOAD_BYTES:
        raise InvalidPhoto(TOO_HEAVY)

    try:
        with Image.open(upload, formats=ACCEPTED_FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise InvalidPhoto(TOO_LARGE)

            content = _to_webp(image)
    except DECODE_ERRORS as error:
        raise InvalidPhoto(UNREADABLE) from error

    return ContentFile(content, name=f"{uuid4().hex}.webp")


def delete_after_commit(name: str) -> None:
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


def _to_webp(image: Image.Image) -> bytes:
    color_profile = image.info.get("icc_profile") if image.mode in ("RGB", "RGBA") else None
    image.draft("RGB", (MAX_SIDE, MAX_SIDE))

    photo = ImageOps.exif_transpose(image)
    photo.thumbnail((MAX_SIDE, MAX_SIDE))
    photo = photo.convert("RGBA" if photo.has_transparency_data else "RGB")

    output = BytesIO()
    photo.save(output, "WEBP", quality=WEBP_QUALITY, icc_profile=color_profile, exif=b"")
    return output.getvalue()
