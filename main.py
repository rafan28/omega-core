"""
Jarvis Core — Terminal Interface.

Main entry point for the local terminal-based Jarvis experience.
Routes all messages through the ActionDispatcher first; if no action
is taken, falls back to normal RAG-enhanced LLM chat.
"""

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
from jarvis.dispatcher import ActionDispatcher
from jarvis.privacy import PrivacyManager
from jarvis.retention import MemoryRetention


def main():
    """Main terminal loop for Jarvis Core."""
    # Start tracker
    tracker = ActivityTracker(poll_interval=get("tracker_poll_interval", 30))
    tracker.start()

    # Initialize components
    jarvis = JarvisChat()
    memory = Memory()
    pipeline = EmbeddingPipeline()
    context_builder = ContextBuilder(pipeline=pipeline)
    summarizer = DailySummarizer(pipeline=pipeline)
    project_manager = ProjectManager()
    workspace_manager = WorkspaceManager()
    privacy_manager = PrivacyManager()
    retention = MemoryRetention(memory=memory, embedder=pipeline.embedder)

    # Initialize dispatcher
    dispatcher = ActionDispatcher(
        memory=memory,
        workspace_manager=workspace_manager,
        pipeline=pipeline,
    )

    # Start scheduler
    scheduler = JarvisScheduler()
    scheduler.schedule_daily_summary(summarizer, hour=get("summary_hour", 23), minute=get("summary_minute", 30))
    scheduler.schedule_embed_sync(pipeline, interval_minutes=get("embed_sync_interval_minutes", 15))
    if get("auto_cleanup", True):
        scheduler.schedule_weekly_cleanup(retention, hour=2, day_of_week="sun")
        scheduler.schedule_weekly_summary(summarizer, hour=3, day_of_week="sun")
    scheduler.start()

    print("Jarvis online. Tracking your activity.")
    print("Commands: 'history', 'clear', 'tokens', 'status', 'recent',")
    print("          'search <query>', 'embed', 'summarize', 'summaries',")
    print("          'projects', 'project <name>', 'workspaces',")
    print("          'launch <name>', 'snapshot <name>', 'sysinfo',")
    print("          'remember: <text>', 'pinned', 'privacy',")
    print("          'exclude app <name>', 'cleanup', 'cleanup dry', 'quit'\n")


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

        # ─── Privacy Commands ─────────────────────────────────────
        if user_input.lower() == "privacy":
            settings = privacy_manager.get_settings()
            print("\n=== Privacy Settings ===")
            print(f"Excluded apps: {', '.join(settings['excluded_apps']) or 'none'}")
            print(f"Redacted keywords: {', '.join(settings['excluded_title_keywords']) or 'none'}")
            print()
            continue

        if user_input.lower().startswith("exclude app "):
            app_name = user_input[12:].strip()
            result = privacy_manager.exclude_app(app_name)
            print(f"\n[Privacy] {result['message']}\n")
            continue

        if user_input.lower().startswith("include app "):
            app_name = user_input[12:].strip()
            result = privacy_manager.include_app(app_name)
            print(f"\n[Privacy] {result['message']}\n")
            continue

        # ─── Memory Cleanup ───────────────────────────────────────
        if user_input.lower() == "cleanup dry":
            stats = retention.run_cleanup(dry_run=True)
            print("\n=== Cleanup Dry Run ===")
            print(f"Cutoff date: {stats['cutoff_date']}")
            print(f"Retention: {stats['retention_days']} days")
            print(f"Activity entries to delete: {stats.get('activity_to_delete', 0)}")
            print()
            continue

        if user_input.lower() == "cleanup":
            confirm = input("[Jarvis] Run cleanup? This will delete old data. (y/n): ").strip().lower()
            if confirm in ["y", "yes"]:
                stats = retention.run_cleanup(dry_run=False)
                print("\n=== Cleanup Complete ===")
                print(f"Activity deleted: {stats['activity_deleted']}")
                print(f"Vectors removed: {stats['vectors_removed']}")
                print(f"Summaries deleted: {stats['summaries_deleted']}")
                print()
            else:
                print("Cleanup cancelled.\n")
            continue

        # ─── Pinned Memories ──────────────────────────────────────
        if user_input.lower().startswith("remember:"):
            content = user_input[9:].strip()
            if content:
                memory.pin_memory(content)
                print(f"\n[Jarvis] Pinned: \"{content}\"\n")
            else:
                print("[Jarvis] Nothing to remember. Usage: remember: <text>\n")
            continue

        if user_input.lower() == "pinned":
            pinned = memory.get_pinned_memories()
            if not pinned:
                print("No pinned memories yet.\n")
            else:
                print("\n=== Pinned Memories ===")
                for p in pinned:
                    print(f"  [{p['created_at'][:10]}] {p['content']}")
                print()
            continue

        # ─── Dispatcher: classify intent and route ────────────────
        dispatch_result = dispatcher.dispatch(user_input)

        if dispatch_result["action_taken"]:
            # Action was performed — show what happened
            print(f"\n[Jarvis Action] {dispatch_result['message']}\n")

            # Ask LLM to confirm/explain what happened
            action_context = (
                f"You just performed this action: {dispatch_result['message']}\n"
                f"Tool used: {dispatch_result['tool']}\n"
            )
            # Include any project context from resume mode
            extra_context = dispatch_result.get("result", {}).get("context", "")
            if extra_context:
                action_context += f"\nProject context:\n{extra_context}"

            jarvis.chat_streaming(
                f"Confirm what you just did: {dispatch_result['message']}",
                context=action_context,
            )
        else:
            # No action — normal RAG chat
            context = context_builder.build_prompt_context(user_input)
            jarvis.chat_streaming(user_input, context=context)


if __name__ == "__main__":
    main()