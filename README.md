# Brain MRI × Tractography live wallpaper

![v8 Gold Slow: gold brain tractography with a faint gold outline, on black](out/Preview-v8-Gold-Slow.png)

A live wallpaper and screen saver for macOS. The version in use is **v8 Gold Slow**: a
rotating 3D gold tractography of the whole brain, with neurons firing in calm whitish-gold
bursts inside a faint gold outline. Every earlier version is here too: see the previews
below. Each one renders from its own preset.

## Previews of every version

<table>
<tr>
<td width="50%"><img src="docs/previews/v8-Gold-Slow.jpg" alt="v8 Gold Slow preview"><br><b>v8 Gold Slow</b> (in use): v4's calm firing inside v7's faint gold fold-line shell.<br>Preset <code>gold-slow</code></td>
<td width="50%"><img src="docs/previews/v7-Gold-Faint.jpg" alt="v7 Gold Faint preview"><br><b>v7 Gold Faint</b>: only faint gold fold lines as the shell, with fast volleys in the prefrontal cortex.<br>Preset <code>gold-faint</code></td>
</tr>
<tr>
<td width="50%"><img src="docs/previews/v6-Gold-Outline.jpg" alt="v6 Gold Outline preview"><br><b>v6 Gold Outline</b>: v5 without the gray glass: a crisp pale-gold edge plus faint fold lines.<br>Preset <code>gold-outline</code></td>
<td width="50%"><img src="docs/previews/v5-Gold-PFC.jpg" alt="v5 Gold PFC preview"><br><b>v5 Gold PFC</b>: v4 with a denser prefrontal cortex that fires in fast, short volleys.<br>Preset <code>gold-pfc</code></td>
</tr>
<tr>
<td width="50%"><img src="docs/previews/v4-Gold-Firing.jpg" alt="v4 Gold Firing preview"><br><b>v4 Gold Firing</b>: no MRI slice. The gold tractography turns inside a glass brain while neurons fire in calm whitish-gold bursts.<br>Preset <code>gold-firing</code></td>
<td width="50%"><img src="docs/previews/v3-Gold.jpg" alt="v3 Gold preview"><br><b>v3 Gold</b>: v2 in metallic gold, with a near-neutral MRI slice.<br>Preset <code>gold</code></td>
</tr>
<tr>
<td width="50%"><img src="docs/previews/v2.jpg" alt="v2 preview"><br><b>v2</b>: direction-coloured fibres rise from an MRI slice sweeping through a translucent glass brain, on black.<br>No preset (the default look)</td>
<td width="50%"><img src="docs/previews/v1.jpg" alt="v1 preview"><br><b>v1</b>: the first render, with a dark blue background and a scanner circle.<br>No preset: v2's look replaced it</td>
</tr>
</table>

## How each version looks and moves

Every version is a seamless 60-second loop. v1 mixes a 7T-style grayscale MRI slice with
direction-coloured white-matter fibres:

- An axial MRI slice sweeps up and down through the brain. Its white matter is
  tinted with the classic diffusion-MRI direction colours:
  **red** = left↔right, **green** = front↔back, **blue** = up↕down.
- Glowing 3D fibre bundles rise out of the slice, with light pulses travelling
  along them. The whole brain glows faintly beneath the slice.
- (v2) A translucent, uncoloured glass model of the brain (its real folded
  surface, cut from the same MRI) stays in place around everything. A soft white
  band glows on it wherever the scan passes through. v2 also has softer bloom, a pure black background and
  no scanner circle. Turn the glass off with `--set glass_on=false`.
- The camera makes one slow turn per loop, so the video repeats with no visible jump.
- (v3 Gold) Same as v2, but the fibres, the slice's white-matter overlay and the glow
  are metallic gold instead of direction colours. Vertical fibres are pale gold and
  horizontal ones deep gold, so the structure still reads. The slice is a near-neutral
  gray for contrast. Render it with `--preset gold`.
