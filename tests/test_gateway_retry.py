"""All requests use a scripted transport. The clock records waits without sleeping."""

from datetime import datetime, timezone
from email.utils import format_datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

import jf
from jobfinder import config, llm, profile, tailor


class Clock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        assert seconds > 0
        self.sleeps.append(seconds)


THROTTLE = (400, '{"error":"RateLimitError: too many requests"}')
LIMIT = (429, "rate limited")
OK = (200, "success")


@pytest.fixture
def gateway(monkeypatch):
    clock = Clock()
    state = SimpleNamespace(calls=0, script=[], headers={}, clock=clock, models=[])

    def post(*args, **kwargs):
        state.calls += 1
        state.models.append(kwargs["json"]["model"])
        status, text = state.script.pop(0)
        return SimpleNamespace(
            status_code=status, text=text, headers=state.headers, json=lambda: {"response": text}
        )

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", clock.sleep)
    monkeypatch.setattr(llm.random, "uniform", lambda low, high: high * 0.75)
    monkeypatch.setenv("ICA_API_KEY", "fixture-only")
    monkeypatch.delenv("ICA_FALLBACK_MODEL", raising=False)
    monkeypatch.setitem(config.PROVIDERS["ica"], "model", "primary")
    monkeypatch.setitem(config.PROVIDERS["ica"], "base_url", "https://gateway.example.test/v1")
    monkeypatch.delenv("JF_LLM_RETRY_WAIT_SECONDS", raising=False)
    return state


def ask(**kwargs):
    return llm.call_llm("test", "test", provider="ica", **kwargs)


def test_rate_limited_400_backs_off_and_recovers_after_three_attempts(gateway):
    gateway.script = [THROTTLE] * 4 + [OK]
    assert ask() == "success"
    assert gateway.clock.sleeps == [1.5, 3, 6, 12]


def test_fallback_honors_retry_after_switches_once_and_resets_per_call(gateway, monkeypatch):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", " secondary ")
    gateway.headers = {"Retry-After": "5"}
    gateway.script = [LIMIT, LIMIT, LIMIT, OK, OK]
    assert ask() == "success"
    assert llm.last_usage.model == "secondary"
    assert ask() == "success"
    assert gateway.models == ["primary", "primary", "secondary", "secondary", "primary"]
    assert gateway.clock.sleeps == [5, 5, 6]
    assert config.PROVIDERS["ica"]["model"] == "primary"


def test_fallback_does_not_reset_or_skip_retry_after_budget(gateway, monkeypatch):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    monkeypatch.setenv("JF_LLM_RETRY_WAIT_SECONDS", "9")
    gateway.headers = {"Retry-After": "5"}
    gateway.script = [LIMIT, LIMIT, OK]
    with pytest.raises(llm.GatewayThrottled, match="Waited 5 seconds"):
        ask()
    assert gateway.models == ["primary", "primary"]
    assert gateway.clock.sleeps == [5]


@pytest.mark.parametrize("kwargs,script,expected", [
    ({"retries": 3}, [LIMIT, LIMIT, OK], ["primary"] * 3),
    ({"model": "explicit"}, [LIMIT, LIMIT, OK], ["explicit"] * 3),
    ({}, [THROTTLE, THROTTLE, OK], ["primary"] * 3),
    ({}, [(503, "busy"), (503, "busy"), OK], ["primary"] * 3),
])
def test_no_switch_for_pinned_calls_or_other_errors(gateway, monkeypatch, kwargs, script, expected):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    gateway.script = script.copy()
    assert ask(**kwargs) == "success"
    assert gateway.models == expected


def test_ica_fallback_never_applies_to_another_provider(gateway, monkeypatch):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-only")
    monkeypatch.setenv("JF_LLM_RETRY_WAIT_SECONDS", "4.5")
    gateway.script = [LIMIT] * 3
    with pytest.raises(llm.GatewayThrottled):
        llm.call_llm("test", "test", provider="openai")
    assert gateway.models == [config.PROVIDERS["openai"]["model"]] * 3


