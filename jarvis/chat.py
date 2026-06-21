import ollama
from jarvis.config import get

class JarvisChat:
    def __init__(self):
        self.model = get("model","llama3.2")
        self.system_prompt = get("system_prompt", "You are Jarvis, a helpful local AI assistant.")
        self.conversation_history = []

    def _build_messages(self, user_message):
        """Build the full message list to send to Ollama."""
        self.conversation_history.append({
            "role": "user",
            "content": user_message
        })
        return [{"role": "system", "content": self.system_prompt}] + self.conversation_history

    def chat(self, user_message):
        """Non-streaming chat. Returns the full reply as a string."""
        messages = self._build_messages(user_message)

        response = ollama.chat(
            model=self.model,
            messages=messages
        )

        reply = response["message"]["content"]
        self.conversation_history.append({
            "role": "assistant",
            "content": reply
        })
        return reply

    def chat_streaming(self, user_message):
        """Streaming chat. Prints tokens as they arrive. Returns full reply."""
        messages = self._build_messages(user_message)

        full_reply = ""

        stream = ollama.chat(
            model=self.model,
            messages=messages,
            stream=True  # this is the only difference
        )

        print("Jarvis: ", end="", flush=True)

        for chunk in stream:
            token = chunk["message"]["content"]
            print(token, end="", flush=True)
            full_reply += token

        print("\n")  # newline after response finishes

        # Store complete reply in history
        self.conversation_history.append({
            "role": "assistant",
            "content": full_reply
        })

        return full_reply

    def clear_history(self):
        self.conversation_history = []
        print("Conversation cleared.\n")

    def show_history(self):
        if not self.conversation_history:
            print("No history yet.\n")
            return
        for message in self.conversation_history:
            role = "You" if message["role"] == "user" else "Jarvis"
            print(f"{role}: {message['content']}\n")

    def get_history_token_estimate(self):
        """Rough estimate of tokens currently in context."""
        total_chars = len(self.system_prompt)
        total_chars += sum(len(m["content"]) for m in self.conversation_history)
        return total_chars // 4  # rough chars-to-tokens conversion
