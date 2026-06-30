from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline

# First make sure there's some activity data
memory = Memory()
memory.log_activity("VS Code", "memory.py - jarvis-core", "jarvis-core", 300)
memory.log_activity("VS Code", "chat.py - jarvis-core", "jarvis-core", 180)
memory.log_activity("Chrome", "FAISS vector search documentation", "research", 120)
memory.log_activity("Chrome", "Python threading tutorial", "learning", 90)
memory.log_activity("VS Code", "tracker.py - jarvis-core", "jarvis-core", 240)
memory.log_activity("Obsidian", "day9 embeddings notes", "notes", 60)

# Now embed everything
pipeline = EmbeddingPipeline()
pipeline.embed_all()

# Search semantically
print("\n=== Search: 'python coding work' ===")
results = pipeline.search("python coding work", top_k=3)
for r in results:
    print(f"Score: {r['score']} | {r['text']}")

print("\n=== Search: 'reading documentation' ===")
results = pipeline.search("reading documentation", top_k=3)
for r in results:
    print(f"Score: {r['score']} | {r['text']}")

print("\n=== Search: 'jarvis project' ===")
results = pipeline.search("jarvis project", top_k=3)
for r in results:
    print(f"Score: {r['score']} | {r['text']}")