- (v4 Gold Firing) No MRI slice: the whole gold tractography turns with the same camera,
  inside the same glass brain. Neurons fire in calm bursts, about one at a time: a cluster
  of nearby fibers sparks and fast signals race along them, glowing brighter and
  whitish-gold before fading back to gold. The glass glows faintly where a burst starts.
  Render it with `--preset gold-firing`; `--set fire_rate=3` makes it busier.
- (v5 Gold PFC) v4, with the prefrontal cortex (the front of the frontal lobe) about 70%
  denser and firing its own way: small clusters fire fast, short signals in quick volleys,
  so there is always activity there. Everywhere else is exactly v4; the few v4 bursts
  that started in the prefrontal cortex are replaced by its own firing.
  Render it with `--preset gold-pfc`. `--set pfc_join=0.3` makes the volleys sparser,
  `--set pfc_keep=0.7` makes the region less dense, `--set pfc_life=0.15` makes the signals longer.
- (v6 Gold Outline) v5 without the gray glass shell. Instead, a crisp pale-gold line traces
  the brain's edge and faint gold lines trace its folds; both brighten a little near firing.
  The inside stays black, so the firing reads clearly. Render it with `--preset gold-outline`.
  `--set ol_cont_amp=0` keeps only the edge, `--set outline_smooth=3` rounds the edge off,
  `--set ol_line_amp=0.8` makes the edge brighter.
- (v7 Gold Faint) v6 without the crisp edge line: only the faint gold fold lines, which
  still trace the brain's shape on their own. Render it with `--preset gold-faint`.
- (v8 Gold Slow) v4's brain and calm firing everywhere (no fast prefrontal volleys and no
  denser prefrontal cortex), inside v7's faint gold fold-line shell. Render it with
  `--preset gold-slow`.

## Getting started

This repository has the code and every version's stills and previews. The videos and the brain data are too
big for GitHub, so you download the data and render the videos yourself. It needs a Mac
with macOS 13 or later and Python 3.12. Rendering one version takes about 15 minutes on an
Apple M5.

Clone it into your home folder as `brain-wallpaper`, because the wallpaper helper looks for that folder:

```bash
git clone https://github.com/dhairyawegad/Live-brain-wall-paper.git ~/brain-wallpaper
```

Install the Python packages:

```bash
cd ~/brain-wallpaper && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Download the brain data (about 700 MB) into `data/` with DIPY:

```bash
cd ~/brain-wallpaper && DIPY_HOME="$PWD/data" .venv/bin/python -c "from dipy.data import fetch_bundle_atlas_hcp842, fetch_mni_template; fetch_bundle_atlas_hcp842(); fetch_mni_template()"
```

Render v8: the 4K and MacBook videos, the stills, and the screen saver files:

```bash
~/brain-wallpaper/scripts/render_version.sh gold-slow v8-Gold-Slow
```

Build the wallpaper helper:

```bash
cd ~/brain-wallpaper && mkdir -p BrainWallpaper.app/Contents/MacOS && swiftc -O -swift-version 5 player/main.swift -o BrainWallpaper.app/Contents/MacOS/BrainWallpaper -framework Cocoa -framework AVFoundation && codesign --force --sign - BrainWallpaper.app
```

Start it, and have it start at login:

```bash
mkdir -p ~/Library/LaunchAgents && cat > ~/Library/LaunchAgents/local.brainwallpaper.player.plist <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.brainwallpaper.player</string>
  <key>ProgramArguments</key>
  <array><string>$HOME/brain-wallpaper/BrainWallpaper.app/Contents/MacOS/BrainWallpaper</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><false/>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
  <key>ProcessType</key><string>Interactive</string>
