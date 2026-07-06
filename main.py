from jarvis.chat import JarvisChat
from jarvis.tracker import ActivityTracker
from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.context import ContextBuilder

def main():
    tracker = ActivityTracker(poll_interval=30)
    tracker.start()

    jarvis = JarvisChat()
    memory = Memory()
    pipeline = EmbeddingPipeline()
    context_builder = ContextBuilder()

    print("Jarvis online. Tracking your activity.")
    print("Commands: 'history', 'clear', 'tokens', 'status', 'recent', 'search <query>', 'embed', 'quit'\n")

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
            print(f"[Tracker] {tracker.get_status()}\n")
            continue
        if user_input.lower() == "recent":
            entries = memory.get_recent_activity(5)
            print("\n=== Recent Activity ===")
            for e in entries:
                print(f"{e['app_name']:20} | {e['duration_sec']:4}s | {e['window_title']}")
            print()
            continue
        if user_input.lower() == "embed":
            pipeline.embed_recent(limit=100)
            continue
        if user_input.lower().startswith("search "):
            query = user_input[7:].strip()
            results = pipeline.search(query, top_k=5)
            print(f"\n=== Search: '{query}' ===")
            for r in results:
                print(f"Score: {r['score']} | {r['text']}")
            print()
            continue
        if user_input.lower().startswith("context "):
            query = user_input[8:].strip()
            ctx = context_builder.build_prompt_context(query)
            print(f"\n=== Context for '{query}' ===")
            print(ctx or "No context found.")
            print()
            continue

        # For all normal chat messages — retrieve context and inject it
        context = context_builder.build_prompt_context(user_input)
        jarvis.chat_streaming(user_input, context=context)

if __name__ == "__main__":
    main()