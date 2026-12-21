# CMF JupyterLab and Notebook extension

This project provides a prebuilt JupyterLab extension for **JupyterLab 4** and
**Jupyter Notebook 7**. It adds nine CMF buttons to the notebook toolbar. Each
button inserts a Python code template in a new selected cell; it does **not** run the code.
Review the templates and replace example paths, names, and other values before
running them.

| Button | What it adds |
|---|---|
| Create CMF object | A `Cmf(...)` instance near the top of the notebook. |
| Create CMF Context & Execution | Prompts for a stage and execution type, then inserts a template below the selected cell. |
| Log dataset with label | Inserts a `log_dataset(...)` template below the selected cell. |
| Log model | Inserts a `log_model(...)` template below the selected cell. |
| Log per-step metrics | Inserts `log_metric(...)` and `commit_metrics(...)` templates in one cell. |
| Log execution metrics | Inserts an execution metrics template below the selected cell. |
| Initialize CMF | Inserts a `cmf.cmf_init(...)` template. |
| Push metadata | Inserts a `cmf.metadata_push(...)` template. |
| Pull metadata | Inserts a `cmf.metadata_pull(...)` template. |

Hover over an icon to see its button name. Some buttons use `metawriter`, so
create and run the CMF object cell before running those templates. Each action
selects and scrolls to the new template cell. The object cell is inserted after
the imports cell; other templates are inserted below the selected cell.
The object button avoids inserting another template if a code cell already
assigns `Cmf(...)` to `metawriter`. This checks notebook code,
not whether the object has been created in the current kernel.
Cancelling a prompt or using a read-only notebook does not insert a template.
For training loops, move the `log_metric(...)` call inside the loop and keep
`commit_metrics(...)` after it, using the same `metrics_name`.

When an action needs `cmflib` or sklearn imports, the extension creates or
updates a **CMF imports** code cell. It creates this cell at the top if one
doesn't already exist. Run it before the relevant templates and rerun it if
another action adds an import. Existing imports in other cells are not removed.
The init and metadata push/pull actions add `from cmflib import cmf` to this
shared cell.

The object, push, and pull templates use `mlmd` as the metadata filename.
Use the same path for the object and push, and update it when your workflow
uses a different file.

The init template is an example for local storage: `cmf_server_url` and the
Neo4j settings are optional; other storage types require different arguments.
Push accepts optional `file_name`, `tensorboard_path`, and `execution_uuid`;
pull accepts optional `file_name` and `execution_uuid`. See the
[CMF API documentation](https://hewlettpackard.github.io/cmf/api/public/cmf)
for details and storage-specific requirements.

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

These steps are for the **development/build environment**, from the
`cmf-jupyter-plugin` directory.

### 1. Prepare the development environment

You need Python 3.9 through 3.11, Node.js (18 or later), and a virtual
environment. The extension's Python requirement matches CMF's; Python 3.10
is a suitable choice.

Activate your existing development environment, or create a new one:

```bash
# Create .venv only if it does not already exist.
python3.10 -m venv .venv
source .venv/bin/activate

python -m pip install "jupyterlab==4.2.4" build
node --version
jlpm --version
```

`jlpm` is JupyterLab's package manager for frontend dependencies; it needs
Node.js. The version above is a starting point for the JupyterLab 4 build.
If you already have JupyterLab 4 and `build` in your development environment,
you can use that environment instead.

### 2. Install frontend dependencies

```bash
jlpm install
```

This installs the packages from `package.json` into `node_modules/`. The
project's `.yarnrc.yml` selects the `node-modules` linker so TypeScript can
resolve those packages. Peer-dependency warnings should be reviewed; an
installation failure must be fixed before continuing.

### 3. Compile and build the wheel

```bash
jlpm build:prod
python -m build --wheel
ls dist/
```

`jlpm build:prod` compiles the TypeScript into `lib/` and builds the browser
bundle in `cmf_jupyterlab_extension/labextension/`. The wheel command packages
that bundle for installation with `pip`. Run **both** commands again after
changing the source, so the wheel contains the latest frontend code.

The current wheel is named
`cmf_jupyterlab_extension-0.1.0-py3-none-any.whl`. Use the actual filename
shown by `ls dist/` if the version changes.

## Install and run the wheel

Install the wheel in the **Python environment that runs the Jupyter server**.
That environment needs Python 3.9 through 3.11 and JupyterLab 4 and/or
Notebook 7 already installed. The
wheel does not install JupyterLab, Notebook, or CMF, and the wheel user does
not need Node.js or `jlpm`.

The notebook's **kernel environment** also needs `cmflib` and a compatible
Python version (currently 3.9 through 3.11) to run CMF templates.
This may be the same environment as the server or a different one. The
execution-metrics template also needs `scikit-learn` in the kernel.

### Option A: Install from this project directory

Activate the environment that will run Jupyter, then from
`cmf-jupyter-plugin` run:

```bash
python -m pip install ./dist/cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
jupyter labextension list
```

If the same wheel version was installed earlier and you rebuilt it, replace it
with the updated wheel:

```bash
python -m pip install --force-reinstall --no-deps ./dist/cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
```

### Option B: Install from a different directory

Copy the wheel from `dist/` into the test directory using your usual file-copy
method. Then, on the machine running Jupyter:

```bash
cd /path/to/test-directory
source /path/to/jupyter-environment/bin/activate
ls *.whl
python -m pip install ./cmf_jupyterlab_extension-0.1.0-py3-none-any.whl
jupyter labextension list
```

Replace the example paths and wheel filename with your own. If the same
version is already installed, use `--force-reinstall --no-deps` as shown above.
Copy the wheel again after rebuilding it; changing source in another branch or
directory does not update an already-copied wheel.

### Start Jupyter and test

In the activated Jupyter server environment, start **one** interface:

```bash
jupyter lab --no-browser
```

Or, for Notebook 7:

```bash
jupyter notebook --no-browser
```

Open the URL printed in the terminal, create or open a notebook, and select a
Python kernel with `cmflib` installed. Look for the CMF toolbar icons and hover
over them to identify each action. If the toolbar is narrow, check its
overflow menu for additional buttons.

For a basic test, click **Log per-step metrics**. It should insert an
unexecuted code cell below the selected cell. Before running any template,
edit its placeholders and run the required imports and setup cells.

After installing a new wheel, restart the Jupyter server and refresh the
browser. `jupyter labextension list` should list `cmf-jupyterlab-extension` as
enabled; checking the button in a notebook also verifies the frontend loaded.
If the server was restarted and a notebook reports a missing kernel, select a
Python kernel again and rerun the needed setup cells.

For a VM, use VS Code port forwarding or an SSH tunnel to access a
localhost-bound server. If direct private-IP access is required, bind to the
VM's private IP using `--ip=VM_PRIVATE_IP` and restrict access with a firewall.
Keep Jupyter authentication enabled, do not share its token, and use HTTPS or
a tunnel on untrusted networks.
