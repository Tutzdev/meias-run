# Brand

## Idea

Two socks, one in front of the other, make the M of Meias Run. The two stripes on the cuffs are the detail to remember. Everything leans forward, like someone running.

## Files in `frontend/static/brand/`

| File | Use |
| --- | --- |
| `logo.svg` | White or light background |
| `logo-branco.svg` | Blue or navy background |
| `simbolo.svg` | The M alone, when the name is already nearby |
| `favicon.svg` | Browser tab |
| `apple-touch-icon.png`, `icon-192.png`, `icon-512.png` | Phone home screen. Full-bleed square, the system rounds the corners |
| `og.png` | Link preview, 1200x630 |

Letters are converted to paths, so no file depends on a font.

## Colours

Defined once in `frontend/styles/main.css`.

| Token | Value | Use |
| --- | --- | --- |
| `azul` | `#1d5cff` | Home page opening |
| `pista` | `#0c2a6e` | Buttons, footer |
| `tinta` | `#0a1534` | Text |
| `listra` | `#7ab8ff` | Details on navy |
| `ceu`, `lagoa`, `nevoa`, `gelo` | light blues | Behind the products |

## Type

Sofia Sans Extra Condensed italic for headlines and prices, Sofia Sans for everything else. Both are served from the site, under the Open Font License.

## Knitted socks

`frontend/tools/knit/` draws each sock stitch by stitch and exports transparent layers: silhouette, pattern and shade. `catalog/_sock.html` stacks them in an SVG and fills them with the colours of the product, so any pair of colours works without a new image:

```django
{% include "catalog/_sock.html" with colorway=colorway size="large" uid="-capa" %}
```

`size` is `small` or `large`. The same colorway twice on one page needs a different `uid`, so SVG ids stay unique.

To draw the layers again:

```bash
pip install -r frontend/tools/knit/requirements.txt
python frontend/tools/knit/export.py
```
