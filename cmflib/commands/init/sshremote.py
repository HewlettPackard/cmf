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


#!/usr/bin/env python3
import argparse
import base64
import os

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
from cmflib.cmf_exception_handling import Neo4jArgumentNotProvided, CmfInitComplete, CmfInitFailed, DuplicateArgumentNotAllowed, MissingArgument, GitConfigNotSet

class CmdInitSSHRemote(CmdBase):
    def run(self, live):
        # Validate git configuration before proceeding
        if not check_git_config():
            raise GitConfigNotSet(missing_configs=["user.name", "user.email"])
        
        # User can provide different name for cmf configuration file using CONFIG_FILE environment variable.
        # If CONFIG_FILE is not provided, default file name is .cmfconfig
        cmf_config = os.environ.get("CONFIG_FILE", ".cmfconfig")
        
        cmd_args = {
            "path": self.args.path,
            "user": self.args.user,
            "port": self.args.port,
            "password": self.args.password,
            "git-remote-url": self.args.git_remote_url,
            "neo4j-user" : self.args.neo4j_user,
            "neo4j-password" :  self.args.neo4j_password,
            "neo4j_uri" : self.args.neo4j_uri
        }

        for arg_name, arg_value in cmd_args.items():
            if arg_value:
                if arg_value[0] == "":
                    raise MissingArgument(arg_name)
                elif len(arg_value) > 1:
                    raise DuplicateArgumentNotAllowed(arg_name,("--"+arg_name))
        
        attr_dict = {}
        # cmf_server_url is default parameter for cmf init command 
        # if user does not provide cmf-server-url, default value is http://127.0.0.1:80
        attr_dict["server-url"] = self.args.cmf_server_url
        CmfConfig.write_config(cmf_config, "cmf", attr_dict)

        # read --neo4j details and add to the exsting file
        if self.args.neo4j_user and self.args.neo4j_password and self.args.neo4j_uri:
            attr_dict = {}
            attr_dict["user"] = self.args.neo4j_user[0]
            attr_dict["password"] = self.args.neo4j_password[0]
            attr_dict["uri"] = self.args.neo4j_uri[0]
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
            git_add_remote(self.args.git_remote_url[0])
            print("git init complete.")
        else:
            git_add_or_modify_remote_url(self.args.git_remote_url[0])
            print("git init complete.")

        print("Starting cmf init.")
        repo_type = "ssh-storage"
        dvc_quiet_init()
        output = dvc_add_remote_repo(repo_type, self.args.path[0])
        if not output:
            raise CmfInitFailed
        print(output)
        dvc_add_attribute(repo_type, "user", self.args.user[0])
        # Encode the password in base64 before storing so it is not saved as plaintext.
        encrypted_password = base64.b64encode(self.args.password[0].encode("utf-8")).decode("utf-8")
        dvc_add_secret_attribute(repo_type, "password", encrypted_password)
        dvc_add_attribute(repo_type, "port", self.args.port[0])
        status = CmfInitComplete()
        return status



def add_parser(subparsers, parent_parser):
    HELP = "Initialises remote SSH directory as artifact repository."

    parser = subparsers.add_parser(
        "sshremote",
        parents=[parent_parser],
        description="This command initialises remote SSH directory as artifact repository for CMF.",
        help=HELP,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    required_arguments = parser.add_argument_group("required arguments")

    required_arguments.add_argument(
        "--path",
        required=True,
        help="Specify remote ssh directory path.",
        metavar="<path>",
        action="append",
        default=argparse.SUPPRESS,
    )

    required_arguments.add_argument(
        "--user",
        required=True,
        help="Specify username.",
        metavar="<user>",
        action="append",
        default=argparse.SUPPRESS,
    )

    required_arguments.add_argument(
        "--port",
        required=True,
        help="Specify port.",
        metavar="<port>",
        action="append",
        default=argparse.SUPPRESS,
    )

    required_arguments.add_argument(
        "--password",
        required=True,
        help="Specify password. This will be saved only on local",
        metavar="<password>",
        action="append",
        default=argparse.SUPPRESS,
    )

    required_arguments.add_argument(
        "--git-remote-url",
        required=True,
        help="Specify git repo url. eg: https://github.com/XXX/example.git",
        metavar="<git_remote_url>",
        action="append",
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
        action="append",
        # default=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--neo4j-password",
        help="Specify neo4j password.",
        metavar="<neo4j_password>",
        action="append",
        # default=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--neo4j-uri",
        help="Specify neo4j uri.eg bolt://localhost:7687",
        metavar="<neo4j_uri>",
        action="append",
        # default=argparse.SUPPRESS,
    )

    parser.set_defaults(func=CmdInitSSHRemote)
