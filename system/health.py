import psutil

def analyze_system_health():

    memory = psutil.virtual_memory()
    cpu_usage = psutil.cpu_percent(interval=1)

    health = {
        "status": "HEALTHY",
        "warnings": [],
        "recommendations": []
    }

    # CPU analysis
    if cpu_usage >= 90:
        health["status"] = "CRITICAL"
        health["warnings"].append(
            f"Very high CPU usage: {cpu_usage}%"
        )
        health["recommendations"].append(
            "Check high CPU consuming processes."
        )

    elif cpu_usage >= 75:
        if health["status"] == "HEALTHY":
            health["status"] = "WARNING"

        health["warnings"].append(
            f"High CPU usage: {cpu_usage}%"
        )

        health["recommendations"].append(
            "Check running applications and background processes."
        )

    # RAM analysis
    if memory.percent >= 90:
        health["status"] = "CRITICAL"

        health["warnings"].append(
            f"Very high RAM usage: {memory.percent}%"
        )

        health["recommendations"].append(
            "Close unnecessary applications and browser tabs."
        )

    elif memory.percent >= 80:
        if health["status"] == "HEALTHY":
            health["status"] = "WARNING"

        health["warnings"].append(
            f"High RAM usage: {memory.percent}%"
        )

        health["recommendations"].append(
            "Consider closing unnecessary applications."
        )

    # Storage analysis
    for partition in psutil.disk_partitions():

        try:
            usage = psutil.disk_usage(partition.mountpoint)

            if usage.percent >= 90:

                health["status"] = "CRITICAL"

                health["warnings"].append(
                    f"Low storage on {partition.mountpoint}: "
                    f"{usage.percent}% used"
                )

                health["recommendations"].append(
                    f"Free some storage space on {partition.mountpoint}."
                )

            elif usage.percent >= 80:

                if health["status"] == "HEALTHY":
                    health["status"] = "WARNING"

                health["warnings"].append(
                    f"Storage usage high on {partition.mountpoint}: "
                    f"{usage.percent}%"
                )

        except PermissionError:
            pass

    return health
