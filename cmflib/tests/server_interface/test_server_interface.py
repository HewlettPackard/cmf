"""Tests that cmflib.server_interface sends the cmf-server bearer token."""

import logging

import pytest

from cmflib.cmf_exception_handling import CmfServerAuthRequired, CmfServerForbidden
from cmflib.server_interface import server_interface

SERVER = "http://cmf.example.org:8080"
TOKEN = "interface-test-token"


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Neither token variable set; returns a file to upload."""
    monkeypatch.delenv("CMF_SERVER_TOKEN", raising=False)
    monkeypatch.delenv("CMF_SERVER_TOKEN_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    upload = tmp_path / "upload.txt"
    upload.write_text("data")
    return str(upload)


def patch_post(mocker, status=200, text=""):
    return mocker.patch(
        "cmflib.server_interface.server_interface.requests.post",
        return_value=mocker.MagicMock(status_code=status, text=text),
    )


CALLS = [
    ("metadata push", lambda up: server_interface.call_mlmd_push("{}", SERVER, None, "pipe")),
    ("metadata pull", lambda up: server_interface.call_mlmd_pull(SERVER, "pipe", None)),
    ("tensorboard upload", lambda up: server_interface.call_tensorboard(SERVER, "pipe", "events", up)),
    ("python environment upload", lambda up: server_interface.call_python_env(SERVER, "env.txt", up)),
    ("label upload", lambda up: server_interface.call_label(SERVER, "labels.csv", up)),
]


def test_every_call_sends_the_bearer_header(env, mocker, monkeypatch):
    post = patch_post(mocker)
    monkeypatch.setenv("CMF_SERVER_TOKEN", TOKEN)
    for _, call in CALLS:
        call(env)
    assert post.call_count == 5
    for c in post.call_args_list:
        assert c.kwargs["headers"] == {"Authorization": f"Bearer {TOKEN}"}
        assert c.args[0].startswith(f"{SERVER}/api/v1/")


def test_token_file_is_sent(env, mocker, monkeypatch, tmp_path):
    post = patch_post(mocker)
    (tmp_path / "token").write_text(TOKEN)
    monkeypatch.setenv("CMF_SERVER_TOKEN_FILE", str(tmp_path / "token"))
    server_interface.call_mlmd_pull(SERVER, "pipe", None)
    assert post.call_args.kwargs["headers"] == {"Authorization": f"Bearer {TOKEN}"}


def test_no_token_sends_no_authorization_header(env, mocker):
    post = patch_post(mocker)
    for _, call in CALLS:
        call(env)
    for c in post.call_args_list:
        assert c.kwargs["headers"] == {}


def test_request_arguments_are_unchanged(env, mocker):
    post = patch_post(mocker)
    server_interface.call_mlmd_push("{}", SERVER, "uuid-1", "pipe")
    assert post.call_args.kwargs["json"] == {
        "exec_uuid": "uuid-1", "json_payload": "{}", "pipeline_name": "pipe"
    }


@pytest.mark.parametrize("step,call", CALLS)
def test_401_names_the_step(env, mocker, monkeypatch, step, call):
    patch_post(mocker, 401, "server-detail")
    monkeypatch.setenv("CMF_SERVER_TOKEN", TOKEN)
    with pytest.raises(CmfServerAuthRequired) as err:
        call(env)
    message = err.value.handle()
    assert f"refused the {step} (HTTP 401)" in message
    assert TOKEN not in message
    assert "server-detail" not in message


@pytest.mark.parametrize("step,call", CALLS)
def test_403_names_the_step(env, mocker, monkeypatch, step, call):
    patch_post(mocker, 403, "server-detail")
    monkeypatch.setenv("CMF_SERVER_TOKEN", TOKEN)
    with pytest.raises(CmfServerForbidden) as err:
        call(env)
    message = err.value.handle()
    assert f"not allowed the {step} (HTTP 403)" in message
    assert TOKEN not in message
    assert "server-detail" not in message


def test_other_errors_are_returned_to_the_caller(env, mocker):
    patch_post(mocker, 500)
    assert server_interface.call_mlmd_push("{}", SERVER, None, "pipe").status_code == 500


def test_token_not_logged(env, mocker, monkeypatch, caplog, capsys):
    patch_post(mocker)
    monkeypatch.setenv("CMF_SERVER_TOKEN", TOKEN)
    caplog.set_level(logging.DEBUG)
    for _, call in CALLS:
        call(env)
    out = capsys.readouterr()
    assert TOKEN not in caplog.text + out.out + out.err
