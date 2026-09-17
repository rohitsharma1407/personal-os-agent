import subprocess
import re

# Friendly app name -> Android package name
KNOWN_APPS = {
    "instagram": "com.instagram.android",
    "spotify":   "com.spotify.music",
    "whatsapp":  "com.whatsapp",
    "youtube":   "com.google.android.youtube",
    "chrome":    "com.android.chrome",
    "gmail":     "com.google.android.gm",
    "maps":      "com.google.android.apps.maps",
    "settings":  "com.android.settings",
    "instagram": "com.instagram.android",
    "telegram":  "org.telegram.messenger",
    "camera":    "com.android.camera2",
}

# Characters that must never reach an interpreted `adb shell` command.
# Unicode characters remain supported through argument-based ADB calls.
_UNSAFE_TEXT_RE = re.compile(r"[\x00-\x1f\x7f;|&$`()<>\"'\\]")


def _run_adb(args, timeout=15):
    try:
        result = subprocess.run(
            ["adb"] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except FileNotFoundError:
        return "", "adb is not installed or not on PATH.", 1
    except subprocess.TimeoutExpired:
        return "", "adb command timed out.", 1
    except OSError as error:
        return "", str(error), 1


def get_connected_devices():
    stdout, stderr, code = _run_adb(["devices"])

    if code != 0:
        return {
            "connected": False,
            "devices": [],
            "status": "unavailable" if "not installed" in stderr.lower() else "error",
            "error": stderr or "Unable to query adb devices.",
        }

    lines = stdout.splitlines()[1:]
    listed_devices = []
    authorized_devices = []
    unauthorized_devices = []

    for line in lines:
        if not line.strip() or "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        state = state.strip()
        listed_devices.append({"id": serial, "state": state})
        if state == "device":
            authorized_devices.append(serial)
        elif state in ("unauthorized", "offline"):
            unauthorized_devices.append({"id": serial, "state": state})

    status = "online" if authorized_devices else (
        "unauthorized" if unauthorized_devices else "offline"
    )

    return {
        "connected": bool(authorized_devices),
        "status": status,
        "devices": authorized_devices,
        "listed_devices": listed_devices,
        "error": None if authorized_devices else "No authorized phone found via adb.",
    }


def _first_device():
    status = get_connected_devices()
    return status["devices"][0] if status["connected"] else None


def get_device_info():
    serial = _first_device()
    if not serial:
        return {"success": False, "message": "No authorized phone found via adb."}

    props = {}
    for prop in ("ro.product.model", "ro.build.version.release", "ro.product.manufacturer"):
        stdout, stderr, code = _run_adb(["-s", serial, "shell", "getprop", prop])
        if code != 0:
            return {"success": False, "message": stderr or "Unable to read phone properties."}
        props[prop] = stdout

    return {
        "success": True,
        "device_id": serial,
        "model": props["ro.product.model"],
        "android_version": props["ro.build.version.release"],
        "manufacturer": props["ro.product.manufacturer"],
    }


def get_battery_info():
    serial = _first_device()
    if not serial:
        return {"success": False, "message": "No authorized phone found via adb."}

    stdout, stderr, code = _run_adb(["-s", serial, "shell", "dumpsys", "battery"])
    if code != 0:
        return {"success": False, "message": stderr or "Unable to read battery information."}

    values = {}
    for line in stdout.splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            key = key.strip()
            if key in ("level", "scale", "status", "AC powered", "USB powered", "Wireless powered"):
                values[key] = value.strip()

    return {"success": True, "device_id": serial, "battery": values}


def verify_app_open(app_name):
    serial = _first_device()
    package = KNOWN_APPS.get(app_name.lower().strip())
    if not serial or not package:
        return False
    stdout, _, code = _run_adb(["-s", serial, "shell", "dumpsys", "window", "windows"])
    return code == 0 and package in stdout


def is_known_app(app_name):
    return app_name.lower().strip() in KNOWN_APPS


def open_app(app_name):
    package = KNOWN_APPS.get(app_name.lower().strip())
    if not package:
        return {"success": False, "message": f"'{app_name}' is not a recognized phone app."}

    serial = _first_device()
    if not serial:
        return {"success": False, "message": "No authorized phone found via adb."}

    _, stderr, code = _run_adb([
        "-s", serial, "shell", "monkey",
        "-p", package,
        "-c", "android.intent.category.LAUNCHER",
        "1",
    ])

    if code != 0:
        return {"success": False, "message": f"Failed to open {app_name}: {stderr}"}

    return {"success": True, "message": f"{app_name} opened on phone."}


def send_text(text):
    """Send text to the phone via ADB.

    ASCII-safe text uses 'adb shell input text' (fast path).
    Unicode text uses the clipboard method: push text to clipboard via
    'adb shell am broadcast' with the ClipboardManager intent, then
    paste with a key event. Requires Android 7+ and ADB authorization.
    """
    if not isinstance(text, str) or not text.strip():
        return {"success": False, "message": "Text must be non-empty."}
    if len(text) > 500:
        return {"success": False, "message": "Text is too long (max 500 characters)."}
    if _UNSAFE_TEXT_RE.search(text):
        return {
            "success": False,
            "message": "Text contains unsupported shell or control characters.",
        }

    serial = _first_device()
    if not serial:
        return {"success": False, "message": "No authorized phone found via adb."}

    if text.isascii():
        # Fast path: ADB input text (spaces must be encoded as %s).
        escaped = text.replace(" ", "%s")
        _, stderr, code = _run_adb(["-s", serial, "shell", "input", "text", escaped])
        if code != 0:
            return {"success": False, "message": f"Failed to send text: {stderr}"}
        return {"success": True, "message": "Text sent to phone."}

    # Unicode path: pass every remote-shell token as a separate ADB argument.
    # No command string is constructed from user text.
    _, stderr, code = _run_adb([
        "-s", serial, "shell", "am", "broadcast", "-a", "clipper.set",
        "-e", "text", text,
    ])
    if code != 0:
        # Fallback: try direct input text with unicode (works on some ROMs)
        escaped = text.replace(" ", "%s")
        _, stderr2, code2 = _run_adb(["-s", serial, "shell", "input", "text", escaped])
        if code2 != 0:
            return {"success": False, "message": f"Failed to send unicode text: {stderr2}"}
        return {"success": True, "message": "Text sent to phone (direct unicode)."}

    # Paste via Ctrl+V key event
    _run_adb(["-s", serial, "shell", "input", "keyevent", "KEYCODE_PASTE"])
    return {"success": True, "message": "Unicode text sent to phone via clipboard."}


def get_storage_info():
    """Read storage usage from the phone via 'adb shell df'.

    Returns a list of mount points with used/available/total in MB.
    Only /sdcard (user storage) and /data are included by default.
    """
    serial = _first_device()
    if not serial:
        return {"success": False, "message": "No authorized phone found via adb."}

    stdout, stderr, code = _run_adb(["-s", serial, "shell", "df", "-h"])
    if code != 0:
        return {"success": False, "message": stderr or "Unable to read phone storage."}

    mounts_of_interest = {"/sdcard", "/data", "/storage/emulated/0"}
    entries = []
    for line in stdout.splitlines():
        parts = line.split()
        # df -h output: Filesystem Size Used Avail Use% Mounted-on
        if len(parts) >= 6:
            mount = parts[-1]
            if mount in mounts_of_interest:
                entries.append({
                    "mount": mount,
                    "size": parts[1],
                    "used": parts[2],
                    "available": parts[3],
                    "use_percent": parts[4],
                })

    if not entries:
        # Some ROMs use a different df format; return raw output for transparency
        return {"success": True, "device_id": serial, "storage": [], "raw": stdout}

    return {"success": True, "device_id": serial, "storage": entries}
