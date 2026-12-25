#!/bin/bash
# Builds the shareable Brain Wallpaper app and zips it into dist/Brain-Wallpaper.zip.
# The video inside is the 4K HEVC screen saver file of the chosen rendered version.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=..
VERSION=${1:-v4-Gold-Firing}
BUILD=build
APP="$BUILD/Brain Wallpaper/Brain Wallpaper.app"
rm -rf "$BUILD" dist
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" dist

# universal binary (Apple silicon + Intel)
for arch in arm64 x86_64; do
  swiftc -O -swift-version 5 -target $arch-apple-macos13 BrainWallpaper.swift -o "$BUILD/bw-$arch" \
    -framework Cocoa -framework AVFoundation -framework ServiceManagement
done
lipo -create "$BUILD/bw-arm64" "$BUILD/bw-x86_64" -output "$APP/Contents/MacOS/BrainWallpaper"

cp Info.plist "$APP/Contents/Info.plist"
cp "$ROOT/screensaver/Brain-MRI-Tractography-4K-$VERSION-HEVC.mov" "$APP/Contents/Resources/BrainWallpaper.mov"
cp "$ROOT/screensaver/thumbnail-$VERSION.png" "$APP/Contents/Resources/Thumbnail.png"
"$ROOT/.venv/bin/python" -I make_icon.py "$ROOT/out/Preview-$VERSION.png" "$BUILD/AppIcon.icns"
cp "$BUILD/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
codesign --force --sign - --timestamp=none "$APP"
codesign --verify --strict "$APP"

cp "READ ME.txt" "$BUILD/Brain Wallpaper/READ ME.txt"
ditto -c -k --sequesterRsrc --keepParent "$BUILD/Brain Wallpaper" dist/Brain-Wallpaper.zip
ls -la dist