</dict>
</plist>
EOF
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.brainwallpaper.player.plist
```

Every other version renders the same way with its preset and name, for example
`scripts/render_version.sh gold-faint v7-Gold-Faint`. The presets are `gold-slow` (v8),
`gold-faint` (v7), `gold-outline` (v6), `gold-pfc` (v5), `gold-firing` (v4) and `gold` (v3);
v2 is the default look with no preset.

## Files

The videos below aren't in the repository. They are made by `scripts/render_version.sh`.

Every version's stills (`out/Still-4K-*.png`, `out/Still-MacBook-*.png`), previews
(`out/Preview-*.png`, plus `out/Preview.png` for v1) and screen saver thumbnails are in the
repository. Smaller copies of the previews for this page are in `docs/previews/`.

| File | For |
|---|---|
| `out/Brain-MRI-Tractography-4K-v8-Gold-Slow.mp4` | 3840×2160 (Dell 4K monitor), v4 firing inside the faint fold-line shell |
| `out/Brain-MRI-Tractography-MacBook-v8-Gold-Slow.mp4` | 2560×1664 (MacBook built-in display), v4 firing inside the faint shell |
| `out/Brain-MRI-Tractography-4K-v7-Gold-Faint.mp4` | 3840×2160 (Dell 4K monitor), faint gold fold lines only, no edge line |
| `out/Brain-MRI-Tractography-MacBook-v7-Gold-Faint.mp4` | 2560×1664 (MacBook built-in display), faint fold lines version |
| `out/Brain-MRI-Tractography-4K-v6-Gold-Outline.mp4` | 3840×2160 (Dell 4K monitor), gold outline version (no gray shell) |
| `out/Brain-MRI-Tractography-MacBook-v6-Gold-Outline.mp4` | 2560×1664 (MacBook built-in display), gold outline version |
| `out/Brain-MRI-Tractography-4K-v5-Gold-PFC.mp4` | 3840×2160 (Dell 4K monitor), gold firing with a busy prefrontal cortex |
| `out/Brain-MRI-Tractography-MacBook-v5-Gold-PFC.mp4` | 2560×1664 (MacBook built-in display), gold prefrontal version |
| `out/Brain-MRI-Tractography-4K-v4-Gold-Firing.mp4` | 3840×2160 (Dell 4K monitor), gold firing version, no MRI slice |
| `out/Brain-MRI-Tractography-MacBook-v4-Gold-Firing.mp4` | 2560×1664 (MacBook built-in display), gold firing version |
| `out/Brain-MRI-Tractography-4K-v3-Gold.mp4` | 3840×2160 (Dell 4K monitor), gold version |
| `out/Brain-MRI-Tractography-MacBook-v3-Gold.mp4` | 2560×1664 (MacBook built-in display), gold version |
| `out/Brain-MRI-Tractography-4K-v2.mp4` | 3840×2160 (Dell 4K monitor), glass brain version |
| `out/Brain-MRI-Tractography-MacBook-v2.mp4` | 2560×1664 (MacBook built-in display), glass brain version |
| `out/Brain-MRI-Tractography-4K.mp4` | v1, 3840×2160 |
| `out/Brain-MRI-Tractography-MacBook.mp4` | v1, 2560×1664 |

All are H.264, 30 fps, BT.709, 60 s seamless loop.

## Live wallpaper helper

`BrainWallpaper.app` (source in `player/main.swift`) plays the v8 Gold Slow videos behind the
desktop icons on every Space. The built-in display gets the MacBook video and any
external display gets the 4K video. It also sets `out/Still-*-v8-Gold-Slow.png` as the regular
desktop picture. The brain icon in the menu bar has Pause/Resume and Quit.
It starts at login via `~/Library/LaunchAgents/local.brainwallpaper.player.plist`.
Your previous wallpaper is recorded in `previous-wallpaper.txt` (on your Mac only, not in the repository).

Stop it starting at login:

```bash
launchctl bootout gui/$(id -u)/local.brainwallpaper.player
```

```bash
rm ~/Library/LaunchAgents/local.brainwallpaper.player.plist
```

### Screen saver

The screen saver plays `screensaver/Brain-MRI-Tractography-4K-v8-Gold-Slow-HEVC.mov` (HEVC 10-bit, 4K).
It is listed as **Brain Wallpaper → Brain MRI Tractography** among macOS's Aerials in
System Settings → Screen Saver. The helper copies the video into
`~/Library/Application Support/com.apple.wallpaper/aerials/` and re-adds the entry
hourly if a macOS Aerials update removes it. It never changes which screen saver is selected.
`screensaver/use_brain_screensaver.py` selects it (restart WallpaperAgent after running it).
To go back, pick any other screen saver in System Settings. The original settings
(from before Wallper's entry was removed) are in `backup/` (on your Mac only, not in the repository).

Rebuild after editing `player/main.swift`:

```bash
cd ~/brain-wallpaper && swiftc -O -swift-version 5 player/main.swift -o BrainWallpaper.app/Contents/MacOS/BrainWallpaper -framework Cocoa -framework AVFoundation && codesign --force --sign - BrainWallpaper.app
```

To switch the wallpaper and screen saver to another version, set `let version` near the top
of `player/main.swift` to `"v8-Gold-Slow"`, `"v7-Gold-Faint"`, `"v6-Gold-Outline"`, `"v5-Gold-PFC"`, `"v4-Gold-Firing"`, `"v3-Gold"` or `"v2"` (multicolor), rebuild, then
restart the helper. Each version's screen saver files are kept in `screensaver/` with the
version in their names. If the screen saver still shows the old video, restart WallpaperAgent too.

```bash
launchctl kickstart -k gui/$(id -u)/local.brainwallpaper.player
```

```bash
killall WallpaperAgent
```

## Sharing

`share/dist/Brain-Wallpaper.zip` is a standalone copy for other people: the
**Brain Wallpaper** app (universal, macOS 13+) with the v4 video inside, plus `READ ME.txt`
with install steps and the data credits. It doesn't need anything from this folder.
Its menu bar icon has Pause, Open at Login, Add to Screen Savers and About. It never
changes the regular wallpaper, so quitting it brings that back. It is ad-hoc signed,
so each person allows it once in System Settings → Privacy & Security → Open Anyway.

Rebuild it (source in `share/`) with another version's video by passing that version:

```bash
~/brain-wallpaper/share/build.sh v4-Gold-Firing
```

## Re-render / tweak

```bash
cd ~/brain-wallpaper
.venv/bin/python -I src/render.py --root ~/brain-wallpaper --width 3840 --height 2160 \
  --seconds 60 --out ~/brain-wallpaper/out/custom.mp4
```

Add `--preset gold` for the gold look. Override any look parameter with `--set name=value`, e.g.
`--set exposure=1.2 --set slab_above=0.08 --set az_turns=0` (no rotation).
Use `--stills 0,0.25,0.5 --out out/look.png` to preview frames.

## Data credits

- **Fibres:** Advanced Atlas of 80 Bundles in MNI space, © Eleftherios Garyfallidis,
  licensed CC BY 4.0. Curated from the HCP-842 population-averaged atlas.
  Garyfallidis et al., *NeuroImage* 170 (2017) 283–297;
  Yeh et al., *NeuroImage* 178 (2018) 57–68. Fetched with DIPY.
- **MRI:** MNI ICBM152 2009c nonlinear asymmetric T1 template.
  Copyright (C) 1993–2009 Louis Collins, McConnell Brain Imaging Centre,
  Montreal Neurological Institute, McGill University.
  Fonov et al., *NeuroImage* 54 (2011); *NeuroImage* 47 (2009) S102.

## License

The code in this repository is under the MIT license: see [`LICENSE`](LICENSE). The
stills, previews and videos are made from the brain data listed under Data credits, so
anyone reusing them must also include those credits.
