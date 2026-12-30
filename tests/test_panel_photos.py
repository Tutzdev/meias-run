from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from panel.services import photos
from panel.services.photos import InvalidPhoto, process_photo

ORIENTATION_TAG = 0x0112
CAMERA_TAG = 0x010F
ROTATE_90 = 6


def upload(image, file_format="JPEG", name="foto.jpg", **options):
    buffer = BytesIO()
    image.save(buffer, file_format, **options)
    return SimpleUploadedFile(name, buffer.getvalue())


def reopen(content):
    return Image.open(BytesIO(content.read()))


@pytest.mark.parametrize("file_format", ["JPEG", "PNG", "WEBP"])
def test_accepted_formats_become_a_small_webp_with_a_random_name(file_format):
    content = process_photo(upload(Image.new("RGB", (3000, 2000), "navy"), file_format, name="minha foto.jpg"))

    result = reopen(content)
    assert result.format == "WEBP"
    assert result.size == (1200, 800)
    assert "minha" not in content.name
    assert content.name.endswith(".webp")


def test_a_small_photo_is_not_enlarged():
    assert reopen(process_photo(upload(Image.new("RGB", (300, 400))))).size == (300, 400)


def test_a_sideways_phone_photo_is_turned_and_loses_its_metadata():
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = ROTATE_90
    exif[CAMERA_TAG] = "Celular do dono"

    result = reopen(process_photo(upload(Image.new("RGB", (800, 600)), exif=exif)))

    assert result.size == (600, 800)
    assert not result.getexif()


def test_transparency_survives():
    result = reopen(process_photo(upload(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), "PNG")))

    assert result.mode == "RGBA"


@pytest.mark.parametrize(
    "content",
    [
        b"<?php echo 1;",
        b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
        b"\xff\xd8\xff\xe0 not really a jpeg",
    ],
)
def test_a_file_that_is_not_a_photo_is_refused(content):
    with pytest.raises(InvalidPhoto):
        process_photo(SimpleUploadedFile("foto.jpg", content, content_type="image/jpeg"))


def test_a_cut_photo_is_refused():
    whole = upload(Image.effect_noise((600, 600), 80)).read()

    with pytest.raises(InvalidPhoto):
        process_photo(SimpleUploadedFile("foto.jpg", whole[: len(whole) // 2]))


def test_a_real_image_of_another_format_is_refused():
    with pytest.raises(InvalidPhoto):
        process_photo(upload(Image.new("RGB", (20, 20)), "GIF"))


def test_a_heavy_file_is_refused(monkeypatch):
    monkeypatch.setattr(photos, "MAX_UPLOAD_BYTES", 10)

    with pytest.raises(InvalidPhoto, match="8 MB"):
        process_photo(upload(Image.new("RGB", (100, 100))))


def test_an_image_with_too_many_pixels_is_refused_before_decoding(monkeypatch):
    monkeypatch.setattr(photos, "MAX_PIXELS", 100)

    with pytest.raises(InvalidPhoto, match="grande demais"):
        process_photo(upload(Image.new("RGB", (100, 100)), "PNG"))


def test_a_decompression_bomb_is_refused(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)

    with pytest.raises(InvalidPhoto):
        process_photo(upload(Image.new("RGB", (100, 100)), "PNG"))
