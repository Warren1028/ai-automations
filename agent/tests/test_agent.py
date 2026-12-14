import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import Agent  # noqa: E402
from memory import Memory  # noqa: E402
from rag import Index  # noqa: E402

DOCS = Path(__file__).resolve().parents[1] / "sample_docs"


def text(t):
    return NS(type="text", text=t)


def tool(id, name, **args):
    return NS(type="tool_use", id=id, name=name, input=args)


class FakeClient:
    """Plays back scripted responses and records what the agent sent."""
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw["messages"][:])
        return self.script.pop(0)


class RagTests(unittest.TestCase):
    def test_refund_question_finds_refund_doc(self):
        top = Index.from_dir(DOCS).search("how long do refunds take")[0]
        self.assertEqual(top["source"], "refunds.md")

    def test_password_question_finds_accounts_doc(self):
        top = Index.from_dir(DOCS).search("reset my password")[0]
        self.assertEqual(top["source"], "accounts.md")

    def test_no_overlap_returns_nothing(self):
        self.assertEqual(Index.from_dir(DOCS).search("zzzz qqqq"), [])


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mem = Memory(Path(self.tmp.name) / "m.json")
        self.idx = Index.from_dir(DOCS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_tool_loop_searches_then_answers(self):
        client = FakeClient([
            NS(stop_reason="tool_use", content=[tool("t1", "search_docs", query="refund time")]),
            NS(stop_reason="end_turn", content=[text("5 to 7 business days (refunds.md).")]),
        ])
        out = Agent(client, self.idx, self.mem).ask("How long do refunds take?")
        self.assertIn("5 to 7", out)
        result = client.calls[1][-1]["content"][0]
        self.assertEqual(result["tool_use_id"], "t1")
        self.assertIn("refunds.md", result["content"])

    def test_memory_persists_across_instances(self):
        client = FakeClient([
            NS(stop_reason="tool_use", content=[tool("t1", "save_note", key="plan", value="annual")]),
            NS(stop_reason="end_turn", content=[text("Noted.")]),
        ])
        Agent(client, self.idx, self.mem).ask("I am on the annual plan")
        reloaded = Memory(Path(self.tmp.name) / "m.json")
        self.assertEqual(reloaded.recall("plan"), "annual")

    def test_bad_tool_input_is_returned_not_raised(self):
        client = FakeClient([
            NS(stop_reason="tool_use", content=[tool("t1", "search_docs")]),  # missing query
            NS(stop_reason="end_turn", content=[text("ok")]),
        ])
        Agent(client, self.idx, self.mem).ask("hi")
        self.assertTrue(client.calls[1][-1]["content"][0]["content"].startswith("error:"))

    def test_gives_up_after_max_turns(self):
        loop = NS(stop_reason="tool_use", content=[tool("t", "recall_notes")])
        client = FakeClient([loop] * 10)
        self.assertIn("could not finish", Agent(client, self.idx, self.mem).ask("x"))


if __name__ == "__main__":
    unittest.main()
