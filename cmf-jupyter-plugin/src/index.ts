import {
  JupyterFrontEnd,
  JupyterFrontEndPlugin
} from '@jupyterlab/application';
import { showErrorMessage, ToolbarButton } from '@jupyterlab/apputils';
import { DocumentRegistry } from '@jupyterlab/docregistry';
import {
  INotebookModel,
  NotebookPanel
} from '@jupyterlab/notebook';
import { IDisposable, DisposableSet } from '@lumino/disposable';
import {
  addIcon,
  codeIcon,
  downloadIcon,
  fileUploadIcon,
  LabIcon,
  settingsIcon
} from '@jupyterlab/ui-components';

const datasetIcon = new LabIcon({
  name: 'cmf:dataset',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" d="M4 4h16v16H4zM4 10h16M4 15h16M10 4v16"/></svg>'
});

const metricIcon = new LabIcon({
  name: 'cmf:metric',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" d="M4 4v16h16M7 16l4-5 3 2 5-7"/></svg>'
});

const modelIcon = new LabIcon({
  name: 'cmf:model',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" stroke-linejoin="round" d="M12 3 20 7.5v9L12 21l-8-4.5v-9L12 3Zm-8 4.5L12 12l8-4.5M12 12v9"/></svg>'
});

const executionMetricIcon = new LabIcon({
  name: 'cmf:execution-metrics',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" d="M4 4v16h16M8 17v-4m4 4V8m4 9v-6"/></svg>'
});

const artifactPullIcon = new LabIcon({
  name: 'cmf:artifact-pull',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" stroke-linejoin="round" d="M8 9H3v12h18V9h-5M3 15h18M12 2v10m-4-4 4 4 4-4"/></svg>'
});

const artifactPushIcon = new LabIcon({
  name: 'cmf:artifact-push',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" stroke-linejoin="round" d="M8 9H3v12h18V9h-5M3 15h18M12 12V2M8 6l4-4 4 4"/></svg>'
});

