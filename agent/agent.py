"""Support agent built on the Claude API: tool use, persistent memory and retrieval (RAG).

Run:  ANTHROPIC_API_KEY=... python agent.py "How long do refunds take?"
The Anthropic client is injected, so tests run offline with a scripted fake client.
"""
import json
import os
import sys
from pathlib import Path

from memory import Memory
from rag import Index

MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
MAX_TURNS = 6

SYSTEM = (
    "You are a customer support assistant. Answer using the knowledge base via search_docs; "
    "cite the source file name. If the docs do not cover it, say so instead of guessing. "
    "Use save_note to remember durable facts the user tells you (name, plan, preferences) "
    "and recall_notes to use them later."
)

TOOLS = [
    {"name": "search_docs", "description": "Search the knowledge base. Returns the best matching passages with source file names.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "save_note", "description": "Remember a fact about the user for future conversations.",
     "input_schema": {"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}},
    {"name": "recall_notes", "description": "Return everything remembered about the user.",
     "input_schema": {"type": "object", "properties": {}}},
]


class Agent:
    def __init__(self, client, index, memory):
        self.client, self.index, self.memory = client, index, memory

    def run_tool(self, name, args):
        try:
            if name == "search_docs":
                return json.dumps(self.index.search(args["query"]))
            if name == "save_note":
                return self.memory.save(args["key"], args["value"])
            if name == "recall_notes":
                return json.dumps(self.memory.recall())
            return f"error: unknown tool {name}"
        except Exception as e:  # tool errors go back to the model, they must not crash the loop
            return f"error: {e}"

    def ask(self, question):
        messages = [{"role": "user", "content": question}]
        for _ in range(MAX_TURNS):
            resp = self.client.messages.create(
                model=MODEL, max_tokens=1024, system=SYSTEM, tools=TOOLS, messages=messages)
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason != "tool_use":
                return "".join(b.text for b in resp.content if b.type == "text")
            results = [
                {"type": "tool_result", "tool_use_id": b.id, "content": self.run_tool(b.name, b.input)}
                for b in resp.content if b.type == "tool_use"
            ]
            messages.append({"role": "user", "content": results})
        return "Sorry, I could not finish that request."


def main():
    import anthropic  # imported here so the tests do not need the package

    here = Path(__file__).parent
    agent = Agent(anthropic.Anthropic(), Index.from_dir(here / "sample_docs"), Memory(here / "memory.json"))
    print(agent.ask(" ".join(sys.argv[1:]) or "How long do refunds take?"))


if __name__ == "__main__":
    main()
