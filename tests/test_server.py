"""Unit tests for agy-multi-model-collab MCP server (v1.1.0)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_PATH = REPO_ROOT / "scripts" / "server.py"


def _load_server_module(data_dir: Path):
    spec = importlib.util.spec_from_file_location("agy_bridge_server_test", SERVER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    old_argv = sys.argv[:]
    try:
        sys.argv = [str(SERVER_PATH), "--data-dir", str(data_dir)]
        spec.loader.exec_module(mod)
    finally:
        sys.argv = old_argv
    return mod


class TestBridgeServer(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.srv = _load_server_module(self.tmp_dir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sensitive_file_blocked_and_line_slice_and_utf8_truncation(self) -> None:
        # Sensitive files must be blocked
        env_secret = self.tmp_dir / ".env.local"
        env_secret.write_text("API_KEY=super-secret-value\n", encoding="utf-8")
        key_file = self.tmp_dir / "private.key"
        key_file.write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")
        auth_dir = self.tmp_dir / "auths"
        auth_dir.mkdir()
        auth_file = auth_dir / "acc1.json"
        auth_file.write_text('{"token":"abc"}', encoding="utf-8")

        out = self.srv._attach_files(
            "review this",
            [str(env_secret), str(key_file), str(auth_file), str(self.srv.ENV_FILE)],
        )
        self.assertNotIn("super-secret-value", out)
        self.assertNotIn("BEGIN PRIVATE KEY", out)
        self.assertEqual(out.count("sensitive file blocked by security policy"), 4)

        # Line slicing with path:start-end
        code_file = self.tmp_dir / "sample.py"
        code_file.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")
        sliced_out = self.srv._attach_files("check lines", [f"{code_file}:2-4"])
        self.assertIn('lines="2-4"', sliced_out)
        self.assertIn("2: line2", sliced_out)
        self.assertIn("4: line4", sliced_out)
        self.assertNotIn("1: line1", sliced_out)
        self.assertNotIn("5: line5", sliced_out)

        # UTF-8 safe truncation should never produce replacement character U+FFFD
        zh_file = self.tmp_dir / "zh.txt"
        zh_file.write_text("中文测试内容" * 50, encoding="utf-8")
        trunc_out = self.srv._attach_files("ok", [str(zh_file)], max_total_bytes=20, max_file_bytes=20)
        self.assertIn("[TRUNCATED]", trunc_out)
        self.assertNotIn("\ufffd", trunc_out)

    def test_external_teams_json_merge_and_invalid_fallback(self) -> None:
        custom_teams = {
            "my_team": {
                "title": "Custom Claude Team",
                "description": "Test custom team",
                "members": [
                    {
                        "role": "Reviewer",
                        "target": "anthropic:claude-sonnet-4-6",
                        "fallbacks": ["deepseek:deepseek-v4-pro"],
                        "system": "Review carefully.",
                    }
                ],
            }
        }
        self.srv.TEAMS_FILE.write_text(json.dumps(custom_teams), encoding="utf-8")
        teams, note = self.srv._load_teams()
        self.assertIn("my_team", teams)
        self.assertIn("core", teams)
        self.assertIn("loaded 1 custom team", note)

        # Corrupted JSON gracefully falls back to built-in defaults
        self.srv.TEAMS_FILE.write_text("{not valid json", encoding="utf-8")
        teams2, note2 = self.srv._load_teams()
        self.assertIn("core", teams2)
        self.assertIn("load error", note2)

    async def test_codex_disabled_by_default_skips_subprocess(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ENABLE_CODEX", None)
            with mock.patch("asyncio.create_subprocess_exec") as sp:
                res = await self.srv._read_codex_quota()
                sp.assert_not_called()
                self.assertFalse(res["enabled"])

    async def test_anthropic_messages_sse_streaming_and_usage(self) -> None:
        sse_payload = "\n".join(
            [
                'data: {"type":"message_start","message":{"model":"claude-sonnet-4-6","usage":{"input_tokens":120}}}',
                'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"Step 1 check."}}',
                'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Found P0 bug in line 42."}}',
                'data: {"type":"message_delta","usage":{"output_tokens":35}}',
                'data: {"type":"message_stop"}',
                "",
            ]
        ).encode("utf-8")

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers.get("x-api-key"), "test-ant-key")
            self.assertEqual(request.headers.get("anthropic-version"), "2023-06-01")
            self.assertTrue(str(request.url).endswith("/v1/messages"))
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse_payload,
            )

        real_client = httpx.AsyncClient

        def fake_client(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_client(*args, **kwargs)

        with mock.patch.object(httpx, "AsyncClient", side_effect=fake_client):
            out = await self.srv._call_anthropic_messages(
                base_url="https://api.anthropic.com",
                api_key="test-ant-key",
                model="claude-sonnet-4-6",
                prompt="check code",
                include_reasoning=True,
                timeout_sec=30,
            )
        self.assertIn("Found P0 bug in line 42.", out)
        self.assertIn("<reasoning>\nStep 1 check.\n</reasoning>", out)
        self.assertIn("prompt=120, completion=35, total=155", out)

        usage = self.srv._read_bridge_usage()
        self.assertEqual(usage["today_calls"], 1)
        self.assertEqual(usage["by_provider_today"]["anthropic"]["tokens"], 155)

    async def test_openai_compat_strips_stream_options_on_400(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            body = json.loads(request.content.decode("utf-8"))
            if calls["count"] == 1:
                self.assertIn("stream_options", body)
                return httpx.Response(400, text='{"error":"unsupported field stream_options"}')
            self.assertNotIn("stream_options", body)
            sse = (
                'data: {"model":"qwen4-max","choices":[{"delta":{"content":"Looks clean."}}]}\n'
                'data: [DONE]\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

        real_client = httpx.AsyncClient

        def fake_client(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_client(*args, **kwargs)

        with mock.patch.object(httpx, "AsyncClient", side_effect=fake_client):
            out = await self.srv._call_openai_compat(
                provider_label="dashscope:qwen4-max",
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                api_key="test-key",
                model="qwen4-max",
                prompt="hello",
                timeout_sec=30,
            )
        self.assertEqual(calls["count"], 2)
        self.assertIn("Looks clean.", out)

    async def test_run_team_auto_routes_to_configured_provider(self) -> None:
        # Simulate an external user who ONLY configured DEEPSEEK_API_KEY (no wb2api, no dashscope, no ofm)
        self.srv.ENV_FILE.write_text("DEEPSEEK_API_KEY=dummy-ds-key\n", encoding="utf-8")
        invoked: list[str] = []

        async def fake_ask_deepseek(prompt, model="deepseek-v4-pro", **kwargs):
            invoked.append(f"deepseek:{model}")
            return f"OK from {model}"

        clean_env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and k != "WB2API_DIR"}
        with mock.patch.dict(os.environ, clean_env, clear=True):
            with mock.patch.object(self.srv, "ask_deepseek", side_effect=fake_ask_deepseek):
                # Ensure local ~/.dsh doesn't count as configured during test
                with mock.patch.object(Path, "is_dir", return_value=False):
                    out = await self.srv.run_team(prompt="check 1+1", team="core", output_format="structured")
        self.assertEqual(len(invoked), 3)
        self.assertIn("OK from deepseek-v4-pro", out)
        self.assertIn("已自动路由至 `deepseek:deepseek-v4-pro`", out)

    def test_usage_log_rotation(self) -> None:
        self.srv._USAGE_LOG_MAX_BYTES = 500
        self.srv._USAGE_LOG_KEEP_LINES = 5
        for i in range(20):
            self.srv._log_usage(provider="deepseek", model=f"m{i}", ok=True, latency_ms=10, total_tokens=10)
        lines = self.srv.USAGE_LOG_FILE.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 10)
        self.assertIn('"m19"', lines[-1])


if __name__ == "__main__":
    unittest.main()
