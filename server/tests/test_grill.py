"""Tests for server/core/grill.py: prompt tightening and length handling.

These tests verify:
1. The round-1 prompt template does not include cosmetic questions
2. The round-1 prompt template includes context window warning and efficiency rules
3. The round-1 prompt template instructs the model to read only mentioned files
4. The round-1 prompt template instructs the model to ask only checklist-changing questions
5. When a model response has done_reason 'length', the panel returns the warning and fresh-session offer
"""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, store


class FakeChat:
    """Records every request and answers by path, like the chat plugin would."""
    def __init__(self, transcript=None, fail=False):
        self.calls, self.transcript, self.fail = [], transcript or [], fail

    def __call__(self, req, timeout=None):
        if self.fail:
            raise urllib.error.URLError("connection refused")
        body = json.loads(req.data.decode()) if req.data else None
        path = req.full_url.split("://", 1)[1].split("/", 1)[1]
        self.calls.append((req.get_method(), "/" + path, body))
        if path == "api/chat/new":
            return io.BytesIO(json.dumps({"id": "chat-1-abc"}).encode())
        if path.endswith("/message"):
            return io.BytesIO(b'data: {"type": "chunk", "text": "Q1 - repo?"}\n\ndata: {"type": "done"}\n\n')
        if req.get_method() == "GET":
            return io.BytesIO(json.dumps({"transcript": self.transcript}).encode())
        return io.BytesIO(b"{}")


class GrillTestBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.root.mkdir()
        self.repos = Path(tmp.name) / "repos"
        self.repos.mkdir()
        self.proto = Path(tmp.name) / "protocol.md"
        self.proto.write_text("PROTOCOL TEXT: ask the whole frontier", encoding="utf-8")
        self.fake = FakeChat()
        self._saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", self._saved))

    def make_repo(self, name, readme=None, context=None, git_dir=True):
        d = self.repos / name
        d.mkdir()
        if git_dir:
            (d / ".git").mkdir()
        if readme:
            (d / "README.md").write_text(readme, encoding="utf-8")
        if context:
            (d / "CONTEXT.md").write_text(context, encoding="utf-8")
        return d

    def feature(self, request="build a thing"):
        return store.create_feature("Thing", request, self.root)


class PromptTighteningTests(GrillTestBase):
    def test_round1_prompt_includes_context_window_warning(self):
        """The round-1 prompt should mention the constrained context window."""
        slug = self.feature()
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        self.assertIn("constrained context window", seed.lower())
        self.assertIn(str(grill.num_ctx), seed)

    def test_round1_prompt_includes_read_only_mentioned_files_rule(self):
        """The round-1 prompt should instruct the model to read only mentioned files."""
        slug = self.feature()
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        self.assertIn("Only read files explicitly mentioned", seed)
        self.assertIn("Do not browse the repo", seed)

    def test_round1_prompt_includes_checklist_changing_questions_rule(self):
        """The round-1 prompt should instruct the model to ask only checklist-changing questions."""
        slug = self.feature()
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        self.assertIn("Only ask questions whose answers would change the checklist", seed)
        self.assertIn("Skip cosmetic questions", seed)

    def test_round1_prompt_includes_cosmetic_questions_list(self):
        """The round-1 prompt should list cosmetic questions to skip."""
        slug = self.feature()
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        # The prompt should mention cosmetic questions as examples to skip
        self.assertIn("chart type", seed)
        self.assertIn("color scheme", seed)
        self.assertIn("formatting preferences", seed)

    def test_round1_prompt_includes_efficiency_instruction(self):
        """The round-1 prompt should instruct the model to be efficient."""
        slug = self.feature()
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        self.assertIn("be efficient", seed.lower())
        self.assertIn("only ask what you cannot determine", seed)


class UnregisteredRepoTests(GrillTestBase):
    """Tests for the unregistered-repo fix: an existing repo that is not registered with agent-manager
    should be passed as a read-only root to the chat session, and the prompt should not claim
    unreadable repos are readable."""
    
    def test_start_passes_sibling_roots_for_unregistered_repo(self):
        """When the target repo exists on disk but is unregistered, start() should pass it as a siblingRoot."""
        slug = self.feature("repo: bomforge")
        # Create the unregistered repo
        self.make_repo("bomforge", readme="# BOM Forge")
        
        grill.start(slug, root=self.root, repos=self.repos)
        
        # Check that the new session call included siblingRoots
        new_calls = [c for c in self.fake.calls if c[1] == "/api/chat/new"]
        self.assertEqual(len(new_calls), 1)
        _, _, body = new_calls[0]
        self.assertIn("siblingRoots", body)
        self.assertEqual(len(body["siblingRoots"]), 1)
        self.assertEqual(body["siblingRoots"][0]["name"], "bomforge")
        self.assertTrue(body["siblingRoots"][0]["readOnly"])
    
    def test_build_seed_embeds_repo_content_for_existing_repo(self):
        """When the target repo exists, build_seed embeds its docs and tree."""
        slug = self.feature("repo: cadforge")
        self.make_repo("cadforge", readme="# CAD Forge", context="Context: CAD")
        
        seed, _stats = grill.build_seed(slug, self.root, self.repos, self.proto)
        self.assertIn("target repo `cadforge`", seed)
        self.assertIn("# CAD Forge", seed)
        self.assertIn("CONTEXT.md", seed)
    
    def test_build_seed_explains_refusal_for_unregistered_repo(self):
        """When the target repo is unregistered, the prompt explains how to interpret a refusal."""
        slug = self.feature("repo: bomforge")
        # Create the unregistered repo OUTSIDE the repos root (simulating /media/model-cache/github/bomforge)
        external_repos = Path(tempfile.gettempdir()) / "external-repos-test"
        external_repos.mkdir(exist_ok=True)
        unregistered = external_repos / "bomforge"
        unregistered.mkdir()
        (unregistered / ".git").mkdir()
        (unregistered / "README.md").write_text("# BOM Forge", encoding="utf-8")
        
        try:
            seed, _stats = grill.build_seed(slug, self.root, external_repos, self.proto)
            # The prompt should explain the refusal, not claim readability
            self.assertIn("not readable from this session", seed)
            self.assertIn("NOT that the repo is missing", seed)
        finally:
            import shutil
            shutil.rmtree(external_repos, ignore_errors=True)


