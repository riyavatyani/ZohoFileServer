# File Server — Web UI (React + Node.js)

## Architecture

```
[Python TCP Server :5000] ←─TCP──→ [Node Express Bridge :3001] ←─HTTP──→ [React UI :5173]
      server.py                           web/server/index.js                web/client/
```

## Setup (Windows)

You need 3 terminals. Open them all in the `file_server/` folder.

---

### Terminal 1 — Python file server

```cmd
python server.py
```
Runs on port 5000. Creates `admin / admin123` on first run.

---

### Terminal 2 — Node.js Express bridge

```cmd
cd web\server
npm install
npm start
```
Runs on http://localhost:3001

---

### Terminal 3 — React frontend

```cmd
cd web\client
npm install
npm run dev
```
Opens on http://localhost:5173

---

## Open browser

Go to: **http://localhost:5173**

Login with: `admin` / `admin123`

---

## Add users

```cmd
python admin.py add-user alice alice123
python admin.py add-user bob   bob456
python admin.py list-users
```

---

## Features

| Feature | Location |
|---------|----------|
| Login screen | Auto-redirects on connect |
| Dashboard with stats + chart | Dashboard tab |
| File browser with sort/search | Files tab |
| Drag-and-drop upload | Drop anywhere on Files tab |
| Upload progress bars | Bottom-right overlay |
| File preview (text/image/hex) | Click Preview or double-click |
| Sub-folder navigation + breadcrumb | Click folders to drill in |
| Right-click context menu | Right-click any file |
| Download files | Download button or context menu |
| Delete with confirm | Delete button or context menu |
| Rename files | Rename button or context menu |
| Create folders | New Folder button |
| Transfer history | History tab |
| Change password | Sidebar → Change Password |

---

## Production build

```cmd
cd web\client
npm run build
```

Then serve the `dist/` folder via nginx or any static host.
Point the Express server's CORS origin to your domain.

---

## Firewall

Allow port 5000 for Python server (if clients on other PCs):
```cmd
netsh advfirewall firewall add rule name="FileServer" protocol=TCP dir=in localport=5000 action=allow
```
