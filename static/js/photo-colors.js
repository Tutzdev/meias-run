const WIDTH = 60;
const HEIGHT = 75;
const BUCKET = 32;
const BACKGROUND_DISTANCE = 55;
const ACCENT_DISTANCE = 90;
const MIN_SOCK_SHARE = 0.08;
const MIN_ACCENT_SHARE = 0.04;

export async function readSockColors(file) {
  const pixels = await readPixels(file);
  const background = average(pixels.filter(({ x, y }) => isCorner(x, y)));
  const different = pixels.filter((pixel) => distance(pixel, background) > BACKGROUND_DISTANCE);
  const sock = different.length > pixels.length * MIN_SOCK_SHARE ? different : pixels.filter(isCentral);
  const groups = groupByColor(sock);
  const [base] = groups;
  const accent = groups.find(
    (group) => distance(group, base) > ACCENT_DISTANCE && group.size > sock.length * MIN_ACCENT_SHARE,
  );

  return { base: toHex(base), accent: toHex(accent ?? base) };
}

async function readPixels(file) {
  const bitmap = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;

  const context = canvas.getContext("2d");
  context.fillStyle = "white";
  context.fillRect(0, 0, WIDTH, HEIGHT);
  context.drawImage(bitmap, 0, 0, WIDTH, HEIGHT);

  const { data } = context.getImageData(0, 0, WIDTH, HEIGHT);

  return Array.from({ length: WIDTH * HEIGHT }, (_, index) => ({
    x: index % WIDTH,
    y: Math.floor(index / WIDTH),
    red: data[index * 4],
    green: data[index * 4 + 1],
    blue: data[index * 4 + 2],
  }));
}

function groupByColor(pixels) {
  const buckets = new Map();

  for (const pixel of pixels) {
    const key = bucketOf(pixel);
    buckets.set(key, (buckets.get(key) ?? []).concat(pixel));
  }

  return [...buckets.values()]
    .map((members) => ({ ...average(members), size: members.length }))
    .sort((first, second) => second.size - first.size);
}

function bucketOf({ red, green, blue }) {
  return [red, green, blue].map((channel) => Math.floor(channel / BUCKET)).join();
}

function average(pixels) {
  const mean = (channel) => Math.round(pixels.reduce((sum, pixel) => sum + pixel[channel], 0) / pixels.length);
  return { red: mean("red"), green: mean("green"), blue: mean("blue") };
}

function distance(first, second) {
  return Math.hypot(first.red - second.red, first.green - second.green, first.blue - second.blue);
}

function isCorner(x, y) {
  return (x < WIDTH / 8 || x >= WIDTH * (7 / 8)) && (y < HEIGHT / 8 || y >= HEIGHT * (7 / 8));
}

function isCentral({ x, y }) {
  return Math.abs(x - WIDTH / 2) < WIDTH / 4 && Math.abs(y - HEIGHT / 2) < HEIGHT / 4;
}

function toHex({ red, green, blue }) {
  return `#${[red, green, blue].map((channel) => channel.toString(16).padStart(2, "0")).join("")}`;
}
