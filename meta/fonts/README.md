# Self-hosted fonts

Fonts for families not included in the One Pace repo. Files here are served from `https://raw.githubusercontent.com/6ip/onepace-addon-subtitles/main/meta/fonts/` as fallbacks for subtitle tracks.

The resolver checks upstream fonts first, so files here never override them.

## Naming

Keep the original filenames, including role tags:

```text
DFTegakiMakotoStd-W3(ED21).otf
brush-tipTerrence-Mod(OP28).otf
GOODDP__.TTF
```

`tools/build_font_names.py` reads the family name stored inside each font, so filenames don't need to match.

Run it after adding or removing fonts:

```bash
python tools/build_font_names.py <path-to-one-pace-public-subtitles>
```

It also warns about fonts that aren't used by any track.

## Subsetting

`tools/subset_fonts.py` removes unused characters to reduce font sizes. It keeps Latin characters, punctuation and kana as well.

```bash
python tools/subset_fonts.py            # subset fonts
python tools/subset_fonts.py --check    # check character coverage
```

Original fonts are kept in `meta/fonts/_full/` (gitignored), and each run uses those originals.

Run it again after rebuilding subtitles, as new characters may have been added. Use `--check` to verify coverage.

## Substitutes

Add aliases to `meta/fonts/font_aliases.json`:

```json
{ "Calibri": "Carlito" }
```

Metric-compatible fonts preserve character widths. Other alternatives may shift text slightly (e.g. Scoutie Sans for Candara).

Aliases can also point to fonts in this folder. For example, `Kozuka Gothic Pr6N B` uses `GOODDP__.TTF`, which declares itself as `Kozuka Gothic Pro B`.

## Before adding a font

Check that its licence allows redistribution. Fonts included with Windows, Office or Adobe products generally aren't licensed for redistribution.