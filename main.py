from jarvis.chat import JarvisChat

def main():
    jarvis = JarvisChat()
    print("Jarvis online.")
    print("Commands: 'history', 'clear', 'tokens', 'quit'\n")

    while True:
        user_input = input("You: ").strip()

        if not user_input:
            continue
        if user_input.lower() == "quit":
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

        jarvis.chat_streaming(user_input)

if __name__ == "__main__":
    main()