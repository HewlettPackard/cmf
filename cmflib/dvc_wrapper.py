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

import os
import subprocess
# Error: Skipping analyzing "dvc.api": module is installed, but missing library stubs or py.typed marker
import dvc.api  # type: ignore
# Error: Skipping analyzing "dvc.exceptions": module is installed, but missing library stubs or py.typed marker
import dvc.exceptions   # type: ignore
import typing as t

import logging

logger = logging.getLogger(__name__)

def check_git_remote() -> bool:
    process: subprocess.Popen
    commit = ""
    git_remote_configured = False
    try:
        process = subprocess.Popen(['git', 'remote', 'show'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # output = process.stdout.readline()
        output, error = process.communicate(timeout=60)

        remote = output.strip()
        if remote:
            git_remote_configured = True
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        logger.error(f"[check_git_remote] Unexpected {err}, {type(err)}")
        logger.error(f"[check_git_remote] Unexpected {outs}")
        logger.error(f"[check_git_remote] Unexpected {errs}")
    return git_remote_configured


def check_default_remote() -> bool:
    process: subprocess.Popen
    dvc_configured = False
    try:
        process = subprocess.Popen(['dvc', 'config', 'core.remote'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # output = process.stdout.readline()
        output, error = process.communicate(timeout=60)

        remote = output.strip()
        if remote:
            dvc_configured = True
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        logger.error(f"[check_default_remote] Unexpected {err}, {type(err)}")
        logger.error(f"[check_default_remote] Unexpected {outs}")
        logger.error(f"[check_default_remote] Unexpected {errs}")
    return dvc_configured


def dvc_get_url(folder: str, retry: bool = False, repo: str = "") -> str:
    url = ""
    try:
        if not repo and not repo.isspace():
            url = dvc.api.get_url(folder)
        else:
            url = dvc.api.get_url(folder, repo)
    except dvc.exceptions.PathMissingError as err:
        if not retry:
            logger.warning(f"[dvc_get_url] Retrying with full path")
            folder = os.path.join(os.getcwd(), folder)
            url = dvc_get_url(folder, True)
        else:
            logger.error(f"[dvc_get_url] dvc.exceptions.PathMissingError Caught  Unexpected {err}, {type(err)}")
    except dvc.exceptions.OutputNotFoundError as err:
        if not retry:
            filename = folder.split('/')[-1]
            folder = os.path.join(os.getcwd() , filename)
            url = dvc_get_url(folder, True)

    except Exception as err:
        logger.error(f"[dvc_get_url] Unexpected {err}, {type(err)}")
    return url


def dvc_get_hash(folder: str, repo: str = "") -> str:
    c_hash = ""
    try:
        url = dvc_get_url(folder, False, repo)
        url_list = url.split('/')
        len_list = len(url_list)
        c_hash = ''.join(url_list[len_list - 2:len_list])

    except dvc.exceptions.PathMissingError as err:
        logger.error(f"[dvc_get_hash] dvc.exceptions.PathMissingError Caught  Unexpected {err}, {type(err)}")
    except Exception as err:
        logger.error(f"[dvc_get_hash] Unexpected {err}, {type(err)}")
    return c_hash


def check_git_repo() -> bool:
    process: subprocess.Popen
    is_git_repo = False
    try:
        process = subprocess.Popen(['git',
                                    'rev-parse',
                                    '--is-inside-work-tree'],
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,
                                   universal_newlines=True)
        # output = process.stdout.readline()
        output, error = process.communicate(timeout=60)
        is_git_repo = output.strip().lower() == 'true'  # Ensure function returns a bool (Fix MyPy error: Function is expected to return bool but returns str)
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        logger.error(f"[check_git_repo] Unexpected {err}, {type(err)}")
        logger.error(f"[check_git_repo] Unexpected {outs}")
        logger.error(f"[check_git_repo] Unexpected {errs}")
    return is_git_repo


def check_git_config() -> bool:
    """
    Verifies that git user.name and user.email are configured on the system.
    These are required for git commits to work properly.
    
    Returns:
        bool: True if both user.name and user.email are configured, False otherwise
    """
    process: subprocess.Popen
    git_config_valid = False
    try:
        # Check git user.name
        process = subprocess.Popen(['git', 'config', 'user.name'],
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,
                                   universal_newlines=True)
        user_name, stderr_name = process.communicate(timeout=60)
        user_name = user_name.strip()
        user_name_return_code = process.returncode
        
        logger.debug(f"[check_git_config] Git user.name check - Return code: {user_name_return_code}, Value: '{user_name}', Stderr: '{stderr_name.strip()}'")
        
        # Check git user.email
        process = subprocess.Popen(['git', 'config', 'user.email'],
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,
                                   universal_newlines=True)
        user_email, stderr_email = process.communicate(timeout=60)
        user_email = user_email.strip()
        user_email_return_code = process.returncode
        
        logger.debug(f"[check_git_config] Git user.email check - Return code: {user_email_return_code}, Value: '{user_email}', Stderr: '{stderr_email.strip()}'")
        
        # Both must be configured (non-empty strings)
        if user_name and user_email:
            git_config_valid = True
            logger.debug(f"[check_git_config] Git config VALID - user.name: {user_name}, user.email: {user_email}")
        else:
            missing_configs = []
            if not user_name:
                missing_configs.append("user.name")
            if not user_email:
                missing_configs.append("user.email")
            logger.debug(f"[check_git_config] Git configuration INCOMPLETE. Missing: {', '.join(missing_configs)}")
            
    except Exception as err:
        logger.error(f"[check_git_config] Exception occurred: {err}, Type: {type(err)}")
        git_config_valid = False
        
    return git_config_valid


def git_checkout_new_branch(branch_name: str):
    process: subprocess.Popen
    try:
        process = subprocess.Popen(['git',
                                    'checkout',
                                    '-q',
                                    '-B',
                                    branch_name],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # output = process.stdout.readline()
        output, error = process.communicate(timeout=60)
        logger.info(f"*** Note: CMF will check out a new branch in git to commit the metadata files ***\n"
              f"*** The checked out branch is {branch_name}. ***")
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        
        logger.error(f"[git_checkout_new_branch] Unexpected {err}, {type(err)}")
        logger.error(f"[git_checkout_new_branch] Unexpected {outs}")
        logger.error(f"[git_checkout_new_branch] Unexpected {errs}")
        logger.error(f"[git_checkout_new_branch] Checking out new branch for the execution failed, continuing in the default branch.")


def git_get_commit() -> str:
    process: subprocess.Popen
    commit = ""
    try:
        process = subprocess.Popen(['git', 'rev-parse', 'HEAD'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # output = process.stdout.readline()
        output, error = process.communicate(timeout=60)
        commit = output.strip()
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        logger.error(f"[git_get_commit] Unexpected {err}, {type(err)}")
        logger.error(f"[git_get_commit] Unexpected {outs}")
        logger.error(f"[git_get_commit] Unexpected {errs}")
    return commit


def commit_dvc_lock_file(file_path: str, execution_id) -> str:
    commit = ""
    process: subprocess.Popen
    try:
        process = subprocess.Popen(['git', 'add', file_path],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # To-Do : Parse the output and report if error
        _, _ = process.communicate(timeout=60)
        process = subprocess.Popen(
            [
                'git',
                'commit',
                '-m ' +
                'commiting ' +
                str(file_path) +
                "-" +
                str(execution_id)],
            stdout=subprocess.PIPE,
            universal_newlines=True)

        output, errs = process.communicate(timeout=60)
        commit = output.strip()
        process = subprocess.Popen(['git', 'log', file_path],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        # To-Do : Parse the output and report if error
        output, errs = process.communicate(timeout=60)
        commit = output.splitlines()[0].strip()
    except Exception as err:
        process.kill()
        outs, errs = process.communicate()
        logger.error(f"[commit_dvc_lock_file] Unexpected {err}, {type(err)}")
        logger.error(f"[commit_dvc_lock_file] Unexpected {outs}")
        logger.error(f"[commit_dvc_lock_file] Unexpected {errs}")
    return commit


def git_commit(execution_id: str) -> str:
    commit = ""
    process = None
    try:
        # To-Do : Parse the output and report if error
        process = subprocess.Popen(['git', 'commit', '-m ' + 'commiting ' + str(execution_id)],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)

        output, errs = process.communicate(timeout=60)
        commit = output.strip()

        # Reuse the helper to keep HEAD resolution logic in one place.
        commit = git_get_commit()
    except Exception as err:
        logger.error(f"[git_commit] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_commit] Unexpected {outs}")
           logger.error(f"[git_commit] Unexpected {errs}")
    return commit


def commit_output(folder: str, execution_id: str) -> str:
    commit = ""
    process: subprocess.Popen
    try:
        if os.path.exists(os.getcwd() + '/' + folder):
            sub_dir_file = True
            process = subprocess.Popen(['dvc', 'add', folder],
                                    stdout=subprocess.PIPE,
                                    universal_newlines=True)
        else:
            sub_dir_file = False
            process = subprocess.Popen(['dvc', 'import-url', '--to-remote', folder],
                                stdout=subprocess.PIPE,
                                universal_newlines=True)
            
        output, errs = process.communicate()
        
        if process.returncode != 0:
            raise Exception(f'DVC add/import-url failed, Check if DVC is tracking parent directory: {errs}')
        
        commit = output.strip()

        if sub_dir_file:
            process = subprocess.Popen(['git', 'add', folder + '.dvc'],
                                    stdout=subprocess.PIPE,
                                    universal_newlines=True)
        else:
            process = subprocess.Popen(['git', 'add', folder.split('/')[-1] + '.dvc'],
                                        stdout=subprocess.PIPE,
                                        universal_newlines=True)
        
        
        output, errs = process.communicate(timeout=60)
        
        if process.returncode != 0:
            raise Exception(f"Git add failed, Check gitignore: {errs}")
        
    except Exception as err:
        logger.error(f"[commit_output] Error in commit_output: {err}")
        logger.error(f"[commit_output] Exception type: {type(err)}")
        # Don't kill process if it already finished, just log the error
    return commit


# Get the remote repo
def git_get_repo() -> str:
    commit = ""
    process: subprocess.Popen
    output = ""
    errs = ""
    try:
        process = subprocess.Popen(['git', 'remote', '-v'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        process.kill()
        logger.error(f"[git_get_repo] Unexpected {err}, {type(err)}")
        logger.error(f"[git_get_repo] Unexpected {output}")
        logger.error(f"[git_get_repo] Unexpected {errs}")
    return commit.split()[1]


#Initialise git with quiet option
def git_quiet_init() -> str:
    commit = ""
    try:
        process = subprocess.Popen(['git', 'init', '-q'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[git_quiet_init] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_quiet_init] Unexpected {outs}")
           logger.error(f"[git_quiet_init] Unexpected {errs}")
    return commit


# Initial git commit
def git_initial_commit() -> str:
    commit = ""
    try:
        process = subprocess.Popen(['git', 'commit', '-q', '--allow-empty', '-n', '-m', "Initial code commit"],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[git_initial_commit] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_initial_commit] Unexpected {outs}")
           logger.error(f"[git_initial_commit] Unexpected {errs}")
    return commit


# Add a remote repo url
def git_add_remote(git_url) -> str:
    commit = ""
    try:
        process = subprocess.Popen(['git', 'remote', 'add', 'cmf_origin', f"{git_url}"],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[git_add_remote] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_add_remote] Unexpected {outs}")
           logger.error(f"[git_add_remote] Unexpected {errs}")
    return commit


# dvc init with quiet option
def dvc_quiet_init() -> str:
    commit = ""
    try:
        process = subprocess.Popen(['dvc', 'init', '-q'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[dvc_quiet_init] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[dvc_quiet_init] Unexpected {outs}")
           logger.error(f"[dvc_quiet_init] Unexpected {errs}")
    return commit


# add repo in dvc
def dvc_add_remote_repo(repo_type, repo_path) -> str:
    commit = ""
    try:
        process = subprocess.Popen(['dvc', 'remote', 'add', '-d', '-f', f"{repo_type}", f"{repo_path}"],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[dvc_add_remote_repo] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[dvc_add_remote_repo] Unexpected {outs}")
           logger.error(f"[dvc_add_remote_repo] Unexpected {errs}")
    return commit


# add repo related attributes in dvc
def dvc_add_attribute(repo_type, attribute_type, attribute_value) -> str:
    commit = ""
    try:
        process = subprocess.Popen(['dvc', 'remote', 'modify', f"{repo_type}", f"{attribute_type}", f"{attribute_value}"],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[dvc_add_attribute] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[dvc_add_attribute] Unexpected {outs}")
           logger.error(f"[dvc_add_attribute] Unexpected {errs}")
    return commit


def dvc_add_secret_attribute(repo_type, attribute_type, attribute_value) -> bool:
    """Store a credential in .dvc/config.local, which DVC git-ignores, never in .dvc/config.

    Any copy an older cmflib left in the git-tracked .dvc/config is removed.
    """
    try:
        subprocess.run(
            ['dvc', 'remote', 'modify', '--local', repo_type, attribute_type, attribute_value],
            check=True, capture_output=True, text=True, timeout=60,
        )
        subprocess.run(
            ['dvc', 'remote', 'modify', '--unset', repo_type, attribute_type],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as err:
        # The value is a credential: report the command's stderr, never its arguments.
        logger.error(f"[dvc_add_secret_attribute] could not set {attribute_type} on remote {repo_type}: "
                     f"{getattr(err, 'stderr', '') or err.__class__.__name__}")
        return False
    return True


# get dvc config
def dvc_get_config() -> str:
    commit = ""
    try:
        process = subprocess.Popen(['dvc','config', '-l'],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[dvc_get_config] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[dvc_get_config] Unexpected {outs}")
           logger.error(f"[dvc_get_config] Unexpected {errs}")
    return commit


# dvc push
def dvc_push(num_jobs: int, file_list: t.Optional[t.List[str]] = None) -> str:
    commit = ""
    if file_list is None:
        try:
            # num_jobs must be passed as a string (`str(num_jobs)`) when constructing the command.
            process = subprocess.Popen(['dvc', 'push', '-j', str(num_jobs)],
                                       stdout=subprocess.PIPE,
                                       universal_newlines=True)
            output, errs = process.communicate()
            commit = output.strip()

        except Exception as err:
           logger.error(f"[dvc_push] Unexpected {err}, {type(err)}")
           if isinstance(object, subprocess.Popen):
              process.kill()
              outs, errs = process.communicate()
              logger.error(f"[dvc_push] Unexpected {outs}")
              logger.error(f"[dvc_push] Unexpected {errs}")

    else:
        file_list.insert(0, 'dvc')
        file_list.insert(1, 'push')
        file_list.insert(2, '-j')
        file_list.insert(3, str(num_jobs))
        try:
            process = subprocess.Popen(file_list,
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
            output, errs = process.communicate()
            commit = output.strip()

        except Exception as err:
           logger.error(f"[dvc_push] Unexpected {err}, {type(err)}")
           if isinstance(object, subprocess.Popen):
              process.kill()
              outs, errs = process.communicate()
              logger.error(f"[dvc_push] Unexpected {outs}")
              logger.error(f"[dvc_push] Unexpected {errs}")
    return commit


# Change the existing remote repo url
def git_modify_remote_url(git_url) -> str:
    commit = ""
    try:
        process = subprocess.Popen(['git', 'remote', 'set-url', 'cmf_origin', f"{git_url}"],
                                   stdout=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        commit = output.strip()

    except Exception as err:
        logger.error(f"[git_modify_remote_url] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_modify_remote_url] Unexpected {outs}")
           logger.error(f"[git_modify_remote_url] Unexpected {errs}")
    return commit


def git_add_or_modify_remote_url(git_url) -> str:
    commit = ""
    try:
        process = subprocess.Popen(['git', 'remote', 'get-url', 'cmf_origin'],
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,
                                   universal_newlines=True)
        output, errs = process.communicate(timeout=60)
        if process.returncode == 0:
            git_modify_remote_url(git_url)
        else:
            git_add_remote(git_url)

    except Exception as err:
        logger.error(f"[git_add_or_modify_remote_url] Unexpected {err}, {type(err)}")
        if isinstance(object, subprocess.Popen):
           process.kill()
           outs, errs = process.communicate()
           logger.error(f"[git_add_or_modify_remote_url] Unexpected {outs}")
           logger.error(f"[git_add_or_modify_remote_url] Unexpected {errs}")
    return commit


# Pulling code from branch
def git_get_pull(branch_name: str) -> t.Tuple[str, str, int]:
    process = subprocess.Popen(f'git pull cmf_origin {branch_name}', 
                                cwd=None, 
                                shell=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    stdout, stderr = process.communicate()
    return (
                stdout.decode('utf-8').strip() if stdout else '',
                stderr.decode('utf-8').strip() if stderr else '',
                process.returncode
            )


# Pusing code inside branch
def git_get_push(branch_name: str) -> t.Tuple[str, str, int]:
    process = subprocess.Popen(f'git push -u cmf_origin {branch_name}', 
                                cwd=None, 
                                shell=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    stdout, stderr = process.communicate()
    return (
                stdout.decode('utf-8').strip() if stdout else '',
                stderr.decode('utf-8').strip() if stderr else '',
                process.returncode
            )


# Getting current branch
def git_get_branch() -> tuple:
    process = subprocess.Popen('git branch --show-current', 
                                cwd=None, 
                                shell=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    stdout, stderr = process.communicate()
    return (
                stdout.decode('utf-8').strip() if stdout else '',
                stderr.decode('utf-8').strip() if stderr else '',
                process.returncode
            )
