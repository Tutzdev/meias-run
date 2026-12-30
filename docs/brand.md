# Brand

## Idea

A tube sock has stripes. A running track has lanes. The symbol is both: two cuff stripes on top, and a sock whose body is three lanes going round the bend at the heel. The lanes share one centre and one width, like a real track.

The wordmark is set in Anybody, a variable font. Letters start narrow at the "M" and end wide at the "n", like elastic being pulled. The capitals are as tall as the body of the sock, so the cuff stripes rise above the text next to the dot of the "i".

## Files in `static/brand/`

| File | Use |
| --- | --- |
| `logo.svg` | Header and any light background |
| `logo-branco.svg` | Blue or navy background |
| `simbolo.svg` | The mark alone, when the name is already nearby |
| `favicon.svg` | Browser tab. Redrawn with one lane so it survives 16px |
| `apple-touch-icon.png`, `icon-192.png`, `icon-512.png` | Phone home screen. Full-bleed square, the system rounds the corners |
| `og.png` | Link preview, 1200x630 |

Letters are converted to paths, so no file depends on a font.

## Rules

- Keep the logo at 24px high or more. Below that use `favicon.svg`.
- Leave free space around the logo of at least the height of the two stripes together.
- On photos or other colours, use the symbol in one colour: navy `#121c4a` or white.
- Yellow `#ffc83d` belongs to the stripes. It is never the colour of the sock body or of the name.
- Do not tilt, outline or stretch the logo. The stretch is already in the letters.

## Sock illustration

`catalog/_sock.html` draws the product when there is no photo:

```django
{% include "catalog/_sock.html" with colorway=colorway %}
```

The same colorway twice on one page needs a different `uid` in each include, so SVG ids stay unique:

```django
{% include "catalog/_sock.html" with colorway=colorway uid="-capa" %}
```

Every sock has the same viewBox and the foot in the same place. Only the leg grows. Shade, ribbing and seams are transparent navy or white, so any pair of colours works.

Parts that can be animated: `meia-corpo`, `meia-cano`, `meia-listras` (one path per stripe), `meia-calcanhar`, `meia-ponta`, `meia-estampa`.
