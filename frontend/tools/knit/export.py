from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
from sock import TOPS, Sock

STATIC = Path(__file__).resolve().parents[2] / "static" / "knit"
PATTERNS = ("stripes", "blocks", "argyle", "dots")
SIZES = {"small": 2, "large": 4}
SCENES = {
    "corrida-listras": ("high", "#fbfbfd", "#0c2a6e", "stripes"),
    "corrida-bolinhas": ("mid", "#7ab8ff", "#ffffff", "dots"),
    "numero": ("high", "#1d5cff", "#ffffff", "stripes"),
}


def export_layers(job: tuple[str, str]) -> None:
    size, height = job
    sock = Sock(height, SIZES[size])
    folder = STATIC / size / height
    folder.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sock.shade(), "RGBA").save(folder / "shade.webp", quality=72, method=6, alpha_quality=78)
    _save_mask(sock.silhouette(), folder / "body.webp")

    for pattern in PATTERNS:
        _save_mask(sock.accent(pattern), folder / f"{pattern}.webp")


def export_scene(name: str) -> None:
    height, base, accent, pattern = SCENES[name]
    sock = Sock(height, 4)
    mask = sock.accent(pattern)[..., None]
    shade = sock.shade()
    alpha = shade[..., 3:] / 255
    color = (_rgb(base) * (1 - mask) + _rgb(accent) * mask) * (1 - alpha) + shade[..., :3] * alpha
    image = Image.fromarray(np.dstack([color, sock.silhouette() * 255]).clip(0, 255).astype(np.uint8), "RGBA")
    scale = image.width / 240
    image = image.crop((round(48 * scale), round((TOPS[height] - 6) * scale), round(228 * scale), round(296 * scale)))
    image.save(STATIC / f"{name}.webp", quality=80, method=6)


def _save_mask(mask: np.ndarray, path: Path) -> None:
    soft = gaussian_filter(mask, 0.35)
    white = np.full((*mask.shape, 4), 255, np.uint8)
    white[..., 3] = (soft * 255).clip(0, 255)
    Image.fromarray(white, "RGBA").save(path, quality=60, method=6, alpha_quality=80)


def _rgb(color: str) -> np.ndarray:
    return np.array([int(color[index : index + 2], 16) for index in (1, 3, 5)], float)


if __name__ == "__main__":
    STATIC.mkdir(parents=True, exist_ok=True)

    with ProcessPoolExecutor(4) as pool:
        list(pool.map(export_layers, product(SIZES, TOPS)))
        list(pool.map(export_scene, SCENES))
