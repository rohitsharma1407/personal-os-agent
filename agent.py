from agent.conversation import AgentConversation
from devices.phone_node import get_connected_devices
from devices.device_registry import update_device
from system.health import analyze_system_health


def _startup_health_check():
    print("Running startup health check...")

    # Laptop
    try:
        health = analyze_system_health()
        status = health.get("status", "unknown")
        update_device("laptop", status="online")
        print(f"  Laptop : online  [{status}]")
    except Exception as err:
        print(f"  Laptop : error   [{err}]")

    # Phone
    try:
        phone = get_connected_devices()
        phone_status = phone.get("status", "unknown")
        update_device("phone", status=phone_status)
        if phone["connected"]:
            print(f"  Phone  : {phone_status}  (device: {phone['devices'][0]})")
        else:
            print(f"  Phone  : {phone_status}")
    except Exception as err:
        print(f"  Phone  : error   [{err}]")

    print()

def print_header():

    print()
    print("=" * 60)
    print("             PERSONAL AI AGENT")
    print("=" * 60)
    print()
    print("AI Brain: ONLINE")
    print("Type 'exit' to quit.")
    print()

def main():

    print_header()
    _startup_health_check()

    try:

        conversation = AgentConversation()

    except Exception as error:

        print()
        print("AI Brain initialization failed.")
        print(f"Error: {error}")
        print()

        return

    while True:

        try:

            user_message = input("You: ").strip()

        except (
            KeyboardInterrupt,
            EOFError
        ):

            print()
            print("Agent stopped.")
            break

        if not user_message:
            continue

        if user_message.lower() in (
            "exit",
            "quit",
            "bye"
        ):

            print()
            print("Agent shutting down.")
            break

        try:

            print()
            print("🧠 Thinking...")

            answer = conversation.run(
                user_message
            )

            print()
            print("Agent:")
            print(answer)
            print()

        except Exception as error:

            print()
            print("Agent error:")
            print(error)
            print()

if __name__ == "__main__":
    main()