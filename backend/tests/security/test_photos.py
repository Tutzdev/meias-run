import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps

from apps.panel.services import photos
from apps.panel.services.photos import InvalidPhoto, process_photo
from tests.support.photos import ORIENTATION_TAG, ROTATE_90, reopen, upload

WIDE = (2000, 1000)


@pytest.fixture
def low_limit(monkeypatch):
    monkeypatch.setattr(photos, "MAX_PIXELS_IN_MEMORY", 1_000_000)


@pytest.mark.parametrize(("file_format", "options"), [("PNG", {}), ("JPEG", {"progressive": True})])
def test_a_tiny_file_that_would_fill_the_memory_is_refused(low_limit, file_format, options):
    with pytest.raises(InvalidPhoto, match="grande demais"):
        process_photo(upload(Image.new("RGB", WIDE), file_format, **options))


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
@pytest.mark.parametrize("lossless", [True, False])
def test_a_huge_webp_is_refused_before_it_is_opened(monkeypatch, mode, lossless):
    small, huge = Image.new(mode, (1000, 1000)), Image.new(mode, (1001, 1000))
    monkeypatch.setattr(photos, "MAX_PIXELS_WEBP", 1_000_000)
    assert process_photo(upload(small, "WEBP", lossless=lossless))
    monkeypatch.setattr(Image, "open", lambda *args, **options: pytest.fail("opened"))

    with pytest.raises(InvalidPhoto, match="grande demais"):
        process_photo(upload(huge, "WEBP", lossless=lossless))


def test_a_webp_with_an_unknown_layout_is_refused():
    with pytest.raises(InvalidPhoto):
        process_photo(SimpleUploadedFile("foto.webp", b"RIFF\x20\x00\x00\x00WEBPJUNK" + bytes(40)))


def test_a_big_phone_photo_is_still_accepted_because_it_is_reduced_while_it_opens(low_limit):
    assert reopen(process_photo(upload(Image.new("RGB", WIDE)))).size == (1200, 600)


def test_a_photo_is_only_turned_after_it_is_small(monkeypatch):
    sizes = []
    turn = ImageOps.exif_transpose

    def spy(image, **options):
        sizes.append(image.size)
        return turn(image, **options)

    monkeypatch.setattr(photos.ImageOps, "exif_transpose", spy)
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = ROTATE_90

    result = reopen(process_photo(upload(Image.new("RGBA", WIDE), "PNG", exif=exif)))

    assert sizes == [(1200, 600)]
    assert result.size == (600, 1200)
