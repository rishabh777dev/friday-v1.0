const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('livekitBridge', {
  getToken: (roomName, identity) => ipcRenderer.invoke('get-livekit-token', roomName, identity)
});
