# CMF JupyterLab and Notebook extension

This project provides a prebuilt JupyterLab extension for **JupyterLab 4** and
**Jupyter Notebook 7**. The same wheel works with both interfaces; you do not
need to build a separate wheel for each one. The extension adds eleven CMF
buttons to the notebook toolbar. Each button inserts a Python code template in
a new selected cell; it does **not** run the code.
Review the templates and replace example paths, names, and other values before
running them.

| Button | What it adds |
|---|---|
| Initialize CMF | Inserts a `cmf.cmf_init(...)` template before object creation. |
| Create CMF object | A `Cmf(...)` instance near the top of the notebook. |
| Create CMF Context & Execution | Prompts for a stage and execution type, then inserts a template below the selected cell. |
| Log dataset with label | Inserts a `log_dataset(...)` template below the selected cell. |
| Log model | Inserts a `log_model(...)` template below the selected cell. |
| Log per-step metrics | Inserts `log_metric(...)` and `commit_metrics(...)` templates in one cell. |
| Log execution metrics | Inserts an execution metrics template below the selected cell. |
| Push metadata | Inserts a `cmf.metadata_push(...)` template. |
| Pull metadata | Inserts a `cmf.metadata_pull(...)` template. |
| Push artifacts | Inserts a `cmf.artifact_push(...)` template. |
| Pull artifacts | Inserts a `cmf.artifact_pull(...)` template. |

Artifact actions use distinct box-and-arrow icons: a downward arrow for pull
and an upward arrow for push, separate from the metadata icons.

Hover over an icon to see its button name. Some buttons use `metawriter`, so
create and run the CMF object cell before running those templates. Each action
selects and scrolls to the new template cell. Initialize CMF is the first
toolbar action and inserts its cell after the imports cell. The object cell
is inserted after initialization when present, otherwise after imports.
Other templates are inserted below the selected cell.
The object button avoids inserting another template if a code cell already
assigns `Cmf(...)` or `cmf.Cmf(...)` to `metawriter`. This checks notebook code,
not whether the object has been created in the current kernel.
Cancelling a prompt or using a read-only notebook does not insert a template.
For training loops, move the `log_metric(...)` call inside the loop and keep
`commit_metrics(...)` after it, using the same `metrics_name`.

When an action needs `cmflib` or sklearn imports, the extension creates or
updates a **CMF imports** code cell. It creates this cell at the top if one
doesn't already exist. Run it before the relevant templates and rerun it if
another action adds an import. Existing imports in other cells are not removed.
The init, metadata push/pull, and artifact pull/push actions add
`from cmflib import cmf` to this shared cell.

The object, metadata, and artifact templates use `mlmd` as the metadata
filename. Keep this path consistent across your workflow. Artifact pull uses
`file_name`, while artifact push uses `filepath`; both refer to the metadata
file. Pull metadata before pulling artifacts. Artifact pull also accepts
`artifact_name`; artifact push accepts `jobs` (default 32).

