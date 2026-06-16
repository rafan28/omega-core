import ollama
import json

def load_config():
    with open("config.json", "r") as f:
        return json.load(f)

class JarvisChat:
    def __init__(self):
        config = load_config()
        self.model = config["model"]
        self.system_prompt = config["system_prompt"]
        self.conversation_history = []

    def chat(self, user_message):
        # Add user message to history
        self.conversation_history.append({
            "role": "user",
            "content": user_message
        })

        # Build the full message list: system prompt + history
        messages = [{"role": "system", "content": self.system_prompt}] + self.conversation_history

        # Send to Ollama
        response = ollama.chat(
            model=self.model,
            messages=messages
        )

        assistant_reply = response["message"]["content"]

        # Add Jarvis's reply to history too
        self.conversation_history.append({
            "role": "assistant",
            "content": assistant_reply
        })

        return assistant_reply

    def clear_history(self):
        self.conversation_history = []
        print("Conversation history cleared.")

    def show_history(self):
        if not self.conversation_history:
            print("No conversation history yet.")
            return
        for message in self.conversation_history:
            role = "You" if message["role"] == "user" else "Jarvis"
            print(f"{role}: {message['content']}\n")


if __name__ == "__main__":
    jarvis = JarvisChat()
    print("Jarvis is running. Type 'history' to see conversation, 'clear' to reset, 'quit' or 'exit' to exit.\n")

    while True:
        user_input = input("You: ").strip()
        if not user_input:
            continue
        if user_input.lower() == "quit" or user_input.lower() == "exit":
            break
        if user_input.lower() == "history":
            jarvis.show_history()
            continue
        if user_input.lower() == "clear":
            jarvis.clear_history()
            continue
        reply = jarvis.chat(user_input)
        print(f"Jarvis: {reply}\n")