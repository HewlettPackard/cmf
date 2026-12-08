###
# Copyright (2024) Hewlett Packard Enterprise Development LP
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


#!/usr/bin/env python3
import argparse
import os

from cmflib.cmf_exception_handling import CmfInitComplete, CmfInitFailed, Neo4jArgumentNotProvided, GitConfigNotSet
from cmflib.cli.command import CmdBase
from cmflib.dvc_wrapper import (
    git_quiet_init,
    git_checkout_new_branch,
    git_initial_commit,
    git_add_remote,
    dvc_quiet_init,
    dvc_add_remote_repo,
    dvc_add_attribute,
    dvc_add_secret_attribute,
    check_git_config,
    git_add_or_modify_remote_url,
)
from cmflib.utils.cmf_config import CmfConfig
from cmflib.utils.helper_functions import is_git_repo
from cmflib.utils.helper_functions import generate_osdf_token, discover_bearer_token, OSDF_TOKEN_DISCOVER

class CmdInitOSDFRemote(CmdBase):
    def run(self, live):
        # Validate git configuration before proceeding
        if not check_git_config():
            raise GitConfigNotSet(missing_configs=["user.name", "user.email"])
        
        # User can provide different name for cmf configuration file using CONFIG_FILE environment variable.
        # If CONFIG_FILE is not provided, default file name is .cmfconfig
        cmf_config = os.environ.get("CONFIG_FILE", ".cmfconfig")

        # Validate that either --access-token, default token file, or (--key-id, --key-path, --key-issuer) are provided
        default_token_path = os.path.expanduser("~/.fdp/osdf_token")
        access_token_provided = self.args.access_token is not None
        default_token_exists = os.path.isfile(default_token_path)
        key_args_provided = (
            self.args.key_id is not None and
            self.args.key_path is not None and
            self.args.key_issuer is not None
        )

        discovered_token = None
        if not access_token_provided and not default_token_exists and not key_args_provided:
            discovered_token, discovered_source = discover_bearer_token()
            if not discovered_token:
                raise CmfInitFailed(
                    msg_str="Initialization cannot be completed. Please provide one of the following:\n"
                    "  1. --access-token <token or file path>\n"
                    "  2. A token file at ~/.fdp/osdf_token\n"
                    "  3. All of --key-id, --key-path, and --key-issuer\n"
                    "  4. A token found by WLCG discovery: $BEARER_TOKEN, $BEARER_TOKEN_FILE,\n"
                    "     $XDG_RUNTIME_DIR/bt_u<uid> or /tmp/bt_u<uid>"
                )

        attr_dict = {}
        # cmf_server_url is default parameter for cmf init command 
        # if user does not provide cmf-server-url, default value is http://127.0.0.1:80
        attr_dict["server-url"] = self.args.cmf_server_url
        CmfConfig.write_config(cmf_config, "cmf", attr_dict)

        # read --neo4j details and add to the exsting file
        if self.args.neo4j_user and self.args.neo4j_password and self.args.neo4j_uri:
            attr_dict = {}
            attr_dict["user"] = self.args.neo4j_user
            attr_dict["password"] = self.args.neo4j_password
            attr_dict["uri"] = self.args.neo4j_uri
            CmfConfig.write_config(cmf_config, "neo4j", attr_dict, True)
        elif (
            not self.args.neo4j_user
            and not self.args.neo4j_password
            and not self.args.neo4j_uri
        ):
            pass
        else:
            raise Neo4jArgumentNotProvided
        output = is_git_repo()
        if not output:
            branch_name = "master"
            print("Starting git init.")
            git_quiet_init()
            git_checkout_new_branch(branch_name)
            git_initial_commit()
            git_add_remote(self.args.git_remote_url)
            print("git init complete.")
        else:
            git_add_or_modify_remote_url(self.args.git_remote_url)
            print("git init complete.")

        print("Starting cmf init.")
        repo_type = "osdf"
        dvc_quiet_init()
        output = dvc_add_remote_repo(repo_type, self.args.path)
        if not output:
            raise CmfInitFailed
        print(output)
        #dvc_add_attribute(repo_type, "key_id", self.args.key_id)
        #dvc_add_attribute(repo_type, "key_path", self.args.key_path)
        #dvc_add_attribute(repo_type, "key_issuer", self.args.key_issuer)
        #Writing to an OSDF Remote is based on SSH Remote. With few additions
        #In addition to URL (including FQDN, port, path), we need to provide 
        #method=PUT, ask_password=false, auth=custom, custom_auth-header='Authorization'
        #password='Bearer + dynamically generated scitoken' (This token has a timeout of 15 mins so must be generated right before any push/pull) 
        dvc_add_attribute(repo_type,"method", "PUT")
        if self.args.no_ssl_verify:
            dvc_add_attribute(repo_type,"ssl_verify", "false")
        dvc_add_attribute(repo_type,"ask_password", "false")
        dvc_add_attribute(repo_type,"auth", "custom")
        dvc_add_attribute(repo_type,"custom_auth_header", "Authorization")

        # Determine the dynamic password based on --access-token, default token file, or key arguments
        token_source = ""  # Track the token source for config storage
        if access_token_provided:
            # --access-token can be a plain text token or a file path
            token_value = self.args.access_token
            if os.path.isfile(os.path.expanduser(token_value)):
                token_value = os.path.expanduser(token_value)
                # Read token from file
                with open(token_value, "r") as token_file:
                    token_str = token_file.read().strip()
                # Store the file path as token source
                token_source = token_value
            else:
                # Use token as plain text
                token_str = token_value
                # For raw tokens, we don't store the token itself, just mark it was provided
                token_source = "provided"
            dynamic_password = "Bearer " + token_str
        elif default_token_exists:
            # Read token from default location ~/.fdp/osdf_token
            with open(default_token_path, "r") as token_file:
                token_str = token_file.read().strip()
            dynamic_password = "Bearer " + token_str
            # Store the default token path so future operations can find it
            token_source = default_token_path
        elif discovered_token:
            # Re-discovered before each push/pull, so a refreshed token is picked up
            dynamic_password = "Bearer " + discovered_token
            token_source = OSDF_TOKEN_DISCOVER
            print(f"Using the bearer token from {discovered_source}; it is looked up again before each push and pull.")
        else:
            # Generate token using key_id, key_path, key_issuer
            dynamic_password = generate_osdf_token(self.args.key_id, self.args.key_path, self.args.key_issuer)
            token_source = ""

        dvc_add_secret_attribute(repo_type, "password", dynamic_password)

        attr_dict = {}
        attr_dict["path"] = self.args.path
        attr_dict["cache"] = self.args.cache
        attr_dict["key_id"] = self.args.key_id if self.args.key_id else ""
        attr_dict["key_path"] = self.args.key_path if self.args.key_path else ""
        attr_dict["key_issuer"] = self.args.key_issuer if self.args.key_issuer else ""
        # Store the token source: file path, "provided" for raw token, or empty if using key generation
        attr_dict["access_token"] = token_source
        attr_dict["ssl_verify"] = "false" if self.args.no_ssl_verify else "true"
        CmfConfig.write_config(cmf_config, "osdf", attr_dict, True)

        return CmfInitComplete()


