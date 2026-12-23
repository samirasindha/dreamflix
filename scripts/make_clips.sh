#!/usr/bin/env bash
# Makes the six seed clips and their posters with ffmpeg's built-in
# generators (fractals, Game of Life, gradients). Everything is generated
# here, so there is nothing to license. Mac: brew install ffmpeg
set -euo pipefail

cd "$(dirname "$0")/.."
CLIPS=media/clips
POSTERS=media/posters
mkdir -p "$CLIPS" "$POSTERS"

SECONDS_LONG=8
SIZE=1280x720
FPS=30

# make_clip SLUG POSTER_SECOND CRF SOURCE [EXTRA_FILTERS]
make_clip() {
  local slug="$1" poster_at="$2" crf="$3" source="$4" post="${5:-null}"
  echo "Making $slug"
  ffmpeg -hide_banner -loglevel error -y \
    -f lavfi -i "$source" \
    -t "$SECONDS_LONG" -vf "$post,format=yuv420p" -r "$FPS" \
    -c:v libx264 -preset veryfast -crf "$crf" -movflags +faststart -an \
    "$CLIPS/$slug.mp4"
  ffmpeg -hide_banner -loglevel error -y \
    -ss "$poster_at" -i "$CLIPS/$slug.mp4" -frames:v 1 -vf "scale=640:360" -q:v 3 \
    "$POSTERS/$slug.jpg"
}

make_clip into-the-spiral 6.5 30 \
  "mandelbrot=s=$SIZE:rate=$FPS:start_x=-0.743643887037158704752191506114774:start_y=-0.131825904205311970493132056385139:start_scale=3:end_scale=0.002:end_pts=$((SECONDS_LONG*FPS)):inner=convergence"

make_clip ember-colony 3 23 \
  "life=s=320x180:rate=$FPS:ratio=0.12:mold=12:life_color=#f4a261:death_color=#e63946:mold_color=#1d1b2f" \
  "scale=$SIZE:flags=neighbor"

make_clip dusk-drift 3 23 \
  "gradients=s=$SIZE:rate=$FPS:speed=0.015:n=4:c0=#ff7e5f:c1=#feb47b:c2=#6a3093:c3=#1e1e3f:type=radial"

make_clip rule-110 3 23 \
  "cellauto=s=320x180:rate=$FPS:rule=110:random_fill_ratio=0.5:scroll=1" \
  "scale=$SIZE:flags=neighbor,colorchannelmixer=rr=0.2:gg=0.85:bb=0.75"

make_clip triangle-garden 4 23 \
  "sierpinski=s=320x180:rate=$FPS:type=triangle:jump=12,scale=$SIZE:flags=neighbor[a];gradients=s=$SIZE:rate=$FPS:speed=0.02:n=3:c0=#f8b195:c1=#c06c84:c2=#6c5b7b[b];[a][b]blend=all_mode=multiply" \
  "lutrgb=r=val*0.85+18:g=val*0.85+14:b=val*0.85+30"

make_clip midnight-moss 3 23 \
  "life=s=320x180:rate=$FPS:ratio=0.08:mold=20:life_color=#90be6d:death_color=#2a9d8f:mold_color=#0b1320" \
  "scale=$SIZE:flags=neighbor"

echo "Done: $(ls "$CLIPS" | wc -l | tr -d ' ') clips in $CLIPS, posters in $POSTERS"
