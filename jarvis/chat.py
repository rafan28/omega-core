from jarvis.config import get

class JarvisChat:
    def __init__(self):
        self.model = get("model", "llama3.2")
        self.system_prompt = get("system_prompt", "You are Jarvis, a helpful local AI assistant.")
        self.conversation_history = []

    def _build_messages(self, user_message, context=None):
        """Build message list, optionally injecting retrieved context."""
        # If we have context, append it to the system prompt for this turn
        if context:
            augmented_system = (
                f"{self.system_prompt}\n\n"
                f"--- CONTEXT FROM USER'S ACTIVITY HISTORY ---\n"
                f"{context}\n"
                f"--- END CONTEXT ---\n\n"
                f"Use the above context to answer questions about the user's work and activity. "
                f"If the context doesn't contain relevant information, say so honestly."
            )
        else:
            augmented_system = self.system_prompt

        self.conversation_history.append({
            "role": "user",
            "content": user_message
        })

        return [{"role": "system", "content": augmented_system}] + self.conversation_history

    def chat(self, user_message, context=None):
        """Non-streaming chat with optional RAG context."""
        import ollama
        messages = self._build_messages(user_message, context)
        response = ollama.chat(model=self.model, messages=messages)
        reply = response["message"]["content"]
        self.conversation_history.append({
            "role": "assistant",
            "content": reply
        })
        return reply

    def chat_streaming(self, user_message, context=None):
        """Streaming chat with optional RAG context."""
        import ollama
        messages = self._build_messages(user_message, context)
        full_reply = ""
        stream = ollama.chat(model=self.model, messages=messages, stream=True)

        print("Jarvis: ", end="", flush=True)
        for chunk in stream:
            token = chunk["message"]["content"]
            print(token, end="", flush=True)
            full_reply += token
        print("\n")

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
        total_chars = len(self.system_prompt)
        total_chars += sum(len(m["content"]) for m in self.conversation_history)
        return total_chars // 4