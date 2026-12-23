"""Tests for how 'cmf metadata push' reports a 401/403 from the cmf-server."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cmflib.cmf_exception_handling import CmfServerAuthRequired, CmfServerForbidden

SERVER = "http://cmf.example.org:8080"
TOKEN = "push-test-token"


@pytest.fixture
def push_module(monkeypatch):
    """Import the push command with the ml_metadata users stubbed out (conftest.py stubs ml_metadata)."""
    import cmflib
    for name in ["cmfquery", "cmf_merger", "cmf_federation"]:
        stub = MagicMock()
        monkeypatch.setitem(sys.modules, f"cmflib.{name}", stub)
        monkeypatch.setattr(cmflib, name, stub, raising=False)
    for name in ["cmflib.commands.metadata", "cmflib.commands.metadata.push",
                 "cmflib.commands.metadata.pull", "cmflib.commands.metadata.export"]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    from cmflib.commands.metadata import push
    return push


@pytest.fixture
def setup(push_module, mocker, monkeypatch, tmp_path):
    """A pipeline 'pipe' in a local mlmd with no env files or labels, and a tensorboard file."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CMF_SERVER_TOKEN", TOKEN)
    monkeypatch.delenv("CMF_SERVER_TOKEN_FILE", raising=False)
    (tmp_path / "mlmd").write_text("")
    (tmp_path / "events").write_text("tb")
    mocker.patch.object(push_module, "fetch_cmf_config_path", return_value=({}, "cfg"))
    mocker.patch.object(push_module.CmfConfig, "read_config", return_value={"cmf-server-url": SERVER})
    query = push_module.cmfquery.CmfQuery.return_value
    query.get_pipeline_names.return_value = ["pipe"]
    query.dumptojson.return_value = json.dumps({"Pipeline": []})
    query.get_all_executions_in_pipeline.return_value = MagicMock(empty=True)
    query.get_all_artifacts_by_context.return_value = MagicMock(empty=True)

    def command():
        args = SimpleNamespace(file_name=None, pipeline_name=["pipe"], execution_uuid=None,
                               tensorboard_path=[str(tmp_path / "events")])
        return push_module.CmdMetadataPush(args)
    return command


def responses(mocker, *statuses):
    out = []
    for status in statuses:
        resp = mocker.MagicMock(status_code=status, text="server-detail")
        resp.json.return_value = {"status": "success"}
        out.append(resp)
    return mocker.patch("cmflib.server_interface.server_interface.requests.post", side_effect=out)


@pytest.mark.parametrize("status,exc", [(401, CmfServerAuthRequired), (403, CmfServerForbidden)])
def test_refused_upload_after_push_says_push_succeeded(setup, mocker, status, exc):
    responses(mocker, 200, status)
    with pytest.raises(exc) as err:
        setup().run(None)
    message = err.value.handle()
    assert f"refused the tensorboard upload (HTTP {status})" in message or \
        f"not allowed the tensorboard upload (HTTP {status})" in message
    assert "The metadata push before it succeeded." in message
    assert TOKEN not in message and "server-detail" not in message


def test_refused_push_does_not_claim_success(setup, mocker):
    responses(mocker, 401)
    with pytest.raises(CmfServerAuthRequired) as err:
        setup().run(None)
    message = err.value.handle()
    assert "refused the metadata push (HTTP 401)" in message
    assert "succeeded" not in message


def test_successful_push_sends_the_token(setup, mocker):
    post = responses(mocker, 200, 200)
    result = setup().run(None)
    assert "pushed successfully" in result.handle()
    for c in post.call_args_list:
        assert c.kwargs["headers"] == {"Authorization": f"Bearer {TOKEN}"}
