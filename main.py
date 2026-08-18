from jarvis.chat import JarvisChat
from jarvis.tracker import ActivityTracker
from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.context import ContextBuilder
from jarvis.summarizer import DailySummarizer
from jarvis.scheduler import JarvisScheduler
from jarvis.projects import ProjectManager
from jarvis.config import get
from jarvis.workspaces import WorkspaceManager
from jarvis.actions import get_system_info, open_application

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
    workspace_manager = WorkspaceManager()

    # Start scheduler
    scheduler = JarvisScheduler()
    scheduler.schedule_daily_summary(summarizer, hour=get("summary_hour", 23), minute=get("summary_minute", 30))
    scheduler.schedule_embed_sync(pipeline, interval_minutes=get("embed_sync_interval_minutes", 15))
    scheduler.start()

    print("Jarvis online. Tracking your activity.")
    print("Commands: 'history', 'clear', 'tokens', 'status', 'recent',")
    print("          'search <query>', 'embed', 'summarize', 'summaries','projects', 'project <name>', 'workspaces', 'workspace <name>', 'sysinfo', 'quit'\n")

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
        if user_input.lower() == "workspaces":
            ws_list = workspace_manager.list_workspaces()
            if not ws_list:
                print("No workspaces yet. Create one with 'workspace create <name>'\n")
            else:
                print("\n=== Workspaces ===")
                for ws in ws_list:
                    apps = ", ".join(ws["apps"])
                    print(f"{ws['name']:20} | {ws['app_count']} apps | {apps}")
                print()
            continue

        if user_input.lower().startswith("launch "):
            name = user_input[7:].strip()
            result = workspace_manager.launch_workspace(name)
            print(f"\n{result}\n")
            continue

        if user_input.lower().startswith("snapshot "):
            name = user_input[9:].strip()
            result = workspace_manager.capture_snapshot(name)
            print(f"\nSnapshot captured: {result['windows_captured']} windows\n")
            continue

        if user_input.lower() == "sysinfo":
            info = get_system_info()
            print(f"\n=== System Info ===")
            print(f"CPU: {info['cpu_percent']}%")
            print(f"RAM: {info['ram_percent']}% ({info['ram_used_gb']}GB / {info['ram_total_gb']}GB)")
            print(f"Disk: {info['disk_percent']}%")
            print("\nTop processes:")
            for p in info.get("top_processes", []):
                print(f"  {p['name']:30} CPU: {p['cpu']}% MEM: {p['mem']}%")
            print()
            continue

        # Normal chat with RAG context
        context = context_builder.build_prompt_context(user_input)
        jarvis.chat_streaming(user_input, context=context)

if __name__ == "__main__":
    main()