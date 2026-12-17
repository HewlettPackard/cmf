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
  buildIcon,
  checkIcon,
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

const executionMetricIcon = new LabIcon({
  name: 'cmf:execution-metrics',
  svgstr: '<svg xmlns="http://www.w3.org/2000/svg" width="16" viewBox="0 0 24 24" fill="none"><path class="jp-icon3" stroke="#616161" stroke-width="2" d="M4 4v16h16M8 17v-4m4 4V8m4 9v-6"/></svg>'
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

    const ensureImport = (importLine: string): number => {
      for (let i = 0; i < model.cells.length; i++) {
        const cell = model.cells.get(i);
        const source = cell.sharedModel.getSource();
        if (cell.type === 'code' && source.startsWith(importHeader)) {
          if (!source.split('\n').includes(importLine)) {
            const separator = source.endsWith('\n') ? '' : '\n';
            cell.sharedModel.setSource(source + separator + importLine + '\n');
          }
          return i;
        }
      }

      model.sharedModel.insertCell(0, {
        cell_type: 'code',
        source: importHeader + importLine + '\n'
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
      model.sharedModel.insertCell(index, { cell_type: 'code', source });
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

    addButton('cmf-create-class', 'Create CMF class (cmf.Cmf)', addIcon, () => {
      if (!writable()) {
        return;
      }
      for (let i = 0; i < model.cells.length; i++) {
        if (/\bmetawriter\s*=\s*cmf\.Cmf\s*\(/.test(model.cells.get(i).sharedModel.getSource())) {
          void showErrorMessage('CMF', 'CMF class creation code already exists in this notebook.');
          return;
        }
      }
      const name = notebookName();
      const importIndex = ensureImport('from cmflib import cmf');
      model.sharedModel.insertCell(importIndex + 1, {
        cell_type: 'code',
        source:
          '# CMF class creation - update filepath / pipeline_name if needed\n' +
          `metawriter = cmf.Cmf(filepath=${JSON.stringify(name + '.mlmd')}, ` +
          `pipeline_name=${JSON.stringify(name)}, custom_properties={}, graph=False, is_server=False)\n`
      });
      selectInsertedCell(importIndex + 1);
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
        '# Please update the PIPELINE STAGE & EXECUTION TYPE to match your use case\n' +
        `context = metawriter.create_context(pipeline_stage=${JSON.stringify(stage)}, custom_properties={})\n` +
        `execution = metawriter.create_execution(execution_type=${JSON.stringify(execution)}, custom_properties={})\n`
      );
    });

    addButton('cmf-log-dataset', 'Log dataset with label (log_dataset)', datasetIcon, () => {
      insertBelow(
        '# Please update the PATH, EVENT (input/output) and the LABEL details\n' +
        '_ = metawriter.log_dataset(url="PATH_TO_FILE", event="input/output", custom_properties={}, label="LABEL_NAME", label_properties={}, external=False)\n'
      );
    });

    addButton('cmf-log-metric', 'Log per-step metrics (log_metric)', metricIcon, () => {
      insertBelow(
        '# Fine-grained (per step / per epoch) metric logging. Call this inside your training loop.\n' +
        '# Please update METRICS_NAME and the metric key/values as required\n' +
        'metawriter.log_metric(metrics_name="METRICS_NAME", custom_properties={"METRIC_KEY": "METRIC_VALUE"})\n'
      );
    });

    addButton('cmf-commit-metrics', 'Commit logged metrics (commit_metrics)', checkIcon, () => {
      insertBelow(
        '# Commits the metrics logged with log_metric to DVC/Git and stores the artifact in MLMD\n' +
        '# METRICS_NAME must match the name used in log_metric\n' +
        '_ = metawriter.commit_metrics("METRICS_NAME")\n'
      );
    });

    addButton('cmf-log-model', 'Log model (log_model)', buildIcon, () => {
      insertBelow(
        '# Please update the PATH, EVENT, FRAMEWORK, MODEL TYPE & NAME\n' +
        '_ = metawriter.log_model(path="MODEL.pkl", event="input/output", model_framework="FRAMEWORK", model_type="TYPE", model_name="NAME", custom_properties={})\n'
      );
    });

    addButton('cmf-execution-metrics', 'Log execution metrics (log_execution_metrics)', executionMetricIcon, () => {
      insertBelow(
          '# Coarse-grained execution metrics. Please update and edit the below code as required. This is only a template\n' +
          'avg_prec = metrics.average_precision_score(labels, predictions)\n' +
          'roc_auc = metrics.roc_auc_score(labels, predictions)\n' +
          'exec_metrics = dict(avg_prec=avg_prec, roc_auc=roc_auc)\n' +
          '_ = metawriter.log_execution_metrics(metrics_name="metrics", custom_properties=exec_metrics)\n',
        'import sklearn.metrics as metrics'
      );
    });

    addButton('cmf-init', 'Initialize CMF (artifact repo, git remote & CMF server)', settingsIcon, () => {
      insertBelow(
        '# CMF init - configures the artifact repo, git remote and CMF server.\n' +
        '# Please update TYPE ("local", "minioS3", "amazonS3", "sshremote", "osdfremote"),\n' +
        '# the paths/URLs below, and add type-specific arguments if needed.\n' +
        'cmf.cmf_init(type="local",\n' +
        '             path="/home/jovyan/dvc_remote",\n' +
        '             git_remote_url="GIT_REMOTE_URL",\n' +
        '             cmf_server_url="http://CMF_SERVER_IP:80")\n',
        'from cmflib import cmf'
      );
    });

    addButton('cmf-metadata-push', 'Push metadata to CMF server (metadata_push)', fileUploadIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pushes the local metadata (mlmd) file to the CMF server configured with cmf init.\n' +
        '# Please update the pipeline name / file name if they differ.\n' +
        `cmf.metadata_push(pipeline_name=${JSON.stringify(name)}, file_name=${JSON.stringify(name + '.mlmd')})\n`,
        'from cmflib import cmf'
      );
    });

    addButton('cmf-metadata-pull', 'Pull metadata from CMF server (metadata_pull)', downloadIcon, () => {
      const name = notebookName();
      insertBelow(
        '# Pulls the pipeline metadata from the CMF server into a local mlmd file.\n' +
        '# Please update the pipeline name / output file name if they differ.\n' +
        `cmf.metadata_pull(pipeline_name=${JSON.stringify(name)}, file_name=${JSON.stringify(name + '.mlmd')})\n`,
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