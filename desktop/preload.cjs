/**
 * Small, safe bridge between the app's own pages (pages/*.html) and the main process. AcademicGuard's web pages
 * (the main window) get no preload at all. What a page gets depends on its mode (--ag-mode from main.cjs).
 */
const { contextBridge, ipcRenderer } = require('electron');

const arg = (name) => process.argv.find((a) => a.startsWith(`--${name}=`))?.slice(name.length + 3);
const mode = arg('ag-mode');
const appVersion = arg('ag-version');

const on = (channel) => (listener) => {
  const handler = (_event, value) => listener(value);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
};

if (mode === 'setup') {
  contextBridge.exposeInMainWorld('agSetup', {
    appVersion,
    testServer: (url) => ipcRenderer.invoke('ag:test-server', url),
    useServer: (url) => ipcRenderer.invoke('ag:use-server', url),
    useLocal: () => ipcRenderer.invoke('ag:use-local'),
  });
} else if (mode === 'start') {
  // the start screen, then (first start only) the form for the first administrator
  contextBridge.exposeInMainWorld('agStart', {
    appVersion,
    onStep: on('ag:start-step'),
    onFailed: on('ag:start-failed'),
    openLogs: () => ipcRenderer.invoke('ag:open-logs'),
    createAdmin: (form) => ipcRenderer.invoke('ag:create-admin', form),
    changeMode: () => ipcRenderer.invoke('ag:change-server'),
    quit: () => ipcRenderer.invoke('ag:quit'),
  });
}
