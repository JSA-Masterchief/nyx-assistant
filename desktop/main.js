// Nyx on the desktop: two windows.
//  - the bar: a slim input (text + mic) sitting in the empty part of the taskbar
//  - her overlay: transparent and always on top, shown only while she's working
// Neither takes focus away from what you're doing unless you click into the bar.
const fs = require('fs');
const path = require('path');
const { app, BrowserWindow, ipcMain, screen, Tray, Menu, nativeImage } = require('electron');

const url = process.argv.find(a => /^https?:\/\//.test(a));
const NAME = (process.argv.find(a => a.startsWith('--name=')) || '--name=Nyx').slice(7) || 'Nyx';   // NYX_NAME
if (!url) { console.error('usage: electron . <url>'); app.exit(2); }
app.commandLine.appendSwitch('disable-renderer-backgrounding');

const prefsFile = () => path.join(app.getPath('userData'), 'nyx-desktop.json');
const loadPrefs = () => { try { return JSON.parse(fs.readFileSync(prefsFile(), 'utf8')); } catch { return {}; } };
const savePrefs = p => { try { fs.writeFileSync(prefsFile(), JSON.stringify(p)); } catch {} };

let overlay = null, bar = null, tray = null;

app.whenReady().then(() => {
  const display = screen.getPrimaryDisplay();
  const area = display.workArea, full = display.bounds;
  const prefs = loadPrefs();

  // her overlay: bottom-right, above the taskbar, hidden until she's needed
  // small, in the corner: enough to see her, never in the way
  const W = 300, H = Math.min(430, area.height);
  overlay = new BrowserWindow({
    width: W, height: H, x: area.x + area.width - W - 8, y: area.y + area.height - H - 4,
    transparent: true, backgroundColor: '#00000000', frame: false, hasShadow: false, show: false,
    resizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true, focusable: true,
    alwaysOnTop: true, title: NAME,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, backgroundThrottling: false }
  });
  overlay.setAlwaysOnTop(true, 'floating');
  overlay.setIgnoreMouseEvents(true, { forward: true });
  overlay.loadURL(url);

  // the bar: in the taskbar's strip (the taskbar is whatever the work area leaves out at the bottom)
  const taskbarH = Math.max(32, full.y + full.height - (area.y + area.height));
  // default: right-aligned against the system tray (its left edge comes from the Python side as --bar-right),
  // where the taskbar's free space is, and the side that doesn't grow as you open apps
  const BW = 300, BH = Math.max(30, Math.min(40, taskbarH - 8));
  const arg = process.argv.find(a => a.startsWith('--bar-right='));
  const trayLeft = arg ? Number(arg.split('=')[1]) : full.x + full.width - 330;
  const bx = prefs.barPos ?? Math.max(full.x, trayLeft - BW - 12);
  bar = new BrowserWindow({
    width: BW, height: BH, x: bx, y: full.y + full.height - taskbarH + Math.round((taskbarH - BH) / 2),
    transparent: true, backgroundColor: '#00000000', frame: false, hasShadow: false, resizable: false,
    maximizable: false, fullscreenable: false, skipTaskbar: true, alwaysOnTop: true, title: NAME + ' bar',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true }
  });
  bar.setAlwaysOnTop(true, 'screen-saver');                    // above the taskbar itself
  const u = new URL(url); u.pathname = '/bar.html'; u.searchParams.delete('overlay');
  bar.loadURL(u.toString());
  bar.on('moved', () => { const [x] = bar.getPosition(); savePrefs({ ...loadPrefs(), barPos: x }); });

  // Windows re-raises the taskbar whenever you switch apps, which would bury the
  // bar: keep putting it back on top. During fullscreen apps it steps aside.
  let barAside = false;
  setInterval(() => {
    if (bar && !bar.isDestroyed() && bar.isVisible() && !barAside) { bar.setAlwaysOnTop(true, 'screen-saver'); bar.moveTop(); }
  }, 700);
  ipcMain.on('fullscreen', (_e, on) => {
    barAside = !!on;
    if (on && bar.isVisible()) bar.hide(); else if (!on && !bar.isVisible()) bar.showInactive();
  });

  // the overlay page asks to be shown or hidden as her state changes; showing never steals focus
  ipcMain.on('visible', (_e, on) => {
    if (on && !overlay.isVisible()) { overlay.showInactive(); overlay.setAlwaysOnTop(true, 'floating'); }
    else if (!on && overlay.isVisible()) overlay.hide();
  });
  ipcMain.on('interactive', (e, on) => {
    const w = BrowserWindow.fromWebContents(e.sender);
    if (w === overlay) overlay.setIgnoreMouseEvents(!on, { forward: true });
  });
  ipcMain.on('quit', () => app.quit());

  tray = new Tray(nativeImage.createFromPath(path.join(__dirname, 'icon.png')));
  tray.setToolTip(NAME);
  const menu = () => Menu.buildFromTemplate([
    { label: bar.isVisible() ? 'Hide the bar' : 'Show the bar', click: () => (bar.isVisible() ? bar.hide() : bar.show()) },
    { label: 'Show ' + NAME + ' now', click: () => overlay.showInactive() },
    { type: 'separator' },
    { label: 'Quit ' + NAME, click: () => app.quit() }
  ]);
  tray.on('click', () => (bar.isVisible() ? bar.hide() : bar.show()));
  tray.on('right-click', () => tray.popUpContextMenu(menu()));
});
app.on('window-all-closed', () => app.quit());
