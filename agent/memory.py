"""Persistent key/value memory for the agent, stored as a JSON file."""
import json
from pathlib import Path


class Memory:
    def __init__(self, path="memory.json"):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def save(self, key, value):
        self.data[key] = value
        self.path.write_text(json.dumps(self.data, indent=2))
        return f"saved {key}"

    def recall(self, key=None):
        if key is None:
            return dict(self.data)
        return self.data.get(key, "not found")