def test_recorded_tailoring_model_matches_selected_output(gateway, monkeypatch, tmp_path, master_tex):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    gateway.script = [(200, '{"keywords":["Java"]}'), LIMIT, LIMIT, (200, master_tex)]
    result = tailor.run(profile.Profile(_master_tex=master_tex), "Java", "Example", "SDE",
                        output_dir=tmp_path, provider="ica", skip_compile=True, quiet=True)
    assert json.loads(Path(result.meta_path).read_text(encoding="utf-8"))["metadata_model"] == "primary"
    assert result.model == "secondary"
    assert result.provider == "ica"


def test_exhausted_budget_reports_actual_wait(gateway, monkeypatch):
    monkeypatch.setenv("JF_LLM_RETRY_WAIT_SECONDS", "7")
    gateway.script = [THROTTLE] * 4
    with pytest.raises(llm.GatewayThrottled, match=r"Waited 7 seconds"):
        ask()
    assert gateway.clock.sleeps == [1.5, 3, 2.5]
    assert gateway.calls == 4


@pytest.mark.parametrize(
    "status,body,error",
    [
        (401, "Unauthorized", llm.CredentialRejected),
        (403, "denied", llm.CredentialRejected),
        (400, "Unknown icaKey", llm.CredentialRejected),
        (400, "invalid API key", llm.CredentialRejected),
        (400, "Invalid request", llm.LLMError),
        (404, "model not found", llm.LLMError),
    ],
)
def test_client_error_is_never_replayed(gateway, status, body, error, monkeypatch):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    gateway.script = [(status, body + " sensitive echoed text")]
    with pytest.raises(error) as caught:
        ask()
    assert gateway.calls == 1 and not gateway.clock.sleeps
    assert "sensitive echoed" not in str(caught.value)


@pytest.mark.parametrize("limit", [THROTTLE, LIMIT])
def test_explicit_attempt_limit_preserves_one_shot_classifier_and_ping(gateway, monkeypatch, limit):
    monkeypatch.setenv("ICA_FALLBACK_MODEL", "secondary")
    gateway.script = [limit]
    with pytest.raises(llm.GatewayThrottled, match="Waited 0 seconds"):
        ask(retries=1)
    assert gateway.calls == 1 and not gateway.clock.sleeps


def test_zero_wait_disables_retries(gateway, monkeypatch):
    monkeypatch.setenv("JF_LLM_RETRY_WAIT_SECONDS", "0")
    gateway.script = [THROTTLE]
    with pytest.raises(llm.GatewayThrottled, match="Waited 0 seconds"):
        ask()
    assert gateway.calls == 1 and not gateway.clock.sleeps


@pytest.mark.parametrize("value", ["inf", "nan", "-1", "uncapped"])
def test_malformed_budget_fails_before_io(gateway, monkeypatch, value):
    monkeypatch.setenv("JF_LLM_RETRY_WAIT_SECONDS", value)
    with pytest.raises(llm.LLMError, match="JF_LLM_RETRY_WAIT_SECONDS"):
        ask()
    assert gateway.calls == 0


def test_retry_after_header_is_respected(gateway):
    gateway.headers = {"Retry-After": "45"}
    gateway.script = [(429, "limit"), OK]
    assert ask() == "success"
    assert gateway.clock.sleeps == [45]


def test_date_retry_after_exceeding_budget_does_not_retry_early(gateway, monkeypatch):
    monkeypatch.setattr(llm.time, "time", lambda: 0)
    date = format_datetime(datetime.fromtimestamp(600, timezone.utc), usegmt=True)
    gateway.headers = {"Retry-After": date}
    gateway.script = [(429, "limit")]
    with pytest.raises(llm.GatewayThrottled, match="Waited 0 seconds"):
        ask()
    assert gateway.calls == 1 and not gateway.clock.sleeps


def test_5xx_still_retries_transient_failure(gateway):
    gateway.script = [(503, "server busy"), OK]
    assert ask() == "success"
    assert gateway.clock.sleeps == [2]


def test_doctor_explains_throttling_without_regeneration_or_body_echo(
    gateway, monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(config, "DEFAULT_PROVIDER", "ica")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "doctor.db")
    gateway.script = [(400, "RateLimitError: too many requests; SENSITIVE INFO")]
    assert jf.main(["doctor", "--ping"]) == 1
    printed = capsys.readouterr().out
    assert "gateway throttling" in printed
    assert "regenerate" not in printed and "SENSITIVE" not in printed
    assert gateway.calls == 1 and not gateway.clock.sleeps
