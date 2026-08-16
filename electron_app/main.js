const { app, BrowserWindow, screen, ipcMain } = require('electron');
const path = require('path');
const dotenv = require('dotenv');
const { AccessToken } = require('livekit-server-sdk');

// Enable Autoplay without user gesture for WebRTC Voice Audio
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

// Load root .env
dotenv.config({ path: path.join(__dirname, '..', '.env') });

let mainWindow;

// Generate LiveKit Cloud WebRTC Access Token
ipcMain.handle('get-livekit-token', async (event, roomName, identity) => {
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const url = process.env.LIVEKIT_URL;

  const room = roomName || 'friday-room';
  const id = identity || 'rishi-user';

  const at = new AccessToken(apiKey, apiSecret, {
    identity: id,
    name: 'Rishi',
  });

  at.addGrant({
    roomJoin: true,
    room: room,
    canPublish: true,
    canSubscribe: true,
  });

  const token = await at.toJwt();
  return { token, url };
});

function createWindow() {
  const primaryDisplay = screen.getPrimaryDisplay();
  const { width: screenWidth } = primaryDisplay.workAreaSize;

  const windowWidth = 360;
  const windowHeight = 56;
  const posX = Math.round((screenWidth - windowWidth) / 2);
  const posY = 6;

  mainWindow = new BrowserWindow({
    width: windowWidth,
    height: windowHeight,
    x: posX,
    y: posY,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    hasShadow: false,
    resizable: false,
    skipTaskbar: true,
    backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
    }
  });

  // Grant microphone access automatically
  mainWindow.webContents.session.setPermissionRequestHandler((webContents, permission, callback) => {
    if (permission === 'media') {
      return callback(true);
    }
    callback(true);
  });

  mainWindow.setAlwaysOnTop(true, 'screen-saver');
  mainWindow.loadFile(path.join(__dirname, 'dist', 'index.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(() => {
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
