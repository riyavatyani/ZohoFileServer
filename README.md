# File Server — Setup & Usage Guide

## Project Structure

```
file_server/
├── server.py          ← Run this on the server machine
├── client_gui.py      ← Run this on each client machine
├── admin.py           ← Admin CLI (add/remove users, etc.)
├── users.json         ← Created automatically (hashed credentials)
├── server.log         ← Audit log (created automatically)
├── shared_files/      ← Created automatically
│   ├── admin/         ← Each user gets their own folder
│   └── alice/
└── README.md
```

---

## Requirements

- Python 3.10 or later
- No external packages needed — uses only Python standard library
- Tkinter is included with Python on Windows (check "tcl/tk" during install)

---

## Quick Start (Windows)

### 1. Start the server

```cmd
python server.py
```

The server starts on port 5000 and creates a default user:
- **Username:** `admin`
- **Password:** `admin123`

Change it immediately:
```cmd
python admin.py reset-password admin YourStrongPassword
```

### 2. Add users

```cmd
python admin.py add-user alice alice_password
python admin.py add-user bob   bob_password
python admin.py list-users
```

### 3. Launch the client GUI

On the same machine (local test):
```cmd
python client_gui.py
```

Server IP: `127.0.0.1`, Port: `5000`

On another machine on the same network:
```cmd
python client_gui.py
```

Server IP: your machine's IP (e.g. `192.168.1.50`), Port: `5000`

Find your IP:
```cmd
ipconfig
```

---

## Custom Port / Host

```cmd
python server.py --port 9000
python server.py --host 192.168.1.50 --port 5000
```

---

## Firewall (Windows)

Allow port 5000 through Windows Firewall so other PCs can connect:

```cmd
netsh advfirewall firewall add rule name="FileServer" protocol=TCP dir=in localport=5000 action=allow
```

---

## Protocol Reference (SMB/NFS inspired)

All commands are text lines over TCP. After AUTH, binary transfers use chunked streaming.

| Command | Format | Response |
|---------|--------|----------|
| AUTH | `AUTH <user> <sha256_hash>` | `200 OK <token>` or `401 UNAUTHORIZED` |
| LIST | `LIST .` | `200 OK <size>` then JSON array |
| UPLOAD | `UPLOAD <name> <bytes> <token>` | `200 READY` then binary stream |
| DOWNLOAD | `DOWNLOAD <name> <token>` | `200 OK <size>` then binary stream |
| DELETE | `DELETE <name> <token>` | `200 DELETED <name>` |
| MKDIR | `MKDIR <dir> <token>` | `200 MKDIR_OK <dir>` |
| RENAME | `RENAME <old> <new> <token>` | `200 RENAMED` |
| STATUS | `STATUS` | `200 OK <size>` then JSON |
| QUIT | `QUIT` | `200 BYE` |

---

## Security Features

| Feature | Implementation |
|---------|---------------|
| Password storage | SHA-256 hashed, never stored in plaintext |
| Wire security | SHA-256 hash sent over wire (never raw password) |
| Session tokens | UUID4 per login, required for all file ops |
| Path traversal | `Path.resolve()` checked against user directory |
| Per-user isolation | Each user has their own `shared_files/<username>/` directory |
| Audit logging | Every operation logged with timestamp, IP, and username |
| Multi-user | ThreadingTCPServer — 1 thread per client, up to 50 concurrent |

---

## Admin Commands

```cmd
# Add a user
python admin.py add-user <username> <password>

# Remove a user
python admin.py remove-user <username>

# List all users
python admin.py list-users

# Reset a password
python admin.py reset-password <username> <new_password>

# View server log
python admin.py log --lines 100
```

---

## How It Relates to NFS / SMB

This project implements the same conceptual layers as real file sharing protocols:

| Real Protocol | This Project |
|--------------|-------------|
| SMB authentication (NTLM/Kerberos) | SHA-256 hash + session token |
| SMB session setup | AUTH command → token |
| NFS file operations | UPLOAD / DOWNLOAD / LIST / DELETE |
| SMB share permissions | Per-user directories |
| SMB named pipe | TCP socket connection |
| NFS stateless model | Session token validates each request |
| SMB opportunistic locking | Threading lock per connection |
| Audit logging (Windows Event Log) | server.log |

---

## Testing on a Single Machine (two terminal windows)

**Terminal 1 — Start server:**
```cmd
python server.py
```

**Terminal 2 — Launch GUI:**
```cmd
python client_gui.py
```

Login with `admin` / `admin123`, upload any file, download it back.

---

## Common Issues

| Problem | Fix |
|---------|-----|
| `connection refused` | Server not running, or wrong IP/port |
| `401 UNAUTHORIZED` | Wrong username or password |
| `[WinError 10048]` port in use | Change port: `python server.py --port 5001` |
| Tkinter not found | Reinstall Python, tick "tcl/tk and IDLE" in installer |
| Other PC can't connect | Check Windows Firewall rule above |
