const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('livekitBridge', {
  getToken: (roomName, identity) => ipcRenderer.invoke('get-livekit-token', roomName, identity),
  getDisplayInfo: () => ipcRenderer.invoke('get-display-info'),
  setNotchSize: (size) => ipcRenderer.send('set-notch-size', size),
  setMainIgnoreMouse: (ignore) => ipcRenderer.send('set-main-ignore-mouse', ignore),
  setOverlayIgnoreMouse: (ignore) => ipcRenderer.send('set-overlay-ignore-mouse', ignore),
  setOverlayInteractive: (enabled) => ipcRenderer.send('set-overlay-interactive', enabled),
  raiseOverlay: () => ipcRenderer.send('raise-overlay'),
  toggleNotchVisibility: () => ipcRenderer.send('toggle-notch-visibility'),
  showNotch: () => ipcRenderer.send('show-notch'),
  quitApp: () => ipcRenderer.send('quit-app'),
  onTrayAction: (callback) => {
    const handler = (_e, action) => callback?.(action);
    ipcRenderer.on('tray-action', handler);
    return () => ipcRenderer.removeListener('tray-action', handler);
  },
  onDisplayMetricsChanged: (callback) => {
    const handler = (_e, info) => callback?.(info);
    ipcRenderer.on('display-metrics-changed', handler);
    return () => ipcRenderer.removeListener('display-metrics-changed', handler);
  },
});