class CmfNotebookWidgetExtension
  implements DocumentRegistry.IWidgetExtension<NotebookPanel, INotebookModel> {
  createNew(
    panel: NotebookPanel,
    _context: DocumentRegistry.IContext<INotebookModel>
  ): IDisposable {
    const buttons = new DisposableSet();
    const notebook = panel.content;
    const model = panel.context.model;

    const writable = (): boolean => {
      if (model.readOnly || panel.context.contentsModel?.writable === false) {
        void showErrorMessage('CMF', 'This notebook is read-only.');
        return false;
      }
      return true;
    };

    const selectedCell = () => {
      const cell = notebook.activeCell?.model;
      if (!cell) {
        void showErrorMessage('CMF', 'Select a notebook cell first.');
      }
      return cell;
    };

    const importHeader = '# CMF imports - run this cell before CMF templates\n';
    const metawriterHelp =
      '# Before continuing, create and run the CMF object cell (metawriter = Cmf(...)).\n' +
      '# If an error occurs, check that the CMF object cell ran successfully in the current kernel.\n' +
      '# Then create and run the CMF Context & Execution cell before logging.\n';

    const ensureImport = (importLine: string): number => {
      for (let i = 0; i < model.cells.length; i++) {
        const cell = model.cells.get(i);
        const source = cell.sharedModel.getSource();
        if (cell.type === 'code' && source.startsWith(importHeader)) {
          if (!source.split('\n').includes(importLine)) {
            const separator = source.endsWith('\n') ? '' : '\n';
            cell.sharedModel.setSource(source + separator + importLine);
          }
          return i;
        }
      }

      model.sharedModel.insertCell(0, {
        cell_type: 'code',
        source: importHeader + importLine
      });
      return 0;
    };

    const selectInsertedCell = (index: number): void => {
      notebook.deselectAll();
      notebook.activeCellIndex = index;
      const cell = notebook.activeCell;
      if (cell) {
        void notebook.scrollToCell(cell).catch(error => {
          void showErrorMessage('CMF: Could not scroll to the new cell', error);
        });
      }
    };

    const insertBelow = (source: string, importLine?: string): void => {
      if (!writable()) {
        return;
      }
      if (importLine) {
        ensureImport(importLine);
      }
      const index = Math.max(0, notebook.activeCellIndex + 1);
      model.sharedModel.insertCell(index, {
        cell_type: 'code',
        source: source.replace(/\n+$/, '')
      });
      selectInsertedCell(index);
    };

    const notebookName = (): string =>
      panel.context.localPath.split('/').pop()!.replace(/\.ipynb$/i, '');

    const addButton = (
      name: string,
      tooltip: string,
      icon: typeof addIcon,
      onClick: () => void
    ): void => {
      const button = new ToolbarButton({ icon, tooltip, onClick });
      if (!panel.toolbar.addItem(name, button)) {
        button.dispose();
        void showErrorMessage('CMF', `Could not add toolbar button: ${tooltip}`);
        return;
      }
      buttons.add(button);
    };

    addButton('cmf-init', 'Initialize CMF (artifact repo, git remote & CMF server)', settingsIcon, () => {
      if (!writable()) {
        return;
      }
      const importIndex = ensureImport('from cmflib import cmf');
      model.sharedModel.insertCell(importIndex + 1, {
        cell_type: 'code',
        source:
          '# CMF init - run before creating the CMF object.\n' +
          '# Configures the artifact repo, git remote and CMF server.\n' +
          '# Please update type ("local", "minioS3", "amazonS3", "sshremote", "osdfremote"),\n' +
          '# path, git_remote_url, and cmf_server_url, and add type-specific arguments if needed.\n' +
          '# Optional: cmf_server_url and neo4j_user, neo4j_password, neo4j_uri.\n' +
          '# API documentation: https://hewlettpackard.github.io/cmf/api/public/cmf\n' +
          'cmf.cmf_init(type="local",\n' +
          '             path="/home/jovyan/dvc_remote",\n' +
          '             git_remote_url="GIT_REMOTE_URL",\n' +
          '             cmf_server_url="http://CMF_SERVER_IP:80")'
      });
      selectInsertedCell(importIndex + 1);
    });

    addButton('cmf-create-object', 'Create CMF object (Cmf)', addIcon, () => {
      if (!writable()) {
        return;
      }
      for (let i = 0; i < model.cells.length; i++) {
        const cell = model.cells.get(i);
        if (cell.type === 'code' &&
            /^\s*metawriter\s*=\s*(?:cmf\.)?Cmf\s*\(/m.test(cell.sharedModel.getSource())) {
          void showErrorMessage('CMF', 'CMF object creation code already exists in this notebook.');
          return;
        }
      }
      const name = notebookName();
      const importIndex = ensureImport('from cmflib.cmf import Cmf');
      let index = importIndex + 1;
      for (let i = index; i < model.cells.length; i++) {
        const cell = model.cells.get(i);
        if (cell.type === 'code' &&
            /^\s*cmf\.cmf_init\s*\(/m.test(cell.sharedModel.getSource())) {
          index = i + 1;
        }
      }
      model.sharedModel.insertCell(index, {
        cell_type: 'code',
        source:
          '# CMF object creation - update filepath / pipeline_name if needed\n' +
          '# Run the imports and Initialize CMF cells first, then run this cell.\n' +
          'metawriter = Cmf(filepath="mlmd", ' +
          `pipeline_name=${JSON.stringify(name)}, custom_properties={})`
      });
      selectInsertedCell(index);
    });

    addButton('cmf-context-execution', 'Create CMF Context & Execution', codeIcon, () => {
      if (!writable() || !selectedCell()) {
        return;
      }
      const stage = window.prompt('Please provide the pipeline stage', 'Evaluate');
      if (stage === null) {
        return;
      }
      const execution = window.prompt('Please provide an execution type', 'Evaluate-execution');
      if (execution === null) {
        return;
      }
      insertBelow(
        metawriterHelp +
        '# Please update pipeline_stage and execution_type to match your use case\n' +
        `context = metawriter.create_context(pipeline_stage=${JSON.stringify(stage)}, custom_properties={})\n` +
        `execution = metawriter.create_execution(execution_type=${JSON.stringify(execution)}, custom_properties={})\n`
      );
    });

    addButton('cmf-log-dataset', 'Log dataset with label (log_dataset)', datasetIcon, () => {
      insertBelow(
        metawriterHelp +
        '# Please update url, event (input/output), label, and label_properties\n' +
        '# label and label_properties are optional and can be omitted.\n' +
        '_ = metawriter.log_dataset(url="PATH_TO_FILE", event="input/output", custom_properties={}, label="LABEL_NAME", label_properties={})\n'
      );
    });

    addButton('cmf-log-model', 'Log model (log_model)', modelIcon, () => {
      insertBelow(
        metawriterHelp +
        '# Please update path, event, model_framework, model_type, and model_name\n' +
        '_ = metawriter.log_model(path="MODEL.pkl", event="input/output", model_framework="FRAMEWORK", model_type="TYPE", model_name="NAME", custom_properties={})\n'
      );
    });

    addButton('cmf-log-metric', 'Log per-step metrics (log_metric)', metricIcon, () => {
      insertBelow(
        metawriterHelp +
        '# Fine-grained (per step / per epoch) metric logging.\n' +
        '# Please update metrics_name and custom_properties as required\n' +
        '# Move log_metric inside your training loop; call commit_metrics after the loop.\n' +
        'metawriter.log_metric(metrics_name="METRICS_NAME", custom_properties={"METRIC_KEY": "METRIC_VALUE"})\n' +
        '# metrics_name must match the name used in log_metric.\n' +
        '_ = metawriter.commit_metrics("METRICS_NAME")\n'
      );
    });

    addButton('cmf-execution-metrics', 'Log execution metrics (log_execution_metrics)', executionMetricIcon, () => {
      insertBelow(
          '# Execution metrics\n' +
          metawriterHelp +
          '# Coarse-grained execution metrics. This is only a template; edit the code as required.\n' +
          'avg_prec = metrics.average_precision_score(labels, predictions)\n' +
          'roc_auc = metrics.roc_auc_score(labels, predictions)\n' +
          'exec_metrics = dict(avg_prec=avg_prec, roc_auc=roc_auc)\n' +
          '_ = metawriter.log_execution_metrics(metrics_name="metrics", custom_properties=exec_metrics)\n',
        'import sklearn.metrics as metrics'
      );
    });

    addButton('cmf-metadata-push', 'Push metadata to CMF server (metadata_push)', fileUploadIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pushes the local metadata (mlmd) file to the CMF server configured with cmf init.\n' +
        '# Please update pipeline_name and file_name if needed.\n' +
        '# Optional: file_name (default "./mlmd"), tensorboard_path, execution_uuid.\n' +
        '# API documentation: https://hewlettpackard.github.io/cmf/api/public/cmf\n' +
        `cmf.metadata_push(pipeline_name=${JSON.stringify(name)}, file_name="mlmd")\n`,
        'from cmflib import cmf'
      );
    });

    addButton('cmf-metadata-pull', 'Pull metadata from CMF server (metadata_pull)', downloadIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pulls the pipeline metadata from the CMF server into a local mlmd file.\n' +
        '# Please update pipeline_name and file_name if needed.\n' +
        '# Optional: file_name (default "./mlmd"), execution_uuid.\n' +
        '# API documentation: https://hewlettpackard.github.io/cmf/api/public/cmf\n' +
        `cmf.metadata_pull(pipeline_name=${JSON.stringify(name)}, file_name="mlmd")\n`,
        'from cmflib import cmf'
      );
    });

    addButton('cmf-artifact-push', 'Push artifacts (artifact_push)', artifactPushIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pushes logged artifacts to the repository configured with Initialize CMF.\n' +
        '# Run Initialize CMF and log artifacts before pushing them.\n' +
        '# Please update pipeline_name and filepath to match the local metadata file.\n' +
        '# Optional: jobs (default 32) controls parallel uploads.\n' +
        `cmf.artifact_push(pipeline_name=${JSON.stringify(name)}, filepath="mlmd")\n`,
        'from cmflib import cmf'
      );
    });

    addButton('cmf-artifact-pull', 'Pull artifacts (artifact_pull)', artifactPullIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pulls artifacts from the repository configured with Initialize CMF.\n' +
        '# Run Initialize CMF and pull the pipeline metadata before pulling artifacts.\n' +
        '# Please update pipeline_name and file_name to match the local metadata file.\n' +
        '# Optional: artifact_name to pull a specific artifact.\n' +
        `cmf.artifact_pull(pipeline_name=${JSON.stringify(name)}, file_name="mlmd")\n`,
        'from cmflib import cmf'
      );
    });

    return buttons;
  }
}

const plugin: JupyterFrontEndPlugin<void> = {
  id: 'cmf-jupyterlab-extension:plugin',
  autoStart: true,
  activate: (app: JupyterFrontEnd) => {
    app.docRegistry.addWidgetExtension(
      'Notebook',
      new CmfNotebookWidgetExtension()
    );
  }
};

export default plugin;