def add_parser(subparsers, parent_parser):
    HELP = "Initialises remote OSDF directory as artifact repository."

    parser = subparsers.add_parser(
        "osdfremote",
        parents=[parent_parser],
        description="This command initialises remote OSDF directory as artifact repository for CMF.",
        help=HELP,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    required_arguments = parser.add_argument_group("required arguments")

    required_arguments.add_argument(
        "--path",
        required=True,
        help="Specify FQDN for OSDF directory path including port and path",
        metavar="<path>",
        default=argparse.SUPPRESS,
    )

    parser.add_argument(
        "--cache",
        help="Specify FQDN for OSDF cache path including port and path. For Ex. https://osdf-director.osg-htc.org/nrp/fdp/",
        metavar="<cache>",
        #default="https://osdf-director.osg-htc.org/nrp/fdp/",
        default="",
    )

    parser.add_argument(
        "--access-token",
        required=False,
        help="Specify a pre-generated token (plain text or path to a token file). If not provided, looks for token at ~/.fdp/osdf_token. Bypasses token generation via --key-id, --key-path, --key-issuer.",
        metavar="<access_token>",
        default=None,
    )

    parser.add_argument(
        "--key-id",
        required=False,
        help="Specify key_id for provided private key. eg. b2d3. Required if --access-token is not provided.",
        metavar="<key_id>",
        default=None,
    )

    parser.add_argument(
        "--key-path",
        required=False,
        help="Specify path for private key on local filesystem. eg. ~/.ssh/XXX.pem. Required if --access-token is not provided.",
        metavar="<key_path>",
        default=None,
    )

    parser.add_argument(
        "--key-issuer",
        required=False,
        help="Specify URL for Key Issuer. eg. https://t.nationalresearchplatform.org/XXX. Required if --access-token is not provided.",
        metavar="<key_issuer>",
        default=None,
    )

    parser.add_argument(
        "--no-ssl-verify",
        action="store_true",
        help="Do not verify the origin's and cache's TLS certificates (e.g. a self-signed test origin).",
    )

    required_arguments.add_argument(
        "--git-remote-url",
        required=True,
        help="Specify git repo url. eg: https://github.com/XXX/example.git",
        metavar="<git_remote_url>",
        default=argparse.SUPPRESS,
    )

    parser.add_argument(
        "--cmf-server-url",
        help="Specify cmf-server URL.",
        metavar="<cmf_server_url>",
        default="http://127.0.0.1:80",
    )

    parser.add_argument(
        "--neo4j-user",
        help="Specify neo4j user.",
        metavar="<neo4j_user>",
        # default=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--neo4j-password",
        help="Specify neo4j password.",
        metavar="<neo4j_password>",
        # default=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--neo4j-uri",
        help="Specify neo4j uri.eg bolt://localhost:7687",
        metavar="<neo4j_uri>",
        # default=argparse.SUPPRESS,
    )

    parser.set_defaults(func=CmdInitOSDFRemote)
