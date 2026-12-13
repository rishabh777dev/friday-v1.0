const { app, BrowserWindow, screen, ipcMain, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const dotenv = require('dotenv');
const { AccessToken } = require('livekit-server-sdk');

// Enable Autoplay without user gesture for WebRTC Voice Audio
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

// Load root .env
dotenv.config({ path: path.join(__dirname, '..', '.env') });

let mainWindow = null;
let overlayWindow = null;
let tray = null;
let ipcRegistered = false;
let displayListenerRegistered = false;

function createFridayTrayIcon() {
  const size = 16;
  const buf = Buffer.alloc(size * size * 4, 0);
  const cx = (size - 1) / 2;
  const cy = (size - 1) / 2;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const idx = (y * size + x) * 4;
      const dist = Math.hypot(x - cx, y - cy);
      if (dist <= 7.2) {
        // Obsidian disc (#141418) with bright neutral outer ring
        const isRing = dist >= 4.4 && dist <= 6.2;
        const isCore = dist <= 1.8;
        if (isRing || isCore) {
          buf[idx] = 245;     // B
          buf[idx + 1] = 245; // G
          buf[idx + 2] = 250; // R
          buf[idx + 3] = 255; // A
        } else {
          buf[idx] = 24;
          buf[idx + 1] = 20;
          buf[idx + 2] = 20;
          buf[idx + 3] = 240;
        }
      }
    }
  }
  return nativeImage.createFromBitmap(buf, { width: size, height: size });
}

function showMainHud() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.showInactive();
  mainWindow.setAlwaysOnTop(true, 'screen-saver');
}

function sendTrayAction(action) {
  showMainHud();
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('tray-action', action);
  }
}

function setupTray() {
  if (tray) return;
  try {
    tray = new Tray(createFridayTrayIcon());
    tray.setToolTip('FRIDAY Dynamic Island (Click to Show HUD)');
    const menu = Menu.buildFromTemplate([
      { label: 'Show FRIDAY HUD', click: () => showMainHud() },
      { label: 'Hide HUD', click: () => { if (mainWindow && !mainWindow.isDestroyed()) mainWindow.hide(); } },
      { type: 'separator' },
      { label: 'Toggle Privacy Mode', click: () => sendTrayAction('toggle_mute') },
      { label: 'Open Controls', click: () => sendTrayAction('open_controls') },
      { label: 'Clear Screen Overlay', click: () => {
        if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('tray-action', 'clear_drawings');
      } },
      { type: 'separator' },
      { label: 'Quit FRIDAY', click: () => app.quit() },
    ]);
    tray.setContextMenu(menu);
    tray.on('click', () => showMainHud());
  } catch (err) {
    console.warn('[Tray setup notice]:', err);
  }
}

const COLLAPSED_W = 420;
const COLLAPSED_H = 84;

function getDisplayPayload() {
  const disp = screen.getPrimaryDisplay();
  return {
    bounds: disp.bounds,
    workArea: disp.workArea,
    scaleFactor: disp.scaleFactor || 1,
  };
}

function registerIpcHandlers() {
  if (ipcRegistered) return;
  ipcRegistered = true;

  // Generate LiveKit Cloud WebRTC Access Token
  ipcMain.handle('get-livekit-token', async (_event, roomName, identity) => {
    const apiKey = process.env.LIVEKIT_API_KEY;
    const apiSecret = process.env.LIVEKIT_API_SECRET;
    const url = process.env.LIVEKIT_URL;

    if (!apiKey || !apiSecret || !url) {
      return { token: null, url: null, error: 'Missing LIVEKIT_* environment variables' };
    }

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
      canPublishData: true,
    });

    const token = await at.toJwt();
    return { token, url };
  });

  ipcMain.handle('get-display-info', async () => getDisplayPayload());

  ipcMain.on('set-main-ignore-mouse', (_event, ignore) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setIgnoreMouseEvents(Boolean(ignore), { forward: true });
    }
  });

  ipcMain.on('toggle-notch-visibility', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (mainWindow.isVisible()) {
      mainWindow.hide();
    } else {
      showMainHud();
    }
  });

  ipcMain.on('show-notch', () => {
    showMainHud();
  });

  ipcMain.on('set-notch-size', (_event, { width, height }) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const currentDisplay = screen.getPrimaryDisplay();
    const wa = currentDisplay.workArea || currentDisplay.bounds;
    const clampedW = Math.min(Math.round(width), Math.max(COLLAPSED_W, wa.width - 16));
    const clampedH = Math.min(Math.round(height), Math.max(COLLAPSED_H, wa.height - 8));
    const newX = Math.round(currentDisplay.bounds.x + (currentDisplay.bounds.width - clampedW) / 2);
    mainWindow.setBounds({ x: newX, y: currentDisplay.bounds.y, width: clampedW, height: clampedH });
    mainWindow.setAlwaysOnTop(true, 'screen-saver');
  });

  let overlayHasInteractiveBoard = false;

  ipcMain.on('set-overlay-interactive', (_event, enabled) => {
    overlayHasInteractiveBoard = Boolean(enabled);
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      if (overlayHasInteractiveBoard) {
        overlayWindow.setIgnoreMouseEvents(true, { forward: true });
      } else {
        overlayWindow.setIgnoreMouseEvents(true);
      }
    }
  });

  ipcMain.on('raise-overlay', () => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      if (!overlayWindow.isVisible()) overlayWindow.showInactive();
      overlayWindow.setAlwaysOnTop(true, 'screen-saver');
      if (typeof overlayWindow.moveTop === 'function') {
        try { overlayWindow.moveTop(); } catch (_e) {}
      }
    }
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setAlwaysOnTop(true, 'screen-saver', 1);
      if (typeof mainWindow.moveTop === 'function') {
        try { mainWindow.moveTop(); } catch (_e) {}
      }
    }
  });

  ipcMain.on('set-overlay-ignore-mouse', (_event, ignore) => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      if (Boolean(ignore)) {
        overlayWindow.setIgnoreMouseEvents(true, overlayHasInteractiveBoard ? { forward: true } : undefined);
      } else {
        overlayWindow.setIgnoreMouseEvents(false);
      }
    }
  });

  ipcMain.on('quit-app', () => {
    app.quit();
  });
}

