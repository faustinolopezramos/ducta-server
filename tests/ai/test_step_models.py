"""A model per step of a build: what a step leaves out is the server's."""

from __future__ import annotations

import pytest

from ducta_server.ai.config import load_config, save_config, update_config
from ducta_server.ai.errors import AIConfigError


def _file(tmp_path, text):
    path = tmp_path / "ai.toml"
    path.write_text(text)
    return path


BASE = 'provider = "ollama"\nmodel = "small"\nbase_url = "http://box:11434/v1"\n'


def test_a_step_takes_the_rest_from_the_server(tmp_path):
    path = _file(tmp_path, BASE + '[steps.configure]\nmodel = "large"\n')
    own = load_config(path, env={}, step="configure")
    assert (own.model, own.base_url) == ("large", "http://box:11434/v1")
    assert load_config(path, env={}, step="design").model == "small"
    assert load_config(path, env={}).model == "small"


def test_another_provider_brings_its_own_endpoint_and_key(tmp_path):
    path = _file(tmp_path, BASE + '[steps.configure]\nprovider = "anthropic"\nmodel = "claude-x"\n')
    own = load_config(path, env={}, step="configure")
    assert own.provider == "anthropic" and own.base_url is None
    assert own.api_key_env == "ANTHROPIC_API_KEY" and not own.is_local


def test_steps_survive_a_save_and_a_step_named_for_the_old_provider_does_not(tmp_path):
    path = _file(tmp_path, BASE)
    steps = {"interpret": {"model": "tiny"}, "configure": {"provider": "anthropic", "model": "c"}}
    save_config(update_config("ollama", {"steps": steps}, path), path)
    assert load_config(path, env={}).steps == steps
    save_config(update_config("ollama", {"model": "other"}, path), path)
    assert load_config(path, env={}).steps == steps  # not sent: kept
    moved = update_config("openai", {"model": "gpt"}, path)
    assert list(moved.steps) == ["configure"]
    save_config(update_config("ollama", {"steps": None}, path), path)
    assert "steps" not in path.read_text()


@pytest.mark.parametrize(
    "steps, said",
    [
        ({"cook": {"model": "x"}}, "Unknown step"),
        ({"design": {"api_key": "sk-1"}}, "unknown setting"),
        ({"design": {"provider": "openai_compatible", "model": "x"}}, "needs a base URL"),
    ],
)
def test_a_step_that_could_not_work_is_refused_when_saved(tmp_path, steps, said):
    with pytest.raises(AIConfigError, match=said):
        update_config("ollama", {"steps": steps}, _file(tmp_path, BASE))
