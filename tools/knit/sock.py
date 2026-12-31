from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.interpolate import PchipInterpolator, griddata
from scipy.ndimage import distance_transform_edt, gaussian_filter

VIEW_WIDTH = 240
VIEW_HEIGHT = 320
WALES = 32
COURSE = 2.0
LIGHT = np.array([-0.5, -0.62, 0.78])

FOOT = (
    ((64, 184), (126, 178)),
    ((58, 206), (127, 195)),
    ((53, 230), (134, 210)),
    ((58, 254), (145, 221)),
    ((78, 271), (158, 230)),
    ((108, 278), (174, 238)),
    ((140, 283), (191, 246)),
)
TOE_CENTER = np.array([186.0, 268.0])
TOE_FORWARD = np.array([0.952, 0.306])
TOE_UP = np.array([0.306, -0.952])
TOPS = {"low": 146, "mid": 84, "high": 14}


@dataclass(frozen=True)
class Sock:
    height: str
    scale: float

    @property
    def shape(self) -> tuple[int, int]:
        return round(VIEW_HEIGHT * self.scale), round(VIEW_WIDTH * self.scale)

    @property
    def top(self) -> float:
        return TOPS[self.height]

    @cached_property
    def grid(self) -> tuple[np.ndarray, np.ndarray]:
        rows, columns = self.shape
        y, x = np.mgrid[0:rows, 0:columns]
        return (x + 0.5) / self.scale, (y + 0.5) / self.scale

    @cached_property
    def edges(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        leg = [((62, self.top), (132, self.top)), ((63, (self.top + 184) / 2), (130, (self.top + 178) / 2))]
        pairs = np.array([*leg, *FOOT, *_toe_pairs()], dtype=float)
        middle = pairs.mean(axis=1)
        length = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(middle, axis=0).T))])
        s = np.linspace(0, length[-1], 420)
        back = PchipInterpolator(length, pairs[:, 0])(s)
        front = PchipInterpolator(length, pairs[:, 1])(s)
        return s, _smooth(back), _smooth(front)

    @cached_property
    def coordinates(self) -> tuple[np.ndarray, np.ndarray]:
        s, back, front = self.edges
        t = np.linspace(-0.12, 1.12, 80)
        points = back[:, None] + (front - back)[:, None] * t[None, :, None]
        bow = 4 * np.sin(np.pi * np.clip(t, 0, 1)) * np.exp(-s / 30)[:, None]
        points[..., 1] += bow
        s_grid, t_grid = np.meshgrid(s, t, indexing="ij")
        x, y = self.grid
        sources = points.reshape(-1, 2)
        along = griddata(sources, s_grid.ravel(), (x, y), "linear", fill_value=np.nan)
        across = griddata(sources, t_grid.ravel(), (x, y), "linear", fill_value=np.nan)
        return along, across

    @cached_property
    def outline(self) -> np.ndarray:
        s, back, front = self.edges
        t = np.linspace(0, 1, 30)
        opening = np.stack([back[0, 0] + (front[0, 0] - back[0, 0]) * t, back[0, 1] + 4 * np.sin(np.pi * t)], 1)
        return np.concatenate([opening, front, back[::-1]])

    @cached_property
    def body(self) -> np.ndarray:
        return _fill(self.outline, self.shape, self.scale)

    @cached_property
    def lining(self) -> np.ndarray:
        s, back, front = self.edges
        t = np.linspace(0, 1, 30)
        x = back[0, 0] + (front[0, 0] - back[0, 0]) * t
        rim = np.stack([x, self.top - 3.4 * np.sin(np.pi * t)], 1)
        lip = np.stack([x, self.top + 6 * np.sin(np.pi * t)], 1)
        return _fill(np.concatenate([rim, lip[::-1]]), self.shape, self.scale) * (1 - self.body)

    @cached_property
    def heel(self) -> np.ndarray:
        x, y = self.grid
        return self._soft(43 - np.hypot(x - 50, y - 248))

    @cached_property
    def toe(self) -> np.ndarray:
        x, y = self.grid
        return self._soft((x - 186) * 0.93 + (y - 270) * 0.36)

    @cached_property
    def cuff(self) -> np.ndarray:
        along, _ = self.coordinates
        return self._soft(24 - np.nan_to_num(along, nan=999))

    @cached_property
    def wale(self) -> np.ndarray:
        _, across = self.coordinates
        x, y = self.grid
        tube = np.arcsin(np.clip(np.nan_to_num(across, nan=0.5) * 2 - 1, -0.985, 0.985)) / np.pi + 0.5
        wales = (0.55 * tube + 0.45 * np.nan_to_num(across, nan=0.5)) * WALES
        pocket = ((x - 50) * 0.72 + (y - 250) * 0.69) / 2.2
        cap = (-(x - 186) * 0.36 + (y - 270) * 0.93) / 2.1
        return self._blend(wales, pocket, cap)

    @cached_property
    def course(self) -> np.ndarray:
        along, _ = self.coordinates
        x, y = self.grid
        rows = np.nan_to_num(along) / COURSE
        pocket = (-(x - 50) * 0.69 + (y - 250) * 0.72) / COURSE
        cap = ((x - 186) * 0.93 + (y - 270) * 0.36) / COURSE
        return self._blend(rows, pocket, cap)

    @cached_property
    def relief(self) -> np.ndarray:
        inside = distance_transform_edt(self.body > 0.5) / self.scale
        puff = 9 * np.sqrt(np.clip(1 - (1 - np.clip(gaussian_filter(inside, 1.2 * self.scale) / 24, 0, 1)) ** 2, 0, 1))
        puff += 3.2 * np.sqrt(np.clip(inside / 3.5, 0, 1))
        stitches = 0.5 * _stitch(self.wale, self.course)
        folds = self._folds()
        seams = 0.55 * (_ridge(self.heel) + _ridge(self.toe)) + 0.8 * _ridge(self.cuff)
        return puff + stitches + self._ribs() + folds + seams

    @cached_property
    def light(self) -> np.ndarray:
        relief = gaussian_filter(self.relief, 0.35 * self.scale / 4)
        slope_y, slope_x = np.gradient(relief, 1 / self.scale)
        normal = np.stack([-slope_x, -slope_y, np.ones_like(relief)], -1)
        normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
        direction = LIGHT / np.linalg.norm(LIGHT)
        key = np.clip(normal @ direction, 0, 1)
        fill = np.clip(normal @ np.array([0.62, 0.1, 0.78]), 0, 1)
        hollow = np.clip(gaussian_filter(self.relief, 1.1 * self.scale) - self.relief, 0, None)
        return 0.86 * key + 0.34 * fill + 0.03 - 0.20 * hollow

    def shade(self) -> np.ndarray:
        level = self.light / np.median(self.light[self.body > 0.9])
        grain = np.random.default_rng(7).normal(0, 1, self.shape)
        level += 0.018 * gaussian_filter(grain, 0.6) * self.body
        dark = np.clip((1.0 - level) * 0.95, 0, 0.8)
        bright = np.clip((level - 1.0) * 0.85, 0, 0.6)
        alpha = np.where(level < 1, dark, bright) * self.body
        rib = 0.5 + 0.5 * np.sin(self.grid[0] * 2 * np.pi / 5.4)
        alpha = np.maximum(alpha, self.lining * (0.5 + 0.14 * rib))
        tone = np.where((level < 1) | (self.lining > 0.3), 0.0, 1.0)
        layer = np.zeros((*self.shape, 4))
        layer[..., 0] = tone * 255 + (1 - tone) * 16
        layer[..., 1] = tone * 255 + (1 - tone) * 12
        layer[..., 2] = tone * 250 + (1 - tone) * 34
        layer[..., 3] = alpha * 255
        return layer.clip(0, 255).astype(np.uint8)

    def silhouette(self) -> np.ndarray:
        return np.clip(self.body + self.lining, 0, 1)

    def accent(self, pattern: str) -> np.ndarray:
        parts = {
            "stripes": self._stripes,
            "blocks": lambda: np.maximum.reduce([self.heel, self.toe, self.cuff]),
            "argyle": lambda: self._on_tube(self._argyle()),
            "dots": lambda: self._on_tube(self._dots()),
        }
        mask = parts[pattern]() * self.body
        return np.maximum(mask, self.lining) if pattern == "blocks" else mask

    def _stripes(self) -> np.ndarray:
        rows = np.floor(np.nan_to_num(self.coordinates[0], nan=999) / COURSE)
        first = 15 if self.height != "low" else 13
        width = 4 if self.height != "low" else 2
        second = first + width + 2
        inside = (rows >= first) & (rows < first + width) | (rows >= second) & (rows < second + width)
        return inside * 1.0

    def _on_tube(self, pattern: np.ndarray) -> np.ndarray:
        solid = np.maximum.reduce([self.heel, self.toe, self.cuff])
        return np.where(solid > 0.5, solid, pattern)

    def _argyle(self) -> np.ndarray:
        u, v = np.floor(self.wale) + 0.5, np.floor(self.course) + 0.5
        across, along = (u - 16) / 16, v / 20
        return (np.abs((across + 0.5) % 1 - 0.5) + np.abs((along + 0.5) % 1 - 0.5) < 0.5) * 1.0

    def _dots(self) -> np.ndarray:
        u, v = np.floor(self.wale) + 0.5, np.floor(self.course) + 0.5
        row = np.floor(v / 9)
        across = (u - 16 + 5 * (row % 2)) % 10 - 5
        along = v % 9 - 4.5
        return (np.hypot(across, along) < 2.5) * 1.0

    def _ribs(self) -> np.ndarray:
        wave = np.tanh(1.8 * np.sin(self.wale * 2 * np.pi / 4))
        along = np.nan_to_num(self.coordinates[0])
        plain = np.maximum.reduce([self.heel, self.toe])
        leg = np.clip((150 - along) / 60, 0, 1) if self.height == "high" else 0.6
        return wave * (0.9 * self.cuff + 0.2 * leg * (1 - self.cuff) * (1 - plain))

    def _folds(self) -> np.ndarray:
        x, y = self.grid
        total = np.zeros(self.shape)
        for cx, cy, angle, length, width, depth in (
            (120, 194, -0.10, 22, 3.6, -2.0),
            (116, 204, 0.10, 28, 4.2, 1.8),
            (114, 215, 0.32, 30, 4.2, -1.9),
            (70, 196, 0.30, 16, 5.0, 1.4),
            (178, 256, 0.95, 18, 5.0, -0.9),
            (92, 168, 0.12, 34, 7.0, 0.9),
        ):
            along = (x - cx) * np.cos(angle) + (y - cy) * np.sin(angle)
            side = -(x - cx) * np.sin(angle) + (y - cy) * np.cos(angle) + along**2 / 90
            total += depth * np.exp(-((along / length) ** 2) - (side / width) ** 2)
        return total

    def _soft(self, distance: np.ndarray) -> np.ndarray:
        return np.clip(distance * self.scale / 2 + 0.5, 0, 1)

    def _blend(self, tube: np.ndarray, pocket: np.ndarray, cap: np.ndarray) -> np.ndarray:
        return np.where(self.heel > 0.5, pocket, np.where(self.toe > 0.5, cap, tube))


