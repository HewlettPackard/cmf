###
# Copyright (2026) Hewlett Packard Enterprise Development LP
#
# Licensed under the Apache License, Version 2.0 (the "License");
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
###


"""Bearer-token support for requests from the cmf client to a cmf-server.

A cmf-server can require a Keycloak bearer token on its ``/api/v1`` routes
(``KEYCLOAK_AUTH_MODE=required``). This module finds the token the client
should send and builds the ``Authorization`` header for it.

The token is looked up in this order, and the first source that has one wins:

1. The ``CMF_SERVER_TOKEN`` environment variable (the raw token).
2. The ``CMF_SERVER_TOKEN_FILE`` environment variable: the path of a file
   holding the raw token, or the JSON response of the cmf-server's
   ``/api/v1/auth/token`` endpoint.

Both are per-user settings; nothing is stored in the project's cmf
configuration, which may be committed to git. With no token, no header is
sent, so servers with authentication off work as before. Tokens are never
logged, printed or placed in error messages.
"""

import json
import os
import re
from typing import Optional, Tuple

from cmflib.cmf_exception_handling import CmfServerAuthRequired, CmfServerForbidden, MsgFailure

# Environment variable holding a raw bearer token for the cmf-server.
CMF_SERVER_TOKEN_ENV = "CMF_SERVER_TOKEN"

# Environment variable holding the path of a file with the bearer token.
CMF_SERVER_TOKEN_FILE_ENV = "CMF_SERVER_TOKEN_FILE"

# RFC 6750 b64token. Checking it here keeps a malformed token out of the
# exception that requests raises for an invalid header value, which would
# otherwise include the token.
_BEARER_TOKEN_RE = re.compile(r"^[A-Za-z0-9\-._~+/]+=*$")


def _normalize_url(server_url: str) -> str:
    """Return the server URL without trailing slashes."""
    return server_url.rstrip("/")


def _validated(token: str, source: str) -> str:
    """Check that a token can be sent as a bearer token.

    Args:
        token: The token, already stripped of surrounding whitespace.
        source: Description of where the token came from, for the error message.

    Returns:
        The token unchanged.

    Raises:
        MsgFailure: If the token contains characters a bearer token cannot hold.
            The message names the source but not the token.
    """
    if not _BEARER_TOKEN_RE.match(token):
        raise MsgFailure(
            msg_str=f"ERROR: The cmf-server token from the {source} is not a valid bearer token."
        )
    return token


def _token_from_text(text: str) -> str:
    """Extract a token from the contents of a token file.

    The file can hold the raw token, or a JSON token response such as the
    one returned by the cmf-server's ``/api/v1/auth/token`` endpoint (with the
    token in ``access_token``, optionally wrapped in ``data``).

    Args:
        text: Contents of the file.

    Returns:
        The token, or an empty string if the file holds none.
    """
    text = text.strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except ValueError:
            return text
        if not isinstance(payload, dict):
            return ""
        if isinstance(payload.get("data"), dict):
            payload = payload["data"]
        return str(payload.get("access_token", "")).strip()
    return text


def read_token_file(path: str) -> str:
    """Read a bearer token from a file.

    Args:
        path: Path to the token file. ``~`` is expanded.

    Returns:
        The token.

    Raises:
        MsgFailure: If the file cannot be read or holds no valid token.
    """
    expanded = os.path.expanduser(path)
    try:
        with open(expanded, "r") as token_file:
            token = _token_from_text(token_file.read())
    except OSError:
        raise MsgFailure(msg_str=f"ERROR: Cannot read the cmf-server token file {path}.")
    if not token:
        raise MsgFailure(msg_str=f"ERROR: The cmf-server token file {path} holds no token.")
    return _validated(token, f"token file {path}")


def get_server_token(server_url: str) -> Tuple[Optional[str], Optional[str]]:
    """Find the bearer token to send to a cmf-server.

    Args:
        server_url: URL of the cmf-server.

    Returns:
        A ``(token, source)`` pair, where ``source`` describes where the token
        came from. Both are None if no token is configured.

    Raises:
        MsgFailure: If the token file cannot be read, or a token is malformed.
    """
    env_token = os.environ.get(CMF_SERVER_TOKEN_ENV, "").strip()
    if env_token:
        source = f"{CMF_SERVER_TOKEN_ENV} environment variable"
        return _validated(env_token, source), source

    token_file = os.environ.get(CMF_SERVER_TOKEN_FILE_ENV, "").strip()
    if token_file:
        return read_token_file(token_file), f"token file {token_file} ({CMF_SERVER_TOKEN_FILE_ENV})"

    return None, None


def get_auth_headers(server_url: str) -> dict:
    """Return the HTTP headers that authenticate a request to a cmf-server.

    Args:
        server_url: URL of the cmf-server.

    Returns:
        ``{"Authorization": "Bearer <token>"}`` if a token is configured,
        otherwise an empty dict.
    """
    token, _ = get_server_token(server_url)
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def check_server_response(response, server_url: str, token_source: Optional[str] = None,
                          step: Optional[str] = None):
    """Raise a clear error if the cmf-server refused a request for lack of a valid token or permission.

    Args:
        response: The ``requests.Response`` from the cmf-server.
        server_url: URL of the cmf-server.
        token_source: Where the token sent with the request came from, or None
            if no token was sent.
        step: What the request was, for example "metadata push".

    Returns:
        The response, if its status is neither 401 nor 403.

    Raises:
        CmfServerAuthRequired: If the status is 401.
        CmfServerForbidden: If the status is 403.
        Neither includes the token or the response body.
    """
    if response.status_code == 401:
        raise CmfServerAuthRequired(_normalize_url(server_url), token_source, step)
    if response.status_code == 403:
        raise CmfServerForbidden(_normalize_url(server_url), token_source, step)
    return response
