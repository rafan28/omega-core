from jarvis.chat import JarvisChat
from jarvis.tracker import ActivityTracker
from jarvis.memory import Memory

def main():
    # Start activity tracker in background
    tracker = ActivityTracker(poll_interval=30)
    tracker.start()

    jarvis = JarvisChat()
    memory = Memory()

    print("Jarvis online. Tracking your activity.")
    print("Commands: 'history', 'clear', 'tokens', 'status', 'recent', 'quit'\n")

    while True:
        user_input = input("You: ").strip()

        if not user_input:
            continue

        if user_input.lower() == "quit":
            tracker.stop()
            break

        if user_input.lower() == "history":
            jarvis.show_history()
            continue

        if user_input.lower() == "clear":
            jarvis.clear_history()
            continue

        if user_input.lower() == "tokens":
            print(f"[~{jarvis.get_history_token_estimate()} tokens in context]\n")
            continue

        if user_input.lower() == "status":
            status = tracker.get_status()
            print(f"[Tracker] {status}\n")
            continue

        if user_input.lower() == "recent":
            entries = memory.get_recent_activity(5)
            print("\n=== Recent Activity ===")
            for e in entries:
                print(f"{e['app_name']:20} | {e['duration_sec']:4}s | {e['window_title']}")
            print()
            continue

        jarvis.chat_streaming(user_input)

if __name__ == "__main__":
    main()