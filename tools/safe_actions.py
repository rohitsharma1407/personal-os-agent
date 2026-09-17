import subprocess
import sys

# Explicit allowlist: display name -> executable path or ms-settings URI
_LAPTOP_APPS = {
    "chrome":       ["cmd", "/c", "start", "chrome"],
    "notepad":      ["notepad.exe"],
    "calculator":   ["calc.exe"],
    "explorer":     ["explorer.exe"],
    "vscode":       ["cmd", "/c", "start", "code"],
    "paint":        ["mspaint.exe"],
    "wordpad":      ["wordpad.exe"],
}


def open_task_manager():
    subprocess.Popen(
        ["taskmgr.exe"],
        shell=False
    )

    return {
        "success": True,
        "message": "Task Manager opened successfully."
    }

def open_storage_settings():
    subprocess.Popen(
        ["cmd", "/c", "start", "ms-settings:storagesense"]
    )

    return {
        "success": True,
        "message": "Windows Storage settings opened."
    }

def open_network_settings():
    subprocess.Popen(
        ["cmd", "/c", "start", "ms-settings:network-status"]
    )

    return {
        "success": True,
        "message": "Windows Network settings opened."
    }

def agent_health_check():
    """No-op diagnostic action: proves the executor/transport pipeline is
    reachable without launching a process or touching the filesystem."""
    return {
        "success": True,
        "message": "Device agent executor is reachable."
    }


def open_laptop_app(app_name):
    """Open an allowlisted Windows application by name."""
    key = app_name.lower().strip()
    cmd = _LAPTOP_APPS.get(key)
    if not cmd:
        allowed = ", ".join(sorted(_LAPTOP_APPS))
        return {
            "success": False,
            "message": f"'{app_name}' is not an allowlisted laptop app. Allowed: {allowed}",
        }
    try:
        subprocess.Popen(cmd, shell=False)
        return {"success": True, "message": f"{app_name} opened on laptop."}
    except FileNotFoundError:
        return {"success": False, "message": f"Could not find executable for '{app_name}'."}
    except OSError as err:
        return {"success": False, "message": f"Failed to open '{app_name}': {err}"}


def list_laptop_apps():
    return sorted(_LAPTOP_APPS.keys())