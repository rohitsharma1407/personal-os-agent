from datetime import datetime

def create_action_report(action_result, verification=None):

    report = {
        "timestamp": datetime.now().isoformat(
            timespec="seconds"
        ),
        "action": action_result.get("action"),
        "success": action_result.get("success"),
        "message": action_result.get("message"),
    }

    if verification:
        report["verification"] = verification

    return report

def print_action_report(report):

    print()
    print("=" * 50)
    print("ACTION REPORT")
    print("=" * 50)

    print(f"Time    : {report['timestamp']}")
    print(f"Action  : {report['action']}")
    print(f"Success : {report['success']}")
    print(f"Message : {report['message']}")

    if "verification" in report:
        print()
        print("POST-ACTION SYSTEM STATUS")

        verification = report["verification"]

        print(
            f"CPU Usage       : "
            f"{verification['cpu_usage_percent']}%"
        )

        print(
            f"RAM Usage       : "
            f"{verification['ram_usage_percent']}%"
        )

        print(
            f"RAM Available   : "
            f"{verification['ram_available_gb']} GB"
        )

    print("=" * 50)
