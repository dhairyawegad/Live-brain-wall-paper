#!/bin/zsh
# Render one version end to end: the 4K and MacBook videos, the stills, and the
# screen saver thumbnail and HEVC file that the wallpaper helper expects.
# Usage: scripts/render_version.sh <preset> <version-name>
#   e.g. scripts/render_version.sh gold-slow v8-Gold-Slow
set -e
if [[ $# -ne 2 ]]; then
  echo "usage: $0 <preset> <version-name>   e.g. $0 gold-slow v8-Gold-Slow"
  exit 1
fi
P=$1
V=$2
cd "${0:A:h}/.."
S=$(mktemp -d)
PY=.venv/bin/python
FF=$($PY -I -c "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())")
mkdir -p out screensaver
$PY src/render.py --root . --preset $P --seconds 60 --crf 18 --width 3840 --height 2160 --out out/Brain-MRI-Tractography-4K-$V.mp4
$PY src/render.py --root . --preset $P --seconds 60 --crf 18 --width 2560 --height 1664 --out out/Brain-MRI-Tractography-MacBook-$V.mp4
$PY src/render.py --root . --preset $P --width 3840 --height 2160 --stills 0.0,0.35 --out $S/s4k.png
$PY src/render.py --root . --preset $P --width 2560 --height 1664 --stills 0.0 --out $S/smb.png
cp $S/s4k_0.000.png out/Still-4K-$V.png
cp $S/s4k_0.350.png out/Preview-$V.png
cp $S/smb_0.000.png out/Still-MacBook-$V.png
$PY -c "from PIL import Image; Image.open('out/Preview-$V.png').resize((640,360), Image.LANCZOS).save('screensaver/thumbnail-$V.png')"
$FF -y -loglevel error -i out/Brain-MRI-Tractography-4K-$V.mp4 -c:v libx265 -preset medium -crf 20 -pix_fmt yuv420p10le -profile:v main10 -tag:v hvc1 \
  -x265-params "log-level=error:colorprim=bt709:transfer=bt709:colormatrix=bt709:range=limited" \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv -an -movflags +faststart \
  screensaver/Brain-MRI-Tractography-4K-$V-HEVC.mov
rm -rf $S
echo "done: $V"
