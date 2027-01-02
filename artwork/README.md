# Belleprose icon

[Belleprose.png](Belleprose.png) is the original transparent PNG from the built-in image generation tool. Its ivory peacock quill and gilt border draw on Belle Époque bookbinding.

## Generation prompt

Create one beautiful, finished square desktop app icon for Belleprose, a writing and proofreading app. No letters, words, type, or monograms. The visual idea is a peacock feather quill making a single proofreading stroke, interpreted as French Belle Époque Art Nouveau enamel and gilt bookbinding, Paris circa 1900. Make an instantly recognizable, bold, clear silhouette even at tiny launcher sizes. A centered deep, rich peacock-teal rounded square with gently radiused corners fills about 93% of the square canvas, with just a narrow, even margin of actual transparent pixels all around. Straight-on orthographic view. Within the tile, one sweeping, oversized warm ivory quill rises diagonally from a beautiful sharply cut gold writing nib at the lower left up to a voluptuous asymmetric feather curling at the upper right. A single lush, stylized peacock eye in opal turquoise, dark ultramarine and antique gold near the broad tip of the ivory feather. Strong simplified ivory shapes, separated by a few substantial curving teal cuts, like a very fine 1900s lithograph. The gleaming gold shaft curls down into the pen nib and, just touching it, a graceful gold ink flourish sweeps under the feather toward the right like an expressive calligraphic underline. Design a slender gold keyline just inside the rounded tile, blooming into restrained, organically flowing whiplash botanical tendrils in the free corners. Strong quiet areas of dark teal negative space surround the bright feather. Luxurious and meticulously drawn, harmonious, subtly dimensional enamel, clean graphic shapes with outstanding contrast. Prioritize a simple dramatic quill silhouette over ornamental detail. No scenery or mockup, no loud highlights, no extra objects, no typography, no shadows outside the rounded tile. A single complete isolated icon on transparent background.

## Small-size variant

[Belleprose-small.svg](Belleprose-small.svg) is a dedicated 16–32 px treatment of the same quill.
It keeps the teal tile, ivory feather, peacock eye, gold nib and proofreading stroke, but omits the
border filigree and fine interior detail that collapse at launcher sizes. Do not replace it with a
sharpened downscale of the detailed artwork.

## Desktop sizes

The installer uses the PNGs in `data/icons/`. Export the small and detailed sizes separately from
the project root. The small variant needs librsvg (`rsvg-convert`); the larger sizes need
ImageMagick 7.

```sh
for n in 16 24 32; do
    rsvg-convert -w "$n" -h "$n" artwork/Belleprose-small.svg \
        -o "data/icons/${n}x${n}.png"
done
for n in 48 64 96 128 192 256 512; do
    magick artwork/Belleprose.png -filter Lanczos -resize "${n}x${n}" -strip \
        -define png:exclude-chunk=date,time "PNG32:data/icons/${n}x${n}.png"
done
```
