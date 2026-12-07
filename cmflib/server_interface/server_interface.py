###
# Copyright (2023) Hewlett Packard Enterprise Development LP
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

import requests

from cmflib.utils.server_auth import check_server_response, get_server_token


def _post(url, url_to_pass, step, **kwargs):
    """Send a POST request to the cmf-server with its bearer token, if one is configured.

    Args:
        url: Base URL of the cmf-server, used to find the token.
        url_to_pass: Full URL of the API endpoint.
        step: What the request is, for error messages (for example "label upload").
        **kwargs: Passed on to ``requests.post``.

    Returns:
        The ``requests.Response``.

    Raises:
        CmfServerAuthRequired: If the server answers with HTTP 401.
        CmfServerForbidden: If the server answers with HTTP 403.
    """
    token, token_source = get_server_token(url)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.post(url_to_pass, headers=headers, **kwargs)
    return check_server_response(response, url, token_source, step)


# This function posts mlmd data to mlmd_push api on cmf-server
def call_mlmd_push(json_payload, url, exec_uuid, pipeline_name):
    url_to_pass = f"{url}/api/v1/mlmd/push"
    json_data = {"exec_uuid": exec_uuid, "json_payload": json_payload, "pipeline_name": pipeline_name}
    response = _post(url, url_to_pass, "metadata push", json=json_data)  # Post request
    # print("Status code -", response.status_code)
    return response


# This function gets mlmd data from mlmd_pull api from cmf-server
def call_mlmd_pull(url, pipeline_name, exec_uuid):
    url_to_pass = f"{url}/api/v1/mlmd/pull"
    response = _post(url, url_to_pass, "metadata pull", json={"pipeline_name":pipeline_name, "exec_uuid": exec_uuid})  
    return response


# This function posts tensorboard files to cmf-server
def call_tensorboard(url, pipeline_name, file_name, file_path):
    url_to_pass = f"{url}/api/v1/tensorboard"
    files = {'file': (file_name, open(file_path, 'rb'))}
    params = {'pipeline_name': pipeline_name}
    response = _post(url, url_to_pass, "tensorboard upload", files=files, params=params)
    return response


# This function posts env file to cmf-server
def call_python_env(url, file_name, file_path):
    url_to_pass = f"{url}/api/v1/python-env"
    files = {'file': (file_name, open(file_path, 'rb'))}
    response = _post(url, url_to_pass, "python environment upload", files=files)
    return response

def call_label(url, file_name, path):
    url_to_pass = f"{url}/api/v1/label"
    files = {'file': (file_name, open(path, 'rb'))}
    response = _post(url, url_to_pass, "label upload", files=files)
    return response