function createWindows() {
  registerIpcHandlers();

  const primaryDisplay = screen.getPrimaryDisplay();
  const screenWidth = primaryDisplay.bounds.width;
  const screenHeight = primaryDisplay.bounds.height;
  const screenX = primaryDisplay.bounds.x;
  const screenY = primaryDisplay.bounds.y;

  // 1. Dynamic Top Notch Island Window (ample bleed margin so drop-shadow never clips)
  const posX = Math.round(screenX + (screenWidth - COLLAPSED_W) / 2);
  const posY = screenY;

  mainWindow = new BrowserWindow({
    width: COLLAPSED_W,
    height: COLLAPSED_H,
    x: posX,
    y: posY,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    hasShadow: false,
    resizable: false,
    skipTaskbar: true,
    show: false,
    backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
    },
  });

  mainWindow.once('ready-to-show', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.showInactive();
    mainWindow.setAlwaysOnTop(true, 'screen-saver');
  });

  // Main HUD sits ABOVE overlayWindow (relativeLevel 1) so drawings never cover the Dynamic Island
  mainWindow.setAlwaysOnTop(true, 'screen-saver', 1);
  try { mainWindow.setVisibleOnAllWorkspaces?.(true, { visibleOnFullScreen: true }); } catch (_e) {}
  // Transparent outer margin passes clicks straight through until cursor enters #top-notch-card
  mainWindow.setIgnoreMouseEvents(true, { forward: true });

  // Restrict permissions strictly to audio/media capture
  const allowedPermissions = new Set(['media', 'audioCapture', 'microphone']);
  mainWindow.webContents.session.setPermissionRequestHandler((_webContents, permission, callback) => {
    callback(allowedPermissions.has(permission));
  });
  mainWindow.webContents.session.setPermissionCheckHandler((_webContents, permission) => {
    return allowedPermissions.has(permission);
  });

  mainWindow.webContents.on('console-message', (_event, _level, message, line, sourceId) => {
    console.log(`[Renderer Console] ${message} (${sourceId}:${line})`);
  });

  mainWindow.loadFile(path.join(__dirname, 'dist', 'index.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  // 2. Full-Screen Over-The-Screen HeyClicky Canvas Window
  overlayWindow = new BrowserWindow({
    x: screenX,
    y: screenY,
    width: screenWidth,
    height: screenHeight,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    hasShadow: false,
    resizable: false,
    skipTaskbar: true,
    focusable: false,
    show: false,
    backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
      backgroundThrottling: false,
    },
  });

  overlayWindow.once('ready-to-show', () => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    overlayWindow.showInactive();
    overlayWindow.setAlwaysOnTop(true, 'screen-saver');
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setAlwaysOnTop(true, 'screen-saver', 1);
    }
  });

  // Pure desktop pass-through without redundant forward hover events
  overlayWindow.setIgnoreMouseEvents(true);
  overlayWindow.setAlwaysOnTop(true, 'screen-saver');
  try { overlayWindow.setVisibleOnAllWorkspaces?.(true, { visibleOnFullScreen: true }); } catch (_e) {}

  overlayWindow.webContents.on('console-message', (_event, level, message, line, sourceId) => {
    if (level >= 2) {
      console.log(`[Overlay Console] ${message} (${sourceId}:${line})`);
    }
  });

  overlayWindow.webContents.on('did-fail-load', (_e, code, desc) => {
    console.error(`[Overlay Load Error] ${code}: ${desc}`);
  });

  overlayWindow.loadFile(path.join(__dirname, 'dist', 'index.html'), {
    query: { view: 'overlay' },
    hash: 'overlay',
  });

  overlayWindow.on('closed', () => {
    overlayWindow = null;
  });

  if (!displayListenerRegistered) {
    displayListenerRegistered = true;
    const syncDisplays = () => {
      const disp = screen.getPrimaryDisplay();
      const payload = getDisplayPayload();
      if (overlayWindow && !overlayWindow.isDestroyed()) {
        overlayWindow.setBounds(disp.bounds);
        overlayWindow.webContents.send('display-metrics-changed', payload);
      }
      if (mainWindow && !mainWindow.isDestroyed()) {
        const b = mainWindow.getBounds();
        const newX = Math.round(disp.bounds.x + (disp.bounds.width - b.width) / 2);
        mainWindow.setBounds({ x: newX, y: disp.bounds.y, width: b.width, height: b.height });
        mainWindow.webContents.send('display-metrics-changed', payload);
      }
    };
    screen.on('display-metrics-changed', syncDisplays);
    screen.on('display-added', syncDisplays);
    screen.on('display-removed', syncDisplays);
  }
}

const gotSingleLock = app.requestSingleInstanceLock();
if (!gotSingleLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.showInactive();
    }
  });

  app.whenReady().then(() => {
    createWindows();
    setupTray();

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindows();
      else showMainHud();
    });
  });

  app.on('before-quit', () => {
    if (tray) {
      tray.destroy();
      tray = null;
    }
  });

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') app.quit();
  });
}
