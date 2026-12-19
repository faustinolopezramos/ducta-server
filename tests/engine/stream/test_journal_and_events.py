"""A streaming run's journal (ducta.stream.journal), its finished event, adaptive
history across runs, and the live alerts - on fakes, without a JVM."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from ducta import find_run, summarize
from ducta.stream import journal as journal_mod
from ducta.stream.journal import StreamRunJournal, load_run, recent_trigger_ms
from ducta.stream.pipeline_manager import StreamingPipelineManager

NODE = {"name": "n", "input": {"format": "rate"}, "output": {"format": "console"}}


class TestAlertDelivery:
    def _rules(self, when):
        from ducta_server.project_sections import AlertRule

        return [
            AlertRule.model_validate(
                {"when": when, "channels": [{"type": "webhook", "url_env": "HOOK"}]}
            )
        ]

    def _store(self, monkeypatch, rules):
        class Store:
            root = Path("/proj")

            def project(self):
                return type("P", (), {"project": type("Q", (), {"server": {"alerts": rules}})()})()

        monkeypatch.setattr(
            "ducta_server.projects.store.store.V2ProjectStore.detect",
            staticmethod(lambda path: Store()),
        )

    def test_a_rule_naming_the_kind_gets_one_message(self, monkeypatch):
        from ducta_server.server.services.alerts import notify_stream_event

        self._store(monkeypatch, self._rules(["stream_quarantine"]))
        monkeypatch.setenv("HOOK", "http://hook")
        sent = []
        event = {
            "kind": "stream_quarantine",
            "pipeline": "p",
            "node": "n",
            "rows": 4,
            "batches": 2,
            "run_id": "r",
        }
        result = notify_stream_event(
            "/proj", "proj", "dev", event, post=lambda url, body: sent.append(body)
        )

        assert result == [{"channel": "webhook", "ok": True}]
        assert "4 row(s) quarantined in 2 batch(es)" in sent[0]["text"]
        assert sent[0]["kind"] == "stream_quarantine"

    def test_other_kinds_and_recoveries_send_nothing(self, monkeypatch):
        from ducta_server.server.services.alerts import notify_stream_event

        self._store(monkeypatch, self._rules(["stream_failed"]))
        monkeypatch.setenv("HOOK", "http://hook")
        sent = []
        post = lambda url, body: sent.append(body)  # noqa: E731
        notify_stream_event(
            "/proj", "p", "dev", {"kind": "stream_quarantine", "pipeline": "p"}, post=post
        )
        notify_stream_event(
            "/proj", "p", "dev", {"kind": "stream_recovered", "pipeline": "p"}, post=post
        )
        assert sent == []


class TestJournalStatusForTheApi:
    def test_an_interrupted_run_is_shown_from_its_journal(self, tmp_path):
        from ducta_server.server.services.streaming_status import journal_pipeline_status

        journal = StreamRunJournal(str(tmp_path), "p", "r1", "e1", ["n"])
        journal.record(
            "batch",
            {"node": "n", "batch_id": 9, "rows_written": 1, "rows_quarantined": 4, "gate": "block"},
        )
        run = load_run(journal.dir)
        run["status"] = "interrupted"

        status = journal_pipeline_status(run)
        assert status.from_journal and status.status == "interrupted"
        assert status.run_id == "r1"
        node = status.nodes[0]
        assert (node.node, node.state, node.rows_quarantined, node.gate, node.last_batch_id) == (
            "n",
            "unknown",
            4,
            "block",
            9,
        )