class LengthHandlingTests(GrillTestBase):
    def test_done_reason_length_produces_warning_and_offer(self):
        """When a model response ends with done_reason 'length', the panel returns the warning and fresh-session offer."""
        slug = self.feature()
        grill.start(slug, root=self.root)
        
        # Create a fake that returns a done frame with done_reason 'length'
        class FakeChatWithLength(FakeChat):
            def __call__(self, req, timeout=None):
                if req.get_method() == "POST" and req.full_url.endswith("/message"):
                    # Return a stream that ends with done_reason: length
                    return io.BytesIO(b'data: {"type": "chunk", "text": "Some text"}\n\ndata: {"type": "done", "done_reason": "length"}\n\n')
                return super().__call__(req, timeout)
        
        grill._urlopen = FakeChatWithLength()
        lines = list(grill.stream_turn(slug, "chat-1-abc", "test message", self.root))
        
        # Parse the SSE frames
        frames = []
        for line in lines:
            if line.startswith("data:"):
                try:
                    frame = json.loads(line[5:].strip())
                    frames.append(frame)
                except json.JSONDecodeError:
                    pass
        
        # Find the session-offer frame
        offer_frames = [f for f in frames if f.get("type") == "session-offer"]
        self.assertEqual(len(offer_frames), 1, f"Expected one session-offer frame, got: {frames}")
        
        offer = offer_frames[0]
        self.assertIn("context limit", offer["message"].lower())
        self.assertIn("fresh session", offer["offer"].lower())
        self.assertIn("answers", offer)
        self.assertIn("last_request", offer)
    
    def test_compact_session_keeps_request_and_answers(self):
        """Compaction keeps the request, answered decisions, and last proposal; drops file dumps."""
        session = {
            "id": "chat-1-abc",
            "feature": "test-slug",
            "transcript": [
                {"role": "user", "text": "Build a thing"},  # Original request - kept
                {"role": "assistant", "text": "Q1: What do you want?"},  # Intermediate question - dropped
                {"role": "user", "text": "A widget", "marker": True},  # Answer - kept
                {"role": "assistant", "text": "Here's the proposal:\n```checklist-diff\n{\"ops\": []}\n```\n"},  # Proposal - kept
            ],
        }
        compacted = grill.compact_session(session)
        self.assertTrue(compacted["compacted"])
        compacted_transcript = compacted["compacted_transcript"]
        
        # Should keep the original request
        self.assertEqual(compacted_transcript[0]["role"], "user")
        self.assertEqual(compacted_transcript[0]["text"], "Build a thing")
        
        # Should keep the answer (stored as summary in compacted form)
        user_entries = [e for e in compacted_transcript if e.get("role") == "user" and "summary" in e]
        self.assertEqual(len(user_entries), 1)
        self.assertEqual(user_entries[0]["summary"], "A widget")
        
        # Should keep the proposal (as a summary)
        assistant_entries = [e for e in compacted_transcript if e.get("role") == "assistant"]
        self.assertEqual(len(assistant_entries), 1)
        self.assertIn("summary", assistant_entries[0])
    
    def test_would_exceed_ctx_returns_true_when_near_limit(self):
        """A session whose next turn would exceed num_ctx is compacted first."""
        # Create a session meta with high token usage
        meta = {
            "id": "chat-1-abc",
            "feature": "test-slug",
            "node": "feature",
            "provider": "local",
            "model": "test-model",
            "modelReason": "test",
            "account": None,
            "started": "2026-01-01T00:00:00",
            "saved": False,
            "seeded": True,
            "turns": 5,
            "prompt_eval_count": 40000,
            "eval_count": 5000,
        }
        # Create a transcript with some content
        transcript = [
            {"role": "user", "text": "Build a thing"},
            {"role": "assistant", "text": "Q1: What do you want?"},
            {"role": "user", "text": "A widget", "marker": True},
        ]
        # would_exceed_ctx should return True when usage is near the limit
        self.assertTrue(grill.would_exceed_ctx(meta, transcript))


if __name__ == "__main__":
    unittest.main()