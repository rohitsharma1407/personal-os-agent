def parse_command(command):
    command = command.lower().strip()

    if not command:
        return {
            "intent": "UNKNOWN",
            "confidence": 0.0
        }

    # System diagnosis
    system_keywords = [
        "check my pc",
        "check pc",
        "scan my pc",
        "scan pc",
        "system check",
        "system scan",
        "diagnose my pc",
        "diagnose pc",
        "pc health",
        "computer health",
        "why is my pc slow",
        "why is my computer slow",
        "pc slow",
        "computer slow"
    ]

    for keyword in system_keywords:
        if keyword in command:
            return {
                "intent": "SYSTEM_DIAGNOSIS",
                "confidence": 0.95
            }

    # RAM
    ram_keywords = [
        "check ram",
        "check my ram",
        "ram usage",
        "ram status",
        "memory usage",
        "memory status",
        "what is using my ram"
    ]

    for keyword in ram_keywords:
        if keyword in command:
            return {
                "intent": "RAM_ANALYSIS",
                "confidence": 0.95
            }

    # CPU
    cpu_keywords = [
        "check cpu",
        "cpu usage",
        "cpu status",
        "processor usage",
        "processor status"
    ]

    for keyword in cpu_keywords:
        if keyword in command:
            return {
                "intent": "CPU_ANALYSIS",
                "confidence": 0.95
            }

    # Storage
    storage_keywords = [
        "check storage",
        "check disk",
        "disk usage",
        "storage usage",
        "storage status",
        "disk status",
        "how much storage"
    ]

    for keyword in storage_keywords:
        if keyword in command:
            return {
                "intent": "STORAGE_ANALYSIS",
                "confidence": 0.95
            }

    # Network
    network_keywords = [
        "check network",
        "network status",
        "check internet",
        "internet status",
        "wifi status",
        "check wifi"
    ]

    for keyword in network_keywords:
        if keyword in command:
            return {
                "intent": "NETWORK_ANALYSIS",
                "confidence": 0.95
            }

    # Processes
    process_keywords = [
        "running processes",
        "top processes",
        "processes",
        "what is running",
        "which apps are running",
        "which applications are running"
    ]

    for keyword in process_keywords:
        if keyword in command:
            return {
                "intent": "PROCESS_ANALYSIS",
                "confidence": 0.95
            }

    # Actions
    if "open task manager" in command:
        return {
            "intent": "OPEN_TASK_MANAGER",
            "confidence": 1.0
        }

    if "open storage settings" in command:
        return {
            "intent": "OPEN_STORAGE_SETTINGS",
            "confidence": 1.0
        }

    if "open network settings" in command:
        return {
            "intent": "OPEN_NETWORK_SETTINGS",
            "confidence": 1.0
        }

    # Exit
    if command in ["exit", "quit", "bye"]:
        return {
            "intent": "EXIT",
            "confidence": 1.0
        }

    return {
        "intent": "UNKNOWN",
        "confidence": 0.0
    }
