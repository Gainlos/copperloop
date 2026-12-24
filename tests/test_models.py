"""Credential selection is explicit and can be tested without any external requests."""

import pytest

from copperloop.cli import arguments, make_task
from copperloop.models import DEFAULT_MODEL, live_model


def test_dsh_is_explicit_and_does_not_mutate_env(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-test")
    (tmp_path / ".credentials.yaml").write_text(
        "refs:\n  DEEPSEEK_API_KEY: local-test\n  ANOTHER_KEY: unrelated\n"
    )
    model = live_model(DEFAULT_MODEL, dsh=True)
    assert model.model_name == "deepseek-flash"
    assert model.client.api_key == "local-test"
    assert model.client.base_url.host == "api.deepseek.com"
    assert live_model(DEFAULT_MODEL, dsh=False).client.api_key == "env-test"
    with pytest.raises(ValueError, match="restricted"):
        live_model("ollama:local", dsh=True)


def test_dsh_error_omits_yaml_content(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    (tmp_path / ".credentials.yaml").write_text("refs: [sensitive-test-data")
    with pytest.raises(ValueError) as exc:
        live_model(DEFAULT_MODEL, dsh=True)
    assert "sensitive-test-data" not in str(exc.value)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        live_model(DEFAULT_MODEL, dsh=False)


def test_custom_board_cannot_be_preapproved():
    with pytest.raises(SystemExit):
        arguments(["run", "--board", "mine.kicad_pcb", "--approve-sample"])


@pytest.mark.parametrize(
    "flag,value",
    [
        ("--max-attempts", "0"),
        ("--max-attempts", "5"),
        ("--min-coverage", "nan"),
        ("--min-coverage", "0"),
        ("--min-coverage", "101"),
        ("--allow-clearance", "0.05"),
    ],
)
def test_invalid_constraints(flag, value):
    with pytest.raises(ValueError):
        make_task(arguments(["run", flag, value]))
