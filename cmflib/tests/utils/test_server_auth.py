"""Tests for cmflib.utils.server_auth (bearer tokens for the cmf-server)."""

import json
import logging

import pytest

from cmflib.cmf_exception_handling import CmfServerAuthRequired, CmfServerForbidden, MsgFailure
from cmflib.utils import server_auth

SERVER = "http://cmf.example.org:8080"


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Isolate the environment: neither token variable is set."""
    monkeypatch.delenv(server_auth.CMF_SERVER_TOKEN_ENV, raising=False)
    monkeypatch.delenv(server_auth.CMF_SERVER_TOKEN_FILE_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_no_token_gives_no_header(env):
    assert server_auth.get_auth_headers(SERVER) == {}
    assert server_auth.get_server_token(SERVER) == (None, None)


def test_env_var_token(env, monkeypatch):
    monkeypatch.setenv("CMF_SERVER_TOKEN", "env-token")
    assert server_auth.get_auth_headers(SERVER) == {"Authorization": "Bearer env-token"}
    _, source = server_auth.get_server_token(SERVER)
    assert "CMF_SERVER_TOKEN" in source


@pytest.mark.parametrize("name", ["CMF_SERVER_TOKEN", "CMF_SERVER_TOKEN_FILE"])
def test_empty_env_vars_are_ignored(env, monkeypatch, name):
    monkeypatch.setenv(name, "   ")
    assert server_auth.get_auth_headers(SERVER) == {}


def test_token_file_raw(env, monkeypatch):
    (env / "token").write_text("file-token\n")
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token"))
    assert server_auth.get_auth_headers(SERVER) == {"Authorization": "Bearer file-token"}
    assert "CMF_SERVER_TOKEN_FILE" in server_auth.get_server_token(SERVER)[1]


def test_token_file_json_response(env, monkeypatch):
    (env / "token.json").write_text(
        json.dumps({"status": "success", "data": {"access_token": "json-token", "expires_in": 300}})
    )
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token.json"))
    assert server_auth.get_auth_headers(SERVER) == {"Authorization": "Bearer json-token"}


def test_token_file_json_without_wrapper(env, monkeypatch):
    (env / "token.json").write_text(json.dumps({"access_token": "bare-token"}))
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token.json"))
    assert server_auth.get_server_token(SERVER)[0] == "bare-token"


def test_env_token_wins_over_token_file(env, monkeypatch):
    (env / "token").write_text("file-token")
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token"))
    monkeypatch.setenv("CMF_SERVER_TOKEN", "env-token")
    assert server_auth.get_server_token(SERVER)[0] == "env-token"


def test_missing_token_file_fails(env, monkeypatch):
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "does-not-exist"))
    with pytest.raises(MsgFailure) as err:
        server_auth.get_auth_headers(SERVER)
    assert "does-not-exist" in err.value.handle()


@pytest.mark.parametrize("content", ["\n", '{"access_token": ""}', "[1, 2]"])
def test_token_file_without_token_fails(env, monkeypatch, content):
    (env / "token").write_text(content)
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token"))
    with pytest.raises(MsgFailure):
        server_auth.get_auth_headers(SERVER)


@pytest.mark.parametrize("bad", ["secret part\r\nX-Injected: 1", "secret token", "sécret"])
def test_malformed_env_token_is_refused_without_echo(env, monkeypatch, bad):
    monkeypatch.setenv("CMF_SERVER_TOKEN", bad)
    with pytest.raises(MsgFailure) as err:
        server_auth.get_auth_headers(SERVER)
    message = err.value.handle()
    assert "secret" not in message
    assert "CMF_SERVER_TOKEN" in message


def test_malformed_file_token_is_refused_without_echo(env, monkeypatch):
    (env / "token").write_text("secret with spaces")
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token"))
    with pytest.raises(MsgFailure) as err:
        server_auth.get_auth_headers(SERVER)
    assert "secret" not in err.value.handle()


@pytest.mark.parametrize("status", [200, 404, 500])
def test_check_server_response_passes_other_statuses(env, mocker, status):
    response = mocker.MagicMock(status_code=status)
    assert server_auth.check_server_response(response, SERVER) is response


def test_401_message_names_step_remedies_and_hides_body(env, mocker):
    response = mocker.MagicMock(status_code=401, text="body-with-details")
    with pytest.raises(CmfServerAuthRequired) as err:
        server_auth.check_server_response(
            response, SERVER + "/", "CMF_SERVER_TOKEN environment variable", "metadata pull"
        )
    message = err.value.handle()
    assert f"{SERVER} refused the metadata pull (HTTP 401)" in message
    assert "may have expired" in message
    assert "CMF_SERVER_TOKEN environment variable" in message
    assert "CMF_SERVER_TOKEN_FILE" in message
    assert "body-with-details" not in message
    assert "succeeded" not in message


def test_401_message_without_token(env, mocker):
    with pytest.raises(CmfServerAuthRequired) as err:
        server_auth.check_server_response(mocker.MagicMock(status_code=401), SERVER)
    assert "no bearer token is configured" in err.value.handle()


def test_401_message_names_completed_step(env):
    err = CmfServerAuthRequired(SERVER, None, "label upload", completed_step="metadata push")
    message = err.handle()
    assert "refused the label upload (HTTP 401)" in message
    assert "The metadata push before it succeeded." in message


def test_403_message(env, mocker):
    response = mocker.MagicMock(status_code=403, text="body-with-details")
    with pytest.raises(CmfServerForbidden) as err:
        server_auth.check_server_response(
            response, SERVER, "CMF_SERVER_TOKEN environment variable", "metadata push"
        )
    message = err.value.handle()
    assert "accepted the bearer token" in message
    assert "not allowed the metadata push (HTTP 403)" in message
    assert "body-with-details" not in message


def test_403_message_without_token_and_with_completed_step(env):
    message = CmfServerForbidden(SERVER, None, "tensorboard upload", "metadata push").handle()
    assert "accepted" not in message
    assert "refused the tensorboard upload (HTTP 403" in message
    assert "The metadata push before it succeeded." in message


@pytest.mark.parametrize("use_file", [False, True])
def test_token_never_in_any_output(env, monkeypatch, caplog, capsys, use_file):
    token = "never-show-this-token"
    if use_file:
        (env / "token").write_text(token)
        monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(env / "token"))
    else:
        monkeypatch.setenv("CMF_SERVER_TOKEN", token)
    caplog.set_level(logging.DEBUG)
    token_value, source = server_auth.get_server_token(SERVER)
    assert token_value == token
    errors = [
        CmfServerAuthRequired(SERVER, source, "metadata push"),
        CmfServerForbidden(SERVER, source, "metadata push", "metadata pull"),
    ]
    out = capsys.readouterr()
    texts = [caplog.text, out.out, out.err, source]
    for err in errors:
        texts += [err.handle(), str(err), repr(err)]
    for text in texts:
        assert token not in text
