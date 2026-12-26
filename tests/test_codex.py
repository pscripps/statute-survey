import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from statute_ops.codex_client import (
    CodexClient,
    SearchlessDiscoveryError,
    parse_codex_jsonl,
)
from statute_ops.runner import wiretapping
from statute_ops.sources import load_routes


class CodexCalls(unittest.TestCase):
    def test_search_evidence(self):
        """spec: Schema-locked distillation and blind judge #3"""
        events = [
            {
                "type": "item.started",
                "item": {"type": "web_search", "query": "ignored"},
            },
            {
                "type": "item.completed",
                "item": {"type": "web_search", "status": "failed", "query": "failed"},
            },
            {
                "type": "item.completed",
                "item": {"type": "web_search", "action": {"type": "other"}},
            },
            {
                "type": "item.completed",
                "item": {"type": "web_search", "action": {"query": "official code"}},
            },
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 20,
                    "cached_input_tokens": 5,
                    "output_tokens": 4,
                },
            },
        ]
        meta = parse_codex_jsonl("\n".join(map(json.dumps, events)))
        self.assertEqual(meta["search_count"], 1)
        self.assertEqual(meta["usage"], events[-1]["usage"])

    def test_isolation_and_schemas(self):
        """spec: Schema-locked distillation and blind judge #3"""
        calls = []
        search_event = json.dumps(
            {
                "type": "item.completed",
                "item": {"type": "web_search", "query": "official code"},
            }
        )

        def inspect_schema(schema):
            if isinstance(schema, list):
                for child in schema:
                    inspect_schema(child)
            if isinstance(schema, dict):
                if schema.get("type") == "object":
                    self.assertEqual(set(schema["required"]), set(schema["properties"]))
                    self.assertFalse(schema["additionalProperties"])
                for child in schema.values():
                    inspect_schema(child)

        def invoke(cmd, **kw):
            home = Path(kw["env"]["CODEX_HOME"])
            self.assertEqual(list(home.iterdir()), [home / "auth.json"])
            self.assertEqual(
                (home / "auth.json").readlink(),
                Path.home() / ".codex" / "auth.json",
            )
            disabled = {cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--disable"}
            self.assertTrue(
                {"shell_tool", "unified_exec", "apps", "plugins"} <= disabled
            )
            self.assertNotIn("OPENAI_API_KEY", kw["env"])
            self.assertEqual(
                cmd[cmd.index("-m") + 1],
                "gpt-6.3-astra" if len(calls) == 2 else "gpt-6-luna",
            )
            self.assertIn('model_reasoning_effort="low"', cmd)
            self.assertEqual(cmd[cmd.index("-s") + 1], "read-only")
            self.assertTrue(
                {
                    "--ignore-user-config",
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "--json",
                }
                <= set(cmd)
            )
            inspect_schema(
                json.loads(Path(cmd[cmd.index("--output-schema") + 1]).read_text())
            )
            Path(cmd[cmd.index("-o") + 1]).write_text("{}")
            calls.append((cmd, kw))
            return subprocess.CompletedProcess(
                cmd, 0, stdout=search_event if len(calls) == 1 else ""
            )

        client = CodexClient()
        brief = wiretapping()
        route = load_routes()["NY"]
        snap = {
            "requested_url": "official",
            "final_url": "official",
            "title": "section",
            "cleaned_text": "saved evidence",
            "private": "secret",
        }
        with (
            patch.dict(os.environ, OPENAI_API_KEY="offline-fixture"),
            patch("subprocess.run", side_effect=invoke),
        ):
            client.discover_state("NY", brief, route)
            client.distill_state("NY", brief, [snap], ["repair issue"])
            client.judge_state("NY", brief, {"overview": "row"}, [snap])
            with self.assertRaises(SearchlessDiscoveryError):
                client.discover_state("NY", brief, route)
        self.assertEqual(calls[0][0][:3], ["codex", "--search", "exec"])
        self.assertIn(
            f"tools.web_search.allowed_domains={json.dumps(route.official_domains)}",
            calls[0][0],
        )
        self.assertIn(route.entry_url, calls[0][1]["input"])
        self.assertNotIn("repair issue", calls[2][1]["input"])
        for cmd, kw in calls[1:3]:
            self.assertNotIn("--search", cmd)
            self.assertIn('web_search="disabled"', cmd)
            self.assertNotIn("secret", kw["input"])
            self.assertIn("saved evidence", kw["input"])
        self.assertEqual(len({kw["cwd"] for _, kw in calls}), 4)

    def test_query_list_counts_one_completed_search(self):
        def event(queries):
            return json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "web_search", "action": {"queries": queries}},
                }
            )

        result = parse_codex_jsonl(
            "\n".join(map(event, [[], [" "], ["official law", "official code"]]))
        )
        self.assertEqual(result["search_count"], 1)

    def test_expanded_buckets_and_separate_search_schema(self):
        from statute_ops.codex_client import CHECK_SCHEMA

        client = CodexClient()
        brief = wiretapping()
        with patch.object(client, "_call") as call:
            client.judge_state("NY", brief, {}, [])
            prompt, payload, *_ = call.call_args.args
            for column in payload["brief"]["columns"]:
                for value in ("other", "not_in_section"):
                    self.assertIn(value, prompt)
                    self.assertEqual(column["allowed_values"].count(value), 1)
            self.assertEqual(
                {c.name for c in brief.columns if c.core},
                {"consent", "civil_remedy", "criminal_penalty"},
            )
            self.assertIn("ordinary private", brief.columns[0].baseline_rule)
            client.check_statutory_completeness(
                "PA", brief, load_routes()["PA"], {}, ["httpshttps://example.org"]
            )
            args = call.call_args.args
            self.assertTrue(args[-1])
            self.assertEqual(args[2], CHECK_SCHEMA)
            self.assertEqual(
                set(CHECK_SCHEMA["properties"]),
                {"official_urls", "expected_cite_tokens"},
            )
            self.assertEqual(args[-1], load_routes()["PA"].official_domains)
            self.assertEqual(args[1]["rejected_urls"], ["httpshttps://example.org"])

    def test_empty_absence_quote_and_flagged_model(self):
        client = CodexClient()
        with patch.object(client, "_call") as call:
            client.distill_state(
                "AK", wiretapping(), [], model="gpt-6.3-astra", effort="medium"
            )
        instruction = call.call_args.args[0]
        self.assertIn(
            'not_in_section or not_addressed, leave verbatim_quote as an empty string ""',
            instruction,
        )
        self.assertIn("require_in_section", instruction)
        self.assertIn("Never fabricate a bucket", instruction)
        self.assertEqual(call.call_args.args[-2:], ("gpt-6.3-astra", "medium"))
        with patch.object(client, "_call") as judge:
            client.judge_state("AK", wiretapping(), {}, [])
        for prompt in (instruction, judge.call_args.args[0]):
            self.assertIn("baseline_rule", prompt)
            self.assertIn("boundary_examples", prompt)
