const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('nyxDesktop', {
  interactive: on => ipcRenderer.send('interactive', !!on),
  visible: on => ipcRenderer.send('visible', !!on),
  fullscreen: on => ipcRenderer.send('fullscreen', !!on),
  quit: () => ipcRenderer.send('quit')
});
