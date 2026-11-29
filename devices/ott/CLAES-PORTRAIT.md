# Claes portrait panel asset

`claes.png` is the 32 x 32 RGBA portrait supplied by Robert Agthe for the OTT
device header. It is kept unchanged and pinned by SHA-256 in `portrait.py`.
The builder decodes this exact PNG with the Python standard library, downsamples
it to a 16 x 16 indexed image, and embeds the resulting palette and bitmap in
the SkSL source. The device therefore has no external image dependency.

The portrait is intentionally small and color-reduced because the complete
device chain panel is only 212 physical pixels high. Alpha is preserved during
downsampling and palette construction. `portrait.py` fails closed if the asset,
dimensions, PNG mode or encoding changes.

The adjacent `OVER THE TOP` title is deterministic code-native lettering in
`panel.sksl`. It does not depend on an installed font and renders consistently
with the host shader. The title and portrait occupy the header's left section;
native controls remain outside that region.

Glyphs are maintained as seven explicit five-bit rows, then packed by
`titleRows()` using exact float32 arithmetic. Do not hand-calculate opaque
packed constants: the first header version had incorrect rows in O/V/R/T/H/P.
`test_rendered_title_matches_readable_glyph_masks` now executes the actual SkSL
and compares every character cell against independent readable pixel fixtures.
The slight row-dependent slant is intentional. To inspect the full header:

```powershell
.\.venv\Scripts\python.exe devices\ott\render_title_preview.py
```

The output is `devices/ott/build/title-preview.png` at 200% scale.

An AI upscale was evaluated during development and rejected because the tiny
source did not contain enough identity detail and the result baked a checkerboard
into an opaque RGB image. The production device uses only the supplied portrait.
