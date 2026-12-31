from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

ORIENTATION_TAG = 0x0112
ROTATE_90 = 6


def upload(image, file_format="JPEG", name="foto.jpg", **options):
    buffer = BytesIO()
    image.save(buffer, file_format, **options)
    return SimpleUploadedFile(name, buffer.getvalue())


def reopen(content):
    return Image.open(BytesIO(content.read()))
