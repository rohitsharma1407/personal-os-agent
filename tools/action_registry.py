ACTIONS = {
    "system_rescan": {
        "name": "System Rescan",
        "description": "Collect system metrics again after an action.",
        "risk": "LOW",
    },

    "open_task_manager": {
        "name": "Open Task Manager",
        "description": "Open Windows Task Manager for process inspection.",
        "risk": "LOW",
    },

    "open_storage_settings": {
        "name": "Open Storage Settings",
        "description": "Open Windows storage settings.",
        "risk": "LOW",
    },

    "open_network_settings": {
        "name": "Open Network Settings",
        "description": "Open Windows network settings.",
        "risk": "LOW",
    },

    "open_laptop_app": {
        "name": "Open Laptop App",
        "description": "Open an allowlisted application on the Windows laptop.",
        "risk": "LOW",
    },

    "agent_health_check": {
        "name": "Agent Health Check",
        "description": (
            "No-op diagnostic action used to verify the executor/transport pipeline "
            "is reachable. Performs no OS-level side effects."
        ),
        "risk": "READ_ONLY",
    },
}

def get_action(action_id):
    return ACTIONS.get(action_id)

def list_actions():
    return ACTIONS
