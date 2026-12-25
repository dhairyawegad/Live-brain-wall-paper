"""Point macOS's screen saver (and any Space that used Wallper's video) at the brain video.

Every Aerial choice in the wallpaper store that refers to Wallper's injected video
(asset IDs starting with BD000000-) is switched to the Brain MRI Tractography entry,
and every screen saver ("Idle") choice is set to it as well.
Run with /usr/bin/python3; restart WallpaperAgent afterwards so it rereads the store.
A copy of the original store is in ~/brain-wallpaper/backup/Index-before.plist.
"""
import os
import plistlib

STORE = os.path.expanduser("~/Library/Application Support/com.apple.wallpaper/Store/Index.plist")
BRAIN = "B7A1B000-0000-4000-8000-000000000010"
AERIALS = "com.apple.wallpaper.choice.aerials"


def brain_choice():
    cfg = plistlib.dumps({"assetID": BRAIN}, fmt=plistlib.FMT_BINARY)
    return {"Configuration": cfg, "Files": [], "Provider": AERIALS}


def asset_of(choice):
    try:
        return plistlib.loads(choice.get("Configuration", b"")).get("assetID", "")
    except Exception:
        return ""


def main():
    raw = open(STORE, "rb").read()
    fmt = plistlib.FMT_BINARY if raw.startswith(b"bplist") else plistlib.FMT_XML
    store = plistlib.loads(raw)
    changed = {"idle": 0, "desktop": 0}

    def walk(node):
        if not isinstance(node, dict):
            return
        for key, val in node.items():
            if key in ("Idle", "Desktop") and isinstance(val, dict) and "Content" in val:
                choices = val["Content"].get("Choices", [])
                if key == "Idle":
                    val["Content"]["Choices"] = [brain_choice()]
                    changed["idle"] += 1
                elif any(c.get("Provider") == AERIALS and asset_of(c).startswith("BD000000-") for c in choices):
                    val["Content"]["Choices"] = [brain_choice()]
                    changed["desktop"] += 1
            else:
                walk(val)

    walk(store)
    tmp = STORE + ".tmp"
    with open(tmp, "wb") as f:
        plistlib.dump(store, f, fmt=fmt)
    os.replace(tmp, STORE)
    print(f"screen saver entries set: {changed['idle']}, Wallper desktops replaced: {changed['desktop']}")


if __name__ == "__main__":
    main()