def _toe_pairs() -> list[tuple[np.ndarray, np.ndarray]]:
    pairs = []

    for angle in np.linspace(0, np.pi / 2 - 0.04, 9):
        tip = TOE_CENTER + TOE_FORWARD * 36 * np.sin(angle) ** 0.9
        side = TOE_UP * 21.5 * np.cos(angle) ** 0.86
        pairs.append((tip - side, tip + side))

    return pairs


def _stitch(wale: np.ndarray, course: np.ndarray) -> np.ndarray:
    side = np.abs((wale % 1) - 0.5) * 2
    leg = np.sin(np.pi * np.clip(side, 0, 1)) ** 0.7
    loop = np.abs(np.sin(np.pi * (course + side * 0.85))) ** 0.8
    return leg * (0.35 + 0.65 * loop)


def _ridge(mask: np.ndarray) -> np.ndarray:
    return 4 * mask * (1 - mask)


def _smooth(curve: np.ndarray) -> np.ndarray:
    result = np.stack([gaussian_filter(curve[:, axis], 3, mode="nearest") for axis in (0, 1)], 1)
    result[0], result[-1] = curve[0], curve[-1]
    return result


def _fill(points: np.ndarray, shape: tuple[int, int], scale: float) -> np.ndarray:
    from PIL import Image, ImageDraw

    factor = 3
    image = Image.new("L", (shape[1] * factor, shape[0] * factor))
    ImageDraw.Draw(image).polygon([tuple(point * scale * factor) for point in points], fill=255)
    return np.asarray(image.resize((shape[1], shape[0]), Image.LANCZOS)) / 255
