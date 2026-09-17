# Tool metadata: device_type, risk, permission, verification method
TOOL_METADATA = {
    "get_system_diagnosis":  {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_ram_status":        {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_cpu_status":        {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_storage_status":    {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_network_status":    {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_top_processes":     {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "open_task_manager":     {"device_type": "windows", "risk": "LOW_RISK",    "permission": "confirmation", "verification": "process"},
    "get_laptop_info":       {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_phone_devices":     {"device_type": "android", "risk": "READ_ONLY",   "permission": None,           "verification": "adb_devices"},
    "get_phone_info":        {"device_type": "android", "risk": "READ_ONLY",   "permission": None,           "verification": "adb_response"},
    "get_phone_battery":     {"device_type": "android", "risk": "READ_ONLY",   "permission": None,           "verification": "adb_response"},
    "get_phone_storage":    {"device_type": "android", "risk": "READ_ONLY",   "permission": None,           "verification": "adb_response"},
    "open_phone_app":        {"device_type": "android", "risk": "MEDIUM_RISK", "permission": "confirmation", "verification": "adb_foreground"},
    "open_laptop_app":       {"device_type": "windows", "risk": "LOW_RISK",    "permission": "confirmation", "verification": "process"},
    "compare_storage":           {"device_type": "any",     "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "list_devices":              {"device_type": "any",     "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "get_task_history":          {"device_type": "any",     "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
    "open_storage_settings":     {"device_type": "windows", "risk": "LOW_RISK",    "permission": "confirmation", "verification": "process"},
    "open_network_settings":     {"device_type": "windows", "risk": "LOW_RISK",    "permission": "confirmation", "verification": "process"},
    "agent_health_check":        {"device_type": "windows", "risk": "READ_ONLY",   "permission": None,           "verification": "response"},
}

_RAW_TOOLS = [
    {
        "name": "get_system_diagnosis",
        "description": "Collect and analyze the Windows PC hardware, performance, storage, network and top processes.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_ram_status",
        "description": "Get current RAM usage, used RAM and available RAM.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_cpu_status",
        "description": "Get current CPU usage percentage.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_storage_status",
        "description": "Get storage information for all available drives on the laptop.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_network_status",
        "description": "Get local Windows network interface status.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_top_processes",
        "description": "Get processes currently using the most RAM on the laptop.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "open_task_manager",
        "description": "Open Windows Task Manager after asking the user for permission.",
        "parameters": {
            "type": "object",
            "properties": {
                "device_id": {
                    "type": "string",
                    "description": "Optional target device ID. Defaults to the configured laptop device.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_laptop_info",
        "description": "Get hardware summary for the Windows laptop: OS, CPU, RAM, architecture.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_phone_devices",
        "description": "Check which Android phones are connected via adb and available for automation.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_phone_info",
        "description": "Get model, manufacturer, and Android version of the connected phone.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_phone_battery",
        "description": "Get battery level and charging status of the connected Android phone.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_phone_storage",
        "description": "Get storage usage (used, available, total) for the connected Android phone.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "open_phone_app",
        "description": (
            "Open a supported app on the connected Android phone, "
            "optionally typing a search query after it opens. "
            "Asks the user for permission before executing."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {
                    "type": "string",
                    "description": "Name of the app, e.g. spotify, whatsapp, youtube, chrome, gmail.",
                },
                "search_text": {
                    "type": "string",
                    "description": "Optional text to type/search after the app opens.",
                },
            },
            "required": ["app_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "open_laptop_app",
        "description": (
            "Open an allowlisted application on the Windows laptop. "
            "Supported apps: chrome, notepad, calculator, explorer, vscode, paint, wordpad."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {
                    "type": "string",
                    "description": "Name of the app to open, e.g. chrome, notepad, calculator.",
                },
                "device_id": {
                    "type": "string",
                    "description": "Optional target device ID. Defaults to the configured laptop device.",
                },
            },
            "required": ["app_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compare_storage",
        "description": "Compare storage usage on the laptop and the connected Android phone side by side.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_devices",
        "description": "List all registered devices (laptop and phone) with their current status and capabilities.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_task_history",
        "description": "Return the most recent tasks executed by the agent, including device, instruction, status, verification, and timestamp.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "string",
                    "description": "Number of recent tasks to return (1-50). Defaults to 10 if omitted.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "open_storage_settings",
        "description": "Open Windows Storage settings (Storage Sense) after asking the user for permission.",
        "parameters": {
            "type": "object",
            "properties": {
                "device_id": {
                    "type": "string",
                    "description": "Optional target device ID. Defaults to the configured laptop device.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "open_network_settings",
        "description": "Open Windows Network & Internet settings after asking the user for permission.",
        "parameters": {
            "type": "object",
            "properties": {
                "device_id": {
                    "type": "string",
                    "description": "Optional target device ID. Defaults to the configured laptop device.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "agent_health_check",
        "description": "Check whether the device agent's executor/transport pipeline is reachable. No side effects.",
        "parameters": {
            "type": "object",
            "properties": {
                "device_id": {
                    "type": "string",
                    "description": "Optional target device ID. Defaults to the configured laptop device.",
                }
            },
            "additionalProperties": False,
        },
    },
]

# OpenAI Chat Completions tool format
TOOLS = [{"type": "function", "function": t} for t in _RAW_TOOLS]


def get_tool_definition(tool_name):
    for tool in _RAW_TOOLS:
        if tool["name"] == tool_name:
            return tool
    return None


def validate_arguments(tool_name, arguments):
    definition = get_tool_definition(tool_name)
    if definition is None:
        raise ValueError(f"Tool '{tool_name}' is not allowed.")
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object.")

    schema = definition.get("parameters", {})
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))
    unknown = set(arguments) - set(properties)
    missing = required - set(arguments)

    if unknown:
        raise ValueError(f"Unknown argument(s): {', '.join(sorted(unknown))}")
    if missing:
        raise ValueError(f"Missing argument(s): {', '.join(sorted(missing))}")

    for name, value in arguments.items():
        expected = properties[name].get("type")
        if expected == "string" and not isinstance(value, str):
            raise ValueError(f"Argument '{name}' must be a string.")
        if expected == "string" and len(value) > 500:
            raise ValueError(f"Argument '{name}' is too long.")

    return True
