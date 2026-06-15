import ollama

def chat (user_message):
    response = ollama.chat(
        model="llama3.2",
        messages=[
            {
                "role": "system",
                "content": "You are Jarvis, a local AI assistant running on the users Windows machine. Be concise and helpful."
            },
            {
                "role": "user",
                "content": user_message
            }
        ]
    )
    return response["message"]["content"]

while True:
    user_input=input("You: ")
    if user_input.lower() in ["exit","quit"]:
        break
    reply=chat(user_input)
    print(f"Jarvis: {reply}\n")