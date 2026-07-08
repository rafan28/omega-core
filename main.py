from sched import scheduler

from jarvis.chat import JarvisChat
from jarvis.tracker import ActivityTracker
from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.context import ContextBuilder
from jarvis.summarizer import DailySummarizer
from jarvis.scheduler import JarvisScheduler
from jarvis.projects import ProjectManager
from jarvis.config import get

def main():
    # Start tracker
    tracker = ActivityTracker(poll_interval=get("tracker_poll_interval", 30))
    tracker.start()

    # Initialize components
    jarvis = JarvisChat()
    memory = Memory()
    pipeline = EmbeddingPipeline()
    context_builder = ContextBuilder()
    summarizer = DailySummarizer()
    project_manager = ProjectManager()

    # Start scheduler
    scheduler = JarvisScheduler()
    scheduler.schedule_daily_summary(summarizer, hour=get("summary_hour", 23), minute=get("summary_minute", 30))
    scheduler.schedule_embed_sync(pipeline, interval_minutes=get("embed_sync_interval_minutes", 15))
    scheduler.start()

    print("Jarvis online. Tracking your activity.")
    print("Commands: 'history', 'clear', 'tokens', 'status', 'recent',")
    print("          'search <query>', 'embed', 'summarize', 'summaries','projects', 'project <name>', 'quit'\n")

    while True:
        user_input = input("You: ").strip()

        if not user_input:
            continue
        if user_input.lower() == "quit":
            tracker.stop()
            scheduler.stop()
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
        if user_input.lower() == "summarize":
            summary = summarizer.summarize_day()
            if summary:
                print(f"\nToday's summary:\n{summary}\n")
            continue
        if user_input.lower() == "summaries":
            recent = summarizer.get_recent_summaries(7)
            if not recent:
                print("No summaries yet.\n")
            else:
                print("\n=== Recent Summaries ===")
                for s in recent:
                    print(f"{s['date']}: {s['summary']}\n")
            continue
        if user_input.lower() == "projects":
            print("\n=== Projects ===")
            print(project_manager.list_projects())
            print()
            continue

        if user_input.lower().startswith("project "):
            name = user_input[8:].strip()
            print(f"\n{project_manager.get_project_summary(name)}\n")
            continue

        # Normal chat with RAG context
        context = context_builder.build_prompt_context(user_input)
        jarvis.chat_streaming(user_input, context=context)

if __name__ == "__main__":
    main()