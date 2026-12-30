from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_PIXELS_IN_MEMORY = 16_000_000
MAX_PIXELS_WEBP = 8_000_000
MAX_SIDE = 1200
WEBP_QUALITY = 82
ACCEPTED_FORMATS = ("JPEG", "PNG", "WEBP")
WEBP_HEADER_BYTES = 30
WEBP_SIDE_MASK = 0x3FFF
DECODE_ERRORS = (OSError, SyntaxError, ValueError, Image.DecompressionBombError)

TOO_HEAVY = "Esta foto é pesada demais. O limite é 8 MB."
TOO_LARGE = "Esta foto é grande demais. Tire outra com menos resolução."
UNREADABLE = "Não consegui abrir este arquivo. Envie uma foto JPG, PNG ou WebP."


class InvalidPhoto(Exception):
    pass


def process_photo(upload: UploadedFile) -> ContentFile:
    if upload.size > MAX_UPLOAD_BYTES:
        raise InvalidPhoto(TOO_HEAVY)

    # O WebP ocupa a memória inteira já ao abrir, então o tamanho é lido antes.
    if _webp_pixels(upload) > MAX_PIXELS_WEBP:
        raise InvalidPhoto(TOO_LARGE)

    try:
        with Image.open(upload, formats=ACCEPTED_FORMATS) as image:
            if image.width * image.height > _pixel_limit(image):
                raise InvalidPhoto(TOO_LARGE)

            content = _to_webp(image)
    except DECODE_ERRORS as error:
        raise InvalidPhoto(UNREADABLE) from error

    return ContentFile(content, name=f"{uuid4().hex}.webp")


def delete_after_commit(name: str) -> None:
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


def _webp_pixels(upload: UploadedFile) -> int:
    header = upload.read(WEBP_HEADER_BYTES)
    upload.seek(0)

    if header[:4] != b"RIFF" or header[8:12] != b"WEBP":
        return 0

    match header[12:16]:
        case b"VP8X":
            return (_little(header[24:27]) + 1) * (_little(header[27:30]) + 1)
        case b"VP8L":
            sides = _little(header[21:25])
            return ((sides & WEBP_SIDE_MASK) + 1) * ((sides >> 14 & WEBP_SIDE_MASK) + 1)
        case b"VP8 ":
            return (_little(header[26:28]) & WEBP_SIDE_MASK) * (_little(header[28:30]) & WEBP_SIDE_MASK)
        case _:
            raise InvalidPhoto(UNREADABLE)


def _little(content: bytes) -> int:
    return int.from_bytes(content, "little")


def _pixel_limit(image: Image.Image) -> int:
    # Só o JPEG comum é reduzido enquanto abre. Os outros ocupam a memória inteira antes de encolher.
    opens_reduced = image.format == "JPEG" and "progressive" not in image.info
    return MAX_PIXELS if opens_reduced else min(MAX_PIXELS, MAX_PIXELS_IN_MEMORY)


def _to_webp(image: Image.Image) -> bytes:
    color_profile = image.info.get("icc_profile") if image.mode in ("RGB", "RGBA") else None
    image.draft("RGB", (MAX_SIDE, MAX_SIDE))

    image.thumbnail((MAX_SIDE, MAX_SIDE))
    photo = ImageOps.exif_transpose(image)
    photo = photo.convert("RGBA" if photo.has_transparency_data else "RGB")

    output = BytesIO()
    photo.save(output, "WEBP", quality=WEBP_QUALITY, icc_profile=color_profile, exif=b"")
    return output.getvalue()
