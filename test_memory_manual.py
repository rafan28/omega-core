from jarvis.memory import Memory

memory = Memory()

# Log some fake activity
memory.log_activity("VS Code", "chat.py - jarvis-core", "jarvis-core", 120)
memory.log_activity("Chrome", "FAISS documentation", "jarvis-core", 45)
memory.log_activity("VS Code", "memory.py - jarvis-core", "jarvis-core", 300)
memory.log_activity("Discord", "general", None, 60)
memory.log_activity("VS Code", "main.py - jarvis-core", "jarvis-core", 90)

# Check recent activity
print("=== Recent Activity ===")
for entry in memory.get_recent_activity(5):
    print(f"{entry['app_name']} | {entry['window_title']} | {entry['duration_sec']}s")

# Check today's stats
print("\n=== Today's Stats ===")
stats = memory.get_todays_summary_stats()
print(f"Entries: {stats['total_entries']}")
print(f"Total time: {stats['total_seconds']}s")
print(f"Unique apps: {stats['unique_apps']}")

# Check active projects
print("\n=== Active Projects ===")
for project in memory.get_active_projects():
    print(f"{project['project']} ({project['activity_count']} entries)")