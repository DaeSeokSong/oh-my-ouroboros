#!/usr/bin/env bash
# Convert a screen recording (mp4, mov, webm) into a README-sized GIF with ffmpeg.
#
# Usage:
#   bash convert.sh <input video> <output gif> [--start SEC] [--end SEC]
#                   [--fps N] [--width N] [--max-mb N] [--force]
#
# Defaults: 12 fps, 900 px wide (never upscaled), 2 MB target.
# Two ffmpeg passes per attempt: palettegen builds a palette, paletteuse applies it.
# WHY: a per-clip palette keeps UI text readable at far fewer bytes than the default GIF palette.
# If the result is over --max-mb the script retries with lower fps (steps 15, 12, 10, 8, only those
# below the value in use), then a narrower width (steps 900, 800, 720, 640, only those below it). It never cuts the clip on its own:
# if it is still too large it says so and you trim with --start / --end.
# Exit codes: 0 ok, 1 conversion failed, 2 usage or input error.
# NEVER: add set -u, bash 3.2 (macOS default) treats an empty array expansion as unbound.

die() {
  printf 'error: %s\n' "$1" >&2
  exit 2
}

usage_error() { die "$1 (usage: convert.sh <input> <output.gif> [--start S] [--end S] [--fps N] [--width N] [--max-mb N] [--force])"; }

in="" out="" start="" end="" fps=12 width=900 max_mb=2 force=0
pos=0
while [ $# -gt 0 ]; do
  case "$1" in
    --start | --end | --fps | --width | --max-mb)
      [ $# -ge 2 ] || usage_error "missing value for $1"
      case "$1" in
        --start) start="$2" ;;
        --end) end="$2" ;;
        --fps) fps="$2" ;;
        --width) width="$2" ;;
        --max-mb) max_mb="$2" ;;
      esac
      shift 2
      ;;
    --force)
      force=1
      shift
      ;;
    -*) usage_error "unknown option $1" ;;
    *)
      pos=$((pos + 1))
      case "$pos" in
        1) in="$1" ;;
        2) out="$1" ;;
        *) usage_error "unexpected argument $1" ;;
      esac
      shift
      ;;
  esac
done
[ "$pos" -eq 2 ] || usage_error "need an input video and an output gif"

command -v ffmpeg > /dev/null 2>&1 || die "ffmpeg not found in PATH"
command -v ffprobe > /dev/null 2>&1 || die "ffprobe not found in PATH"

num_re='^[0-9]+([.][0-9]+)?$'
int_re='^[1-9][0-9]*$'
[ -z "$start" ] || [[ "$start" =~ $num_re ]] || die "--start must be a number of seconds: $start"
[ -z "$end" ] || [[ "$end" =~ $num_re ]] || die "--end must be a number of seconds: $end"
[[ "$fps" =~ $int_re ]] || die "--fps must be a positive integer: $fps"
[[ "$width" =~ $int_re ]] || die "--width must be a positive integer: $width"
[[ "$max_mb" =~ $num_re ]] || die "--max-mb must be a positive number: $max_mb"
awk -v v="$max_mb" 'BEGIN { exit !(v > 0) }' || die "--max-mb must be greater than 0: $max_mb"
if [ -n "$start" ] && [ -n "$end" ]; then
  awk -v s="$start" -v e="$end" 'BEGIN { exit !(s < e) }' || die "--start ($start) must be less than --end ($end)"
fi

[ -f "$in" ] && [ -r "$in" ] || die "input is missing or unreadable: $in"
[ ! -e "$out" ] || [ "$force" -eq 1 ] || die "output already exists (use --force to overwrite): $out"
[ ! -d "$out" ] || die "output is a directory: $out"
out_dir=$(dirname -- "$out")
[ -d "$out_dir" ] || die "output folder does not exist: $out_dir"

tmp=$(mktemp -d) || die "cannot create a temporary folder"
trap 'rm -rf -- "$tmp"' EXIT

trim=()
[ -z "$start" ] || trim+=(-ss "$start")
if [ -n "$end" ]; then
  trim+=(-t "$(awk -v s="${start:-0}" -v e="$end" 'BEGIN { print e - s }')")
fi

fps_levels=("$fps")
for f in 15 12 10 8; do [ "$f" -lt "$fps" ] && fps_levels+=("$f"); done
width_levels=("$width")
for w in 900 800 720 640; do [ "$w" -lt "$width" ] && width_levels+=("$w"); done

attempts=()
for f in "${fps_levels[@]}"; do attempts+=("$f:${width_levels[0]}"); done
for w in "${width_levels[@]:1}"; do attempts+=("${fps_levels[${#fps_levels[@]} - 1]}:$w"); done

limit=$(awk -v m="$max_mb" 'BEGIN { printf "%d", m * 1048576 }')
used_fps="" used_width="" size=0

for a in "${attempts[@]}"; do
  used_fps="${a%%:*}"
  used_width="${a##*:}"
  vf="fps=$used_fps,scale=min(iw\\,$used_width):-2:flags=lanczos"
  ffmpeg -v error -y "${trim[@]}" -i "$in" -vf "$vf,palettegen=stats_mode=diff" "$tmp/palette.png" \
    || { printf 'error: ffmpeg palettegen failed\n' >&2; exit 1; }
  ffmpeg -v error -y "${trim[@]}" -i "$in" -i "$tmp/palette.png" \
    -lavfi "$vf [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=5" -loop 0 "$tmp/out.gif" \
    || { printf 'error: ffmpeg paletteuse failed\n' >&2; exit 1; }
  size=$(wc -c < "$tmp/out.gif")
  printf 'attempt: fps=%s width=%s size=%s KB\n' "$used_fps" "$used_width" "$((size / 1024))" >&2
  [ "$size" -le "$limit" ] && break
done

[ -s "$tmp/out.gif" ] || { printf 'error: ffmpeg produced no frames (is --start past the end of the video?)\n' >&2; exit 1; }

if [ "$size" -gt "$limit" ]; then
  printf 'warning: still %s KB, over the %s MB target; trim more with --start / --end\n' "$((size / 1024))" "$max_mb" >&2
fi

mv -f -- "$tmp/out.gif" "$out" || { printf 'error: cannot write %s\n' "$out" >&2; exit 1; }

dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out" 2> /dev/null)
res=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=s=x:p=0 "$out" 2> /dev/null)
case "$dur" in "" | N/A) dur="n/a" ;; *) dur=$(awk -v d="$dur" 'BEGIN { printf "%.1f", d }') ;; esac
printf 'file | duration_s | resolution | size_KB | fps | width\n'
printf '%s | %s | %s | %s | %s | %s\n' "$out" "$dur" "${res:-n/a}" "$(($(wc -c < "$out") / 1024))" "$used_fps" "$used_width"
