'use strict';

const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const compiler = require('./compiler/service');
const { RscDebugAdapter } = require('./debugger/debugAdapter');
const { StatusBarController } = require('./ui/statusBar');
const { EmulatorPanel } = require('./webview/emulatorPanel');
const { syncSkillToWorkspace } = require('./ai/skillSync');

function getAvailableModels(compilerPath) {
    if (!compilerPath || !fs.existsSync(compilerPath)) return ['580vnx'];
    return fs
        .readdirSync(compilerPath, { withFileTypes: true })
        .filter((d) => d.isDirectory() && fs.existsSync(path.join(compilerPath, d.name, 'config.json')))
        .map((d) => d.name)
        .sort();
}

function activate(context) {
    const output = vscode.window.createOutputChannel('RAC Compiler');
    const diagnostics = vscode.languages.createDiagnosticCollection('rsc');
    const statusBar = new StatusBarController(context);

    context.subscriptions.push(output, diagnostics);

    const compileAndInjectActive = async () => {
        const editor = vscode.window.activeTextEditor;
        if (!editor || editor.document.languageId !== 'rsc') {
            return vscode.window.showWarningMessage('Open an .rsc file first to inject.');
        }
        await editor.document.save();
        const cp = await compiler.ensureCompilerPath();
        if (!cp) return;
        const model = context.workspaceState.get('rscModel') || '580vnx';
        const safeMode = context.workspaceState.get('rscMode', 'No Safe Mode') === 'Safe Mode';
        const res = await compiler.compileFile(cp, model, editor.document.fileName, safeMode);
        if (!res.ok) {
            output.show(true);
            output.appendLine(`COMPILE ERROR:\n${JSON.stringify(res.errors, null, 2)}`);
            return vscode.window.showErrorMessage('RSC compile failed — check RAC Compiler output.');
        }
        const panel = EmulatorPanel.createOrShow(context, compileAndInjectActive);
        panel.injectSections(res.sections || [], res.backups || {});
    };

    context.subscriptions.push(
        vscode.workspace.onDidChangeConfiguration((e) => {
            if (e.affectsConfiguration('racCompiler.path')) {
                compiler.clearCaches();
            }
        })
    );

    // Language features: autocomplete + hover + debounced diagnostics
    context.subscriptions.push(
        vscode.languages.registerCompletionItemProvider(
            'rsc',
            {
                provideCompletionItems(document) {
                    const cp = compiler.getCompilerPathFromConfig();
                    const model = context.workspaceState.get('rscModel') || '580vnx';
                    return compiler.provideCompletionItems(document, cp, model);
                },
            },
            '@',
            '.'
        ),
        vscode.languages.registerHoverProvider('rsc', {
            provideHover(document, position) {
                const cp = compiler.getCompilerPathFromConfig();
                const model = context.workspaceState.get('rscModel') || '580vnx';
                return compiler.provideHover(document, position, cp, model);
            },
        })
    );

    let diagTimer = null;
    const triggerDiag = (doc) => {
        if (!doc || doc.languageId !== 'rsc') return;
        clearTimeout(diagTimer);
        diagTimer = setTimeout(() => {
            const cp = compiler.getCompilerPathFromConfig();
            const model = context.workspaceState.get('rscModel') || '580vnx';
            compiler.updateDiagnostics(doc, diagnostics, cp, model);
        }, 350);
    };
    context.subscriptions.push(
        vscode.workspace.onDidSaveTextDocument(triggerDiag),
        vscode.workspace.onDidOpenTextDocument(triggerDiag)
    );

    // Commands
    context.subscriptions.push(
        vscode.commands.registerCommand('rsc.selectModel', async () => {
            const cp = await compiler.ensureCompilerPath();
            const models = getAvailableModels(cp);
            const picked = await vscode.window.showQuickPick(models, { placeHolder: 'Select Casio Model' });
            if (picked) {
                await context.workspaceState.update('rscModel', picked);
                compiler.clearCaches();
                statusBar.refresh();
            }
        }),

        vscode.commands.registerCommand('rsc.selectMode', async () => {
            const picked = await vscode.window.showQuickPick(['No Safe Mode', 'Safe Mode'], {
                placeHolder: 'Select Compilation Mode',
            });
            if (picked) {
                await context.workspaceState.update('rscMode', picked);
                statusBar.refresh();
            }
        }),

        vscode.commands.registerCommand('rsc.setCompilerPath', async () => {
            const uri = await vscode.window.showOpenDialog({
                canSelectFolders: true,
                canSelectFiles: false,
                openLabel: 'Select RAC-Compiler Folder',
            });
            if (uri && uri[0]) {
                await vscode.workspace
                    .getConfiguration('racCompiler')
                    .update('path', uri[0].fsPath, vscode.ConfigurationTarget.Global);
                compiler.clearCaches();
                vscode.window.showInformationMessage(`RAC Compiler path set to ${uri[0].fsPath}`);
            }
        }),

        vscode.commands.registerCommand('rsc.openEmulator', () => {
            EmulatorPanel.createOrShow(context, compileAndInjectActive);
        }),

        vscode.commands.registerCommand('rsc.syncSkill', async () => {
            const cp = await compiler.ensureCompilerPath();
            if (cp) await syncSkillToWorkspace(cp);
        }),

        vscode.commands.registerCommand('rsc.run', async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) return vscode.window.showWarningMessage('Open an .rsc file first.');
            await editor.document.save();
            const cp = await compiler.ensureCompilerPath();
            if (!cp) return;
            const model = context.workspaceState.get('rscModel') || '580vnx';
            const safeMode = context.workspaceState.get('rscMode', 'No Safe Mode') === 'Safe Mode';
            output.show(true);
            output.appendLine(`\n=== RAC Compile: ${path.basename(editor.document.fileName)} (${model}) ===`);
            const res = await compiler.compileFile(cp, model, editor.document.fileName, safeMode);
            if (res.ok) {
                if (res.rawStdout) {
                    output.appendLine(res.rawStdout);
                } else {
                    for (const sec of res.sections || []) {
                        output.appendLine(`@${sec.name} @ ${sec.org} (${sec.length} B): ${sec.hex}`);
                    }
                }
            } else {
                output.appendLine(`ERROR:\n${JSON.stringify(res.errors, null, 2)}`);
            }
        }),

        vscode.commands.registerCommand('rsc.profile', async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) return vscode.window.showWarningMessage('Open an .rsc file first.');
            await editor.document.save();
            const cp = await compiler.ensureCompilerPath();
            if (!cp) return;
            const model = context.workspaceState.get('rscModel') || '580vnx';
            output.show(true);
            const res = await compiler.profileFile(cp, model, editor.document.fileName);
            output.appendLine(`\n=== RAC Profile: ${path.basename(editor.document.fileName)} ===`);
            output.appendLine(JSON.stringify(res, null, 2));
        }),

        vscode.commands.registerCommand('rsc.debug', async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) return vscode.window.showWarningMessage('Open an .rsc file first.');
            await editor.document.save();
            await vscode.debug.startDebugging(undefined, {
                type: 'rsc',
                request: 'launch',
                name: 'Compile & Inject into CasioEmuLite',
                program: editor.document.fileName,
            });
        })
    );

    // DAP Debugger registration
    context.subscriptions.push(
        vscode.debug.registerDebugAdapterDescriptorFactory('rsc', {
            createDebugAdapterDescriptor() {
                return new vscode.DebugAdapterInlineImplementation(new RscDebugAdapter(context, compileAndInjectActive));
            },
        })
    );
}

function deactivate() {}

module.exports = { activate, deactivate };