The init template is an example for local storage: `cmf_server_url` and the
Neo4j settings are optional; other storage types require different arguments.
Push accepts optional `file_name`, `tensorboard_path`, and `execution_uuid`;
pull accepts optional `file_name` and `execution_uuid`. See the
[CMF API documentation](https://hewlettpackard.github.io/cmf/api/public/cmf)
for details and storage-specific requirements.

### Setup and logging errors

Run the imports, **Initialize CMF**, **Create CMF object**, and **Create CMF
Context & Execution** cells in that order before logging datasets, models,
or metrics. Logging templates include comments reminding you of these
prerequisites; they do not catch or hide Python errors.

If `_ = metawriter.log_dataset(...)` or another logging call fails, check
that you created `metawriter` by successfully running the CMF object cell
in the **current kernel**, then run context and execution creation before
retrying. Merely inserting the object template does not create the object.
After a kernel restart, rerun the imports, object, and context/execution
cells. If the error persists, inspect the traceback and check the template's
paths, arguments, and CMF configuration.

## Project structure

```text
cmf-jupyter-plugin/
├── src/index.ts                    # Toolbar buttons and template code
├── package.json                    # Frontend dependencies and build commands
├── tsconfig.json                   # TypeScript compiler settings
├── yarn.lock                       # Resolved frontend dependency versions
├── .yarnrc.yml                     # jlpm/Yarn configuration
├── pyproject.toml                  # Python wheel and Jupyter build settings
├── cmf_jupyterlab_extension/
│   └── labextension/               # Generated browser bundle
├── lib/                            # Generated JavaScript from TypeScript
├── node_modules/                   # Installed development dependencies
└── dist/                           # Generated Python wheel
```

`lib/`, `node_modules/`, the `labextension/` bundle, and `dist/` are generated
by the installation or build steps. Edit `src/index.ts`, not the generated
JavaScript.

## Build the extension and wheel

Follow this section on the **development machine**, where you have the CMF
source code. A wheel is a Python installation file ending in `.whl`. It
contains the compiled extension that JupyterLab and Notebook can load.

The commands below are for Linux. Run them in a terminal, not in a notebook
cell. Stop if a command reports an error; later steps depend on earlier ones.

### Step 1: Open the extension directory

From the CMF repository root:

```bash
cd cmf-jupyter-plugin
```

Check that you are in the right place:

```bash
ls package.json pyproject.toml src/index.ts
```

All three paths should appear. Use this same directory for the remaining build
commands.

### Step 2: Prepare the development environment

You need Python 3.9 through 3.11, Node.js 18 or later, and a Python virtual
environment. Python 3.10 is a suitable choice. A virtual environment keeps this
project's Python packages separate from other projects.

Node.js must be installed separately on the build machine; installing
JupyterLab does not install it. Check whether it is already available:

```bash
node --version
```

If it is missing, one Linux option is to install Node.js 22 using
[nvm](https://github.com/nvm-sh/nvm), a Node.js version manager. Check your
organization's software-installation policy first. These commands download
and run the nvm installer; it may update your shell profile. They do not
require `sudo`.

```bash
nvm_installer="$(mktemp)"
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh -o "$nvm_installer"
bash "$nvm_installer"
rm "$nvm_installer"
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
source "$NVM_DIR/nvm.sh"
nvm install 22
node --version
```

In a new terminal, nvm should load from your shell profile. If `nvm` is not
found, run the `export` and `source` commands above again. If your system uses
a different approved installation method, use that instead or ask your
administrator. Node.js is needed to build the frontend, but not to install
the completed wheel.

Activate an existing environment, or create one as follows. Only run the
creation command if `.venv` does not already exist. These commands require
Python 3.10 to be installed as `python3.10`:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python --version
node --version
```

If `python3.10` is not found, install it using your system's
approved installation method, or ask your administrator. Do not continue
until the version checks work.

Install the build tools:

```bash
python -m pip install "jupyterlab==4.2.4" build
jlpm --version
```

JupyterLab provides `jlpm`, which uses Node.js to install and build the
extension's frontend dependencies. `build` creates the wheel. Notebook 7 is
not needed merely to build the wheel; install it in the environment where you
want to test or use the Notebook interface. You can install both interfaces
in the development environment if you want to test both there.

### Step 3: Install frontend dependencies

First, make sure your terminal is in the `cmf-jupyter-plugin` directory.
If you are at the CMF repository root, run:

```bash
cd cmf-jupyter-plugin
```

If you are already in that directory, do not run `cd` again. Then install
the frontend dependencies:

```bash
jlpm install
```

This downloads the JavaScript packages listed in `package.json` into
`node_modules/`. If `jlpm` is not found, check that the development
environment is activated and JupyterLab was installed in it. Peer-dependency
warnings should be reviewed; an installation failure must be fixed before
continuing.

### Step 4: Build the frontend and wheel

```bash
jlpm build:prod
python -m build --wheel
ls dist/
```

`jlpm build:prod` compiles the TypeScript into `lib/` and builds the browser
bundle in `cmf_jupyterlab_extension/labextension/`. The wheel command packages
that bundle for installation with `pip`. Run **both** commands again after
changing the source, so the wheel contains the latest frontend code.

The current wheel is normally named
`cmf_jupyterlab_extension-0.1.0-py3-none-any.whl`. The commands below use this
name as an example. Use the actual filename shown by `ls dist/` if the version
changes.

## Install the wheel for JupyterLab and/or Notebook

Install the **same wheel** in the Python environment that runs the Jupyter
server. This can be the development environment above or a different
environment on another machine. Installing it into a directory alone does not
make it available to every Python environment.

The server environment needs Python 3.9 through 3.11 and JupyterLab 4 and/or
Notebook 7. The wheel does not install either interface, CMF, or Node.js.
Node.js and `jlpm` are **not** needed to install a prebuilt wheel.

### Step 1: Activate the Jupyter server environment

Activate the environment where you will run `jupyter lab` or `jupyter
notebook`. For example:

```bash
source /path/to/jupyter-environment/bin/activate
python --version
```

Replace `/path/to/jupyter-environment` with your actual environment path. If
using the development `.venv` from the plugin directory, run `source
.venv/bin/activate` instead.

If the interface you want is not installed, choose the appropriate command:

```bash
# JupyterLab 4
python -m pip install "jupyterlab==4.2.4" ipykernel

# Jupyter Notebook 7
python -m pip install "notebook==7.2.2" ipykernel
```

Run both commands if you want both interfaces. These example versions provide
a concrete starting point; other versions within the supported major versions
should be tested with your wheel.

### Step 2: Install the wheel

**From the extension project directory**, with the server environment active:

```bash
python -m pip install ./dist/cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
```

**From a different directory or machine**, first copy the wheel from the
project's `dist/` directory to the test machine using your usual file-copy
method. Then, with the server environment active:

```bash
cd /path/to/directory-containing-wheel
ls *.whl
python -m pip install ./cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
```

Replace the example directory and filename with your own. Copy the wheel again
after rebuilding it; editing source in another branch or directory does not
update an already-copied wheel.

If the same version was already installed and you rebuilt it, reinstall the
updated wheel. Run the command from the directory containing the copied
wheel, or replace the path with `./dist/<wheel-filename>` when running it from
the extension project directory:

```bash
python -m pip install --force-reinstall --no-deps ./cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
```

### Step 3: Check the installation

```bash
jupyter labextension list
```

Look for `cmf-jupyterlab-extension` marked enabled. This command checks
extension discovery; you should still test the button in each interface.

### Step 4: Check the notebook kernel

The **server** displays Jupyter, while the notebook's **kernel** runs Python
code. They may use different environments. To run CMF templates, the selected
kernel needs Python 3.9 through 3.11 and `cmflib`; the execution-metrics
template also needs `scikit-learn`.

In a notebook code cell, you can check which Python the selected kernel uses:

```python
import sys
print(sys.executable)
```

Use your CMF installation instructions to install `cmflib` into that kernel
environment if needed. You can test whether the toolbar inserts code without
running it and without installing `cmflib`.

## Run and test both interfaces

Start **one interface at a time** in the activated Jupyter server environment.
The server serves notebooks from the directory where you run the command.

### JupyterLab 4

```bash
jupyter lab --no-browser
```

Open the URL printed in the terminal in your browser. Create or open a Python
notebook, select a cell, and click the **Log per-step metrics** icon. A new
selected cell should appear with `log_metric(...)` and `commit_metrics(...)`;
the cell should not run automatically.

Stop the server with `Ctrl+C` in the terminal before starting Notebook on the
same port.

### Jupyter Notebook 7

```bash
jupyter notebook --no-browser
```

Open the printed URL, create or open a Python notebook, and repeat the same
button test. Use **Kernel → Change Kernel** if you need to select the Python
environment containing `cmflib`.

In both interfaces, hover over the icons to identify them. If the toolbar is
narrow, check its overflow menu for additional buttons. Before running a
template, edit its placeholders and run the required imports and setup cells.

After installing a new wheel, restart the Jupyter server and refresh the
browser. If a notebook reports a missing kernel after a restart, select a
Python kernel again and rerun the needed setup cells. If buttons do not appear,
check the active environment and `jupyter labextension list`, then verify that
the latest wheel was installed.

For a VM, use VS Code port forwarding or an SSH tunnel to access a
localhost-bound server. If direct private-IP access is required, bind to the
VM's private IP using `--ip=VM_PRIVATE_IP` and restrict access with a firewall.
Keep Jupyter authentication enabled, do not share its token, and use HTTPS or
a tunnel on untrusted networks.
