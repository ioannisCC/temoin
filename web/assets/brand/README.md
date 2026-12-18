# Témoin brand files

Built from `Témoin brand kit Le o.md` (board 17, "Le o"). Colours: paper #F5F4F2, blue #0A43B0, warm grey #E6E6DC.

| File | What | Source |
| --- | --- | --- |
| seal-o.svg | Seal-o, 9 stripes, blue | Kit's seal-o.svg, unchanged |
| seal-o-paper.svg | Seal-o, 9 stripes, paper fill (for blue grounds) | seal-o.svg, fill #F5F4F2 |
| seal-o-small.svg | Seal-o, 5 stripes (wordmark 72–124 px wide) | seal-o.svg with 5 bars 11 tall at y = 4, 24, 44, 64, 84 |
| icon-rounded.svg | App icon, rounded tile (rx 28) | Kit's icon-rounded.svg, unchanged |
| icon-square.svg | App icon, square tile | icon-rounded.svg with rx="0" |
| favicon.svg | Favicon, 32 grid, 5 stripes | Kit's favicon.svg, unchanged |
| temoin-blue.svg | Wordmark, blue, outlines only | Fraunces outlines + seal-o geometry (see below) |
| temoin-paper.svg | Wordmark, paper fill (for blue grounds) | Same outlines, fill #F5F4F2 |
| temoin-blue-1200.png | Wordmark 1200 × 278, transparent | temoin-blue.svg via rsvg-convert |
| favicon.ico | 16, 32, 48 px | favicon.svg via rsvg-convert, packed with Pillow |
| apple-touch-icon.png | 180 × 180 | icon-square.svg |
| icon-192.png, icon-512.png | Web app icons | icon-square.svg |
| icon-1024.png | Master icon, transparent corners | icon-rounded.svg |

Launch images are in `launch/`: ph-logo.png (240, icon-square.svg, full bleed), og-image.png (1200 × 630), github-preview.png (1280 × 640), x-header.png (1500 × 500, temoin-paper.svg 600 px wide, centred on blue). The cards are rendered in Chrome with Fraunces 700 and Instrument Sans 600 from Google Fonts.

## How the wordmark was built

- "tém" and "in" set in Fraunces Bold, instanced at wght 700, opsz 144, SOFT 0, WONK 0 (Google Fonts' variable Fraunces), shaped with HarfBuzz (kerning on), letter-spacing −0.01 em after every letter, then converted to outlines.
- The o is replaced by the seal-o at the mockup's scale: seal unit 0.0056 em, so the disc is 0.5376 em and the box 0.56 em wide with 0.035 em on each side.
- The disc's bottom sits on Fraunces's o overshoot line (−0.01 em). The line is shortened from y −14 to y −8.43 (seal units) so the dot's centre is level with the i's dot centre (0.586 em above the baseline). The disc, cut and dot radius are unchanged.
- The stripes are drawn as exact paths (straight edges plus circle arcs), not with a clip path. The file has no text and no font reference.
- The viewBox is tight to the ink (UPM 2000 units, y down). Clear space is not included: leave space equal to the disc's diameter around the wordmark.
- The wordmark is 2.97 × its font size wide.
