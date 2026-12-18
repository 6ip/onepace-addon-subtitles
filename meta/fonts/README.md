# Self-hosted fonts

Fonts for families the One Pace repo does not publish. Anything dropped here is
served from `https://6ip.github.io/onepace-addon-subtitles/meta/fonts/` and is
offered to players alongside the subtitles that ask for it.

The resolver tries upstream first and only falls back to this folder, so a file
here never shadows a font One Pace already publishes.

## Naming

Name the file exactly as the family appears in the `.ass`, spaces and capitals
intact:

```
Open Sans Semibold.ttf
#44 Font.ttf
```

If a download declares a different family inside itself, rerun
`python tools/build_font_names.py <clone>` and it will be indexed by the
internal name as well, so either spelling resolves.

## Substitutes

To serve a different family in place of one nobody publishes, add it to
`meta/fonts/font_aliases.json`:

```json
{ "Calibri": "Carlito" }
```

Metric-compatible substitutes (Carlito for Calibri, Caladea for Cambria) keep
the original advance widths, so line breaks and sign positions do not shift.

## Before adding a file

Check that its licence permits redistribution — this folder is published on the
open web, so every file in it is being handed to anyone who asks. Fonts bundled
with Windows, Office or Adobe applications are licensed for use on the machine
they came with, not for serving.
