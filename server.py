"""
FILE SERVER — server.py  (Advanced Edition)
============================================
Cross-platform TCP file server (Windows / Linux / macOS)

CORE:  SHA-256 auth, session tokens, per-user dirs, threading, path safety, audit log
ADVANCED:
  ✓ TLS encryption          --tls flag, auto self-signed cert
  ✓ Gzip compression        UPLOAD/DOWNLOAD with GZIP flag
  ✓ Resumable uploads       RESUME=<offset> flag
  ✓ File versioning         last 3 versions kept on overwrite/delete
  ✓ Shareable one-time links SHARELINK / GETSHARED commands
  ✓ Role-based access       admin / user / readonly
  ✓ Rate limiting           N connections per IP per minute
  ✓ Live events (push)      SUBSCRIBE — server broadcasts to clients
  ✓ MD5 integrity checks    every transfer returns MD5
  ✓ Quota enforcement       per-user storage cap
  ✓ Server-side copy        COPY command
  ✓ File search             SEARCH <query>
  ✓ Live log access         GETLOG (admin)
  ✓ Session listing         SESSIONS (admin)
  ✓ Set role/quota          SETROLE / SETQUOTA (admin)

Usage:
  python server.py                  # plain TCP :5000
  python server.py --tls            # TLS :5000
  python server.py --port 9000 --quota 500
"""

import os, sys, json, socket, hashlib, logging, argparse, threading
import socketserver, uuid, shutil, gzip, time, ssl, fnmatch
from pathlib import Path
from datetime import datetime
from collections import defaultdict

BASE_DIR     = Path(__file__).parent.resolve()
SHARED_DIR   = BASE_DIR / "shared_files"
USERS_FILE   = BASE_DIR / "users.json"
LOG_FILE     = BASE_DIR / "server.log"
VERSIONS_DIR = BASE_DIR / ".versions"
LINKS_FILE   = BASE_DIR / "share_links.json"
CERT_FILE    = BASE_DIR / "server.crt"
KEY_FILE     = BASE_DIR / "server.key"
CHUNK_SIZE   = 65536
MAX_CLIENTS  = 50
BANNER       = "FILESERVER/2.0"
MAX_VERSIONS = 3
RATE_WINDOW  = 60
RATE_LIMIT   = 30
USE_TLS      = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("fileserver")


class RateLimiter:
    def __init__(self, max_conn, window):
        self._max = max_conn; self._window = window
        self._hits = defaultdict(list); self._lock = threading.Lock()
    def allow(self, ip):
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits[ip] if now - t < self._window]
            hits.append(now); self._hits[ip] = hits
            return len(hits) <= self._max

rate_limiter = RateLimiter(RATE_LIMIT, RATE_WINDOW)


class UserStore:
    ROLES = {"admin", "user", "readonly"}
    def __init__(self, path):
        self.path = path; self._lock = threading.Lock()
        if not path.exists(): self._save({})
    def _load(self):
        with open(self.path, "r", encoding="utf-8") as f: return json.load(f)
    def _save(self, data):
        with open(self.path, "w", encoding="utf-8") as f: json.dump(data, f, indent=2)
    @staticmethod
    def hash_password(pw): return hashlib.sha256(pw.encode()).hexdigest()
    def add_user(self, username, password, role="user", quota_mb=0):
        with self._lock:
            data = self._load()
            if username in data: return False
            data[username] = {"pw_hash": self.hash_password(password),
                              "role": role if role in self.ROLES else "user",
                              "quota_mb": quota_mb, "created": str(datetime.now())[:19]}
            self._save(data); return True
    def verify(self, username, pw_hash):
        with self._lock:
            u = self._load().get(username)
            return bool(u and u["pw_hash"] == pw_hash)
    def get_role(self, username):
        with self._lock: return self._load().get(username, {}).get("role", "user")
    def get_quota(self, username):
        with self._lock:
            mb = self._load().get(username, {}).get("quota_mb", 0)
            return mb * 1024 * 1024
    def list_users(self):
        with self._lock: return list(self._load().keys())
    def get_all(self):
        with self._lock: return self._load()
    def remove_user(self, username):
        with self._lock:
            data = self._load()
            if username not in data: return False
            del data[username]; self._save(data); return True
    def update_field(self, username, field, value):
        with self._lock:
            data = self._load()
            if username not in data: return False
            data[username][field] = value; self._save(data); return True


class SessionManager:
    def __init__(self):
        self._sessions = {}; self._lock = threading.Lock()
    def create(self, username, role):
        token = str(uuid.uuid4())
        with self._lock:
            self._sessions[token] = {"username": username, "role": role,
                                     "created": time.time(), "last_seen": time.time()}
        return token
    def validate(self, token):
        with self._lock:
            s = self._sessions.get(token)
            if s: s["last_seen"] = time.time(); return s["username"]
            return None
    def get_role(self, token):
        with self._lock: return self._sessions.get(token, {}).get("role", "user")
    def destroy(self, token):
        with self._lock: self._sessions.pop(token, None)
    def active_count(self):
        with self._lock: return len(self._sessions)
    def all_sessions(self):
        with self._lock:
            return [{"token": t[:8]+"...", "username": s["username"],
                     "role": s["role"], "age_s": int(time.time()-s["created"])}
                    for t, s in self._sessions.items()]


class ShareLinkManager:
    def __init__(self, path):
        self.path = path; self._lock = threading.Lock()
        if not path.exists(): self._save({})
    def _load(self):
        if not self.path.exists(): return {}
        with open(self.path, "r", encoding="utf-8") as f: return json.load(f)
    def _save(self, data):
        with open(self.path, "w", encoding="utf-8") as f: json.dump(data, f, indent=2)
    def create(self, username, file_path, expires_s=3600, one_time=True):
        link_id = str(uuid.uuid4())[:12]
        with self._lock:
            data = self._load()
            data[link_id] = {"username": username, "file_path": file_path,
                             "created": time.time(), "expires": time.time()+expires_s,
                             "one_time": one_time, "used": False}
            self._save(data)
        return link_id
    def consume(self, link_id):
        with self._lock:
            data = self._load(); entry = data.get(link_id)
            if not entry: return None
            if time.time() > entry["expires"]:
                del data[link_id]; self._save(data); return None
            if entry["one_time"] and entry["used"]: return None
            entry["used"] = True
            if entry["one_time"]: del data[link_id]
            else: data[link_id] = entry
            self._save(data); return entry
    def list_by_user(self, username):
        with self._lock:
            data = self._load(); now = time.time()
            return [{"id": lid, **v} for lid, v in data.items()
                    if v["username"] == username and now < v["expires"]]


class EventBus:
    def __init__(self):
        self._subs = defaultdict(list); self._lock = threading.Lock()
    def subscribe(self, username, conn):
        with self._lock: self._subs[username].append(conn)
    def unsubscribe(self, username, conn):
        with self._lock:
            if conn in self._subs.get(username, []): self._subs[username].remove(conn)
    def publish(self, event_type, username, data):
        payload = json.dumps({"event": event_type, "data": data, "ts": time.time()})
        msg = f"EVENT {len(payload)}\n{payload}".encode("utf-8")
        with self._lock: conns = list(self._subs.get(username, []))
        for c in conns:
            try: c.sendall(msg)
            except: pass
    def broadcast(self, event_type, data):
        payload = json.dumps({"event": event_type, "data": data, "ts": time.time()})
        msg = f"EVENT {len(payload)}\n{payload}".encode("utf-8")
        with self._lock: all_c = [c for cs in self._subs.values() for c in cs]
        for c in all_c:
            try: c.sendall(msg)
            except: pass


def save_version(target: Path, username: str):
    if not target.exists() or not target.is_file(): return
    ver_dir = VERSIONS_DIR / username
    ver_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(ver_dir.glob(f"{target.name}.v*"))
    dest = ver_dir / f"{target.name}.v{len(existing)+1}"
    shutil.copy2(target, dest)
    for old in sorted(ver_dir.glob(f"{target.name}.v*"))[:-MAX_VERSIONS]:
        old.unlink(missing_ok=True)

def list_versions(username: str, filename: str) -> list:
    ver_dir = VERSIONS_DIR / username
    if not ver_dir.exists(): return []
    return sorted([p.name for p in ver_dir.glob(f"{filename}.v*")],
                  key=lambda x: int(x.rsplit(".v",1)[-1]))

def restore_version(username, filename, ver_n, target):
    src = VERSIONS_DIR / username / f"{filename}.v{ver_n}"
    if not src.exists(): return False
    shutil.copy2(src, target); return True

def user_dir_size(username):
    udir = SHARED_DIR / username
    return sum(f.stat().st_size for f in udir.rglob("*") if f.is_file()) if udir.exists() else 0

def md5_of_file(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK_SIZE): h.update(chunk)
    return h.hexdigest()

def send_line(conn, msg): conn.sendall((msg + "\n").encode("utf-8"))
def recv_line(rfile):
    line = rfile.readline(8192)
    if not line: raise ConnectionResetError("disconnected")
    return line.decode("utf-8").strip()

def safe_path(username, filename):
    user_dir = SHARED_DIR / username
    user_dir.mkdir(parents=True, exist_ok=True)
    target = (user_dir / filename).resolve()
    try: target.relative_to(user_dir.resolve()); return target
    except ValueError: return None


user_store  = UserStore(USERS_FILE)
session_mgr = SessionManager()
share_mgr   = ShareLinkManager(LINKS_FILE)
event_bus   = EventBus()


class FileServerHandler(socketserver.BaseRequestHandler):
    def handle(self):
        client_ip = self.client_address[0]
        if not rate_limiter.allow(client_ip):
            try: self.request.sendall(b"429 RATE_LIMITED\n")
            except: pass
            log.warning(f"[RATE LIMIT] {client_ip}"); return

        conn = self.request; rfile = conn.makefile("rb")
        token = None; username = None; role = "user"
        try:
            send_line(conn, f"{BANNER} READY")
            line = recv_line(rfile); parts = line.split()
            if len(parts) != 3 or parts[0] != "AUTH":
                send_line(conn, "400 BAD_REQUEST"); return
            _, uname, pw_hash = parts
            if user_store.verify(uname, pw_hash):
                role = user_store.get_role(uname)
                token = session_mgr.create(uname, role)
                username = uname
                send_line(conn, f"200 OK {token} ROLE={role}")
                log.info(f"[AUTH OK] {client_ip} -> {username} role={role}")
                event_bus.publish("user_online", username, {"username": username})
            else:
                send_line(conn, "401 UNAUTHORIZED")
                log.warning(f"[AUTH FAIL] {client_ip} user={uname}"); return

            while True:
                line = recv_line(rfile)
                if not line: continue
                raw = line.split(); cmd = raw[0].upper()

                if cmd == "QUIT":
                    send_line(conn, "200 BYE"); break

                elif cmd == "SUBSCRIBE":
                    event_bus.subscribe(username, conn)
                    send_line(conn, "200 SUBSCRIBED")

                elif cmd == "LIST":
                    tok = raw[-1].strip()
                    sub = " ".join(raw[1:-1]) if len(raw) > 2 else "."
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._list(conn, username, sub)

                elif cmd == "SEARCH":
                    tok = raw[-1].strip(); q = " ".join(raw[1:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._search(conn, username, q)

                elif cmd == "DISKINFO":
                    tok = raw[-1].strip()
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._diskinfo(conn, username)

                elif cmd == "STATUS":
                    self._status(conn)

                elif cmd == "UPLOAD":
                    if role == "readonly":
                        send_line(conn, "403 FORBIDDEN readonly"); continue
                    tok = raw[-1].strip()
                    flags = {p for p in raw if p.startswith("GZIP") or p.startswith("RESUME=")}
                    use_gz = "GZIP" in flags
                    resume = 0
                    for f in flags:
                        if f.startswith("RESUME="):
                            try: resume = int(f.split("=",1)[1])
                            except: pass
                    clean = [p for p in raw[1:-1] if not p.startswith("GZIP") and not p.startswith("RESUME=")]
                    if len(clean) < 2:
                        send_line(conn, "400 BAD_REQUEST"); continue
                    fsize = clean[-1]; fname = " ".join(clean[:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    quota = user_store.get_quota(username)
                    if quota > 0 and user_dir_size(username) + int(fsize) > quota:
                        send_line(conn, "507 QUOTA_EXCEEDED"); continue
                    self._upload(conn, rfile, username, fname, int(fsize), client_ip, use_gz, resume)

                elif cmd == "DOWNLOAD":
                    tok = raw[-1].strip(); use_gz = "GZIP" in raw
                    fname = " ".join(p for p in raw[1:-1] if p != "GZIP")
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._download(conn, username, fname, client_ip, use_gz)

                elif cmd == "DELETE":
                    if role == "readonly":
                        send_line(conn, "403 FORBIDDEN"); continue
                    tok = raw[-1].strip(); fname = " ".join(raw[1:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._delete(conn, username, fname, client_ip)

                elif cmd == "MKDIR":
                    if role == "readonly":
                        send_line(conn, "403 FORBIDDEN"); continue
                    tok = raw[-1].strip(); dname = " ".join(raw[1:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._mkdir(conn, username, dname, client_ip)

                elif cmd == "RENAME":
                    if role == "readonly":
                        send_line(conn, "403 FORBIDDEN"); continue
                    tok = raw[-1].strip(); new = raw[-2]; old = " ".join(raw[1:-2])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._rename(conn, username, old, new, client_ip)

                elif cmd == "COPY":
                    if role == "readonly":
                        send_line(conn, "403 FORBIDDEN"); continue
                    tok = raw[-1].strip(); dst = raw[-2]; src = " ".join(raw[1:-2])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._copy(conn, username, src, dst, client_ip)

                elif cmd == "CHANGEPW":
                    tok = raw[-1].strip(); nh = raw[-2].strip(); oh = raw[-3].strip()
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._changepw(conn, username, oh, nh, client_ip)

                elif cmd == "SHARELINK":
                    tok = raw[-1].strip()
                    expires = int(raw[-2]) if raw[-2].isdigit() else 3600
                    fname = " ".join(raw[1:-2])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._sharelink(conn, username, fname, expires)

                elif cmd == "MYLINKS":
                    tok = raw[-1].strip()
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    links = share_mgr.list_by_user(username)
                    p = json.dumps(links).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

                elif cmd == "GETSHARED":
                    lid = raw[1] if len(raw) > 1 else ""
                    self._getshared(conn, lid, client_ip)

                elif cmd == "VERSIONS":
                    tok = raw[-1].strip(); fname = " ".join(raw[1:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    vlist = list_versions(username, fname)
                    p = json.dumps(vlist).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

                elif cmd == "RESTORE":
                    tok = raw[-1].strip(); ver_n = int(raw[-2]) if raw[-2].isdigit() else 1
                    fname = " ".join(raw[1:-2])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    target = safe_path(username, fname)
                    if target and restore_version(username, fname, ver_n, target):
                        send_line(conn, f"200 RESTORED {fname} v{ver_n}")
                    else:
                        send_line(conn, "404 VERSION_NOT_FOUND")

                elif cmd == "CHECKSUM":
                    tok = raw[-1].strip(); fname = " ".join(raw[1:-1])
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    target = safe_path(username, fname)
                    if not target or not target.exists():
                        send_line(conn, "404 NOT_FOUND"); continue
                    send_line(conn, f"200 MD5={md5_of_file(target)}")

                elif cmd == "SETROLE":
                    if role != "admin": send_line(conn, "403 ADMIN_ONLY"); continue
                    tok = raw[-1].strip(); new_role = raw[-2]; tuser = raw[-3]
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    if new_role not in UserStore.ROLES:
                        send_line(conn, "400 INVALID_ROLE"); continue
                    user_store.update_field(tuser, "role", new_role)
                    send_line(conn, f"200 ROLE_SET {tuser}={new_role}")

                elif cmd == "SETQUOTA":
                    if role != "admin": send_line(conn, "403 ADMIN_ONLY"); continue
                    tok = raw[-1].strip(); mb = raw[-2]; tuser = raw[-3]
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    user_store.update_field(tuser, "quota_mb", int(mb))
                    send_line(conn, f"200 QUOTA_SET {tuser}={mb}MB")

                elif cmd == "SESSIONS":
                    if role != "admin": send_line(conn, "403 ADMIN_ONLY"); continue
                    tok = raw[-1].strip()
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    p = json.dumps(session_mgr.all_sessions()).encode()
                    send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

                elif cmd == "GETLOG":
                    if role != "admin": send_line(conn, "403 ADMIN_ONLY"); continue
                    tok = raw[-1].strip()
                    nlines = int(raw[-2]) if len(raw) > 2 and raw[-2].isdigit() else 50
                    if session_mgr.validate(tok) != username:
                        send_line(conn, "403 FORBIDDEN"); continue
                    self._getlog(conn, nlines)

                else:
                    send_line(conn, f"400 UNKNOWN_COMMAND {cmd}")

        except (ConnectionResetError, BrokenPipeError):
            log.info(f"[DISCONNECT] {client_ip}")
        except Exception as e:
            log.error(f"[ERROR] {client_ip}: {e}", exc_info=True)
            try: send_line(conn, f"500 INTERNAL_ERROR {e}")
            except: pass
        finally:
            if token: session_mgr.destroy(token)
            if username: event_bus.unsubscribe(username, conn)
            rfile.close()
            log.info(f"[CLOSE] {client_ip} user={username}")

    # ── Handlers ──────────────────────────────────────────────────────────

    def _list(self, conn, username, subpath="."):
        user_dir = SHARED_DIR / username; user_dir.mkdir(parents=True, exist_ok=True)
        td = user_dir if subpath in (".", "", "/") else safe_path(username, subpath)
        if td is None or not td.is_dir():
            send_line(conn, "404 NOT_FOUND directory"); return
        files = []
        for p in sorted(td.iterdir()):
            stat = p.stat()
            rel = str(p.relative_to(user_dir)).replace("\\", "/")
            files.append({"name": p.name, "path": rel, "size": stat.st_size,
                          "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                          "type": "dir" if p.is_dir() else "file",
                          "versions": len(list_versions(username, p.name)) if p.is_file() else 0})
        p = json.dumps(files).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

    def _search(self, conn, username, query):
        user_dir = SHARED_DIR / username; user_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for p in user_dir.rglob("*"):
            if query.lower() in p.name.lower():
                rel = str(p.relative_to(user_dir)).replace("\\", "/")
                results.append({"name": p.name, "path": rel,
                                "size": p.stat().st_size if p.is_file() else 0,
                                "type": "dir" if p.is_dir() else "file"})
        py = json.dumps(results).encode(); send_line(conn, f"200 OK {len(py)}"); conn.sendall(py)

    def _diskinfo(self, conn, username):
        user_dir = SHARED_DIR / username; user_dir.mkdir(parents=True, exist_ok=True)
        total = sum(f.stat().st_size for f in user_dir.rglob("*") if f.is_file())
        fc = sum(1 for f in user_dir.rglob("*") if f.is_file())
        dc = sum(1 for f in user_dir.rglob("*") if f.is_dir())
        quota = user_store.get_quota(username)
        info = {"total_size": total, "file_count": fc, "dir_count": dc,
                "username": username, "quota_bytes": quota,
                "quota_pct": round(total/quota*100,1) if quota>0 else 0}
        p = json.dumps(info).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

    def _upload(self, conn, rfile, username, fname, fsize, client_ip, use_gz=False, resume=0):
        target = safe_path(username, fname)
        if target is None: send_line(conn, "403 FORBIDDEN"); return
        if target.exists() and target.is_file(): save_version(target, username)
        send_line(conn, f"200 READY RESUME={resume}")
        received = resume
        try:
            with open(target, "ab" if resume > 0 else "wb") as f:
                if use_gz:
                    compressed = b""
                    while received < fsize:
                        chunk = rfile.read(min(CHUNK_SIZE, fsize-received))
                        if not chunk: break
                        compressed += chunk; received += len(chunk)
                    f.write(gzip.decompress(compressed))
                else:
                    while received < fsize:
                        chunk = rfile.read(min(CHUNK_SIZE, fsize-received))
                        if not chunk: break
                        f.write(chunk); received += len(chunk)
            md5 = md5_of_file(target)
            send_line(conn, f"200 UPLOAD_OK {fname} MD5={md5}")
            log.info(f"[UPLOAD] {client_ip}/{username} -> {fname} ({received}B) md5={md5[:8]}")
            event_bus.publish("file_uploaded", username, {"filename": fname, "size": received})
        except Exception as e:
            send_line(conn, f"500 UPLOAD_FAILED {e}")

    def _download(self, conn, username, fname, client_ip, use_gz=False):
        target = safe_path(username, fname)
        if target is None: send_line(conn, "403 FORBIDDEN"); return
        if not target.exists() or not target.is_file():
            send_line(conn, f"404 NOT_FOUND {fname}"); return
        if use_gz:
            with open(target, "rb") as f: data = gzip.compress(f.read(), compresslevel=6)
            md5 = hashlib.md5(data).hexdigest()
            send_line(conn, f"200 OK {len(data)} GZIP MD5={md5}"); conn.sendall(data)
        else:
            fsize = target.stat().st_size; md5 = md5_of_file(target)
            send_line(conn, f"200 OK {fsize} MD5={md5}")
            with open(target, "rb") as f:
                while chunk := f.read(CHUNK_SIZE): conn.sendall(chunk)
        log.info(f"[DOWNLOAD] {client_ip}/{username} <- {fname} gz={use_gz}")

    def _delete(self, conn, username, fname, client_ip):
        target = safe_path(username, fname)
        if target is None: send_line(conn, "403 FORBIDDEN"); return
        if not target.exists(): send_line(conn, f"404 NOT_FOUND {fname}"); return
        if target.is_file(): save_version(target, username)
        if target.is_dir(): shutil.rmtree(target)
        else: target.unlink()
        send_line(conn, f"200 DELETED {fname}")
        log.info(f"[DELETE] {client_ip}/{username} removed {fname}")
        event_bus.publish("file_deleted", username, {"filename": fname})

    def _mkdir(self, conn, username, dname, client_ip):
        target = safe_path(username, dname)
        if target is None: send_line(conn, "403 FORBIDDEN"); return
        target.mkdir(parents=True, exist_ok=True)
        send_line(conn, f"200 MKDIR_OK {dname}")

    def _rename(self, conn, username, old, new, client_ip):
        o = safe_path(username, old); n = safe_path(username, new)
        if o is None or n is None: send_line(conn, "403 FORBIDDEN"); return
        if not o.exists(): send_line(conn, f"404 NOT_FOUND {old}"); return
        o.rename(n); send_line(conn, f"200 RENAMED {old} -> {new}")
        log.info(f"[RENAME] {username} {old} -> {new}")

    def _copy(self, conn, username, src, dst, client_ip):
        s = safe_path(username, src); d = safe_path(username, dst)
        if s is None or d is None: send_line(conn, "403 FORBIDDEN"); return
        if not s.exists(): send_line(conn, f"404 NOT_FOUND {src}"); return
        if s.is_dir(): shutil.copytree(s, d)
        else: shutil.copy2(s, d)
        send_line(conn, f"200 COPY_OK {src} -> {dst}")
        log.info(f"[COPY] {username} {src} -> {dst}")

    def _changepw(self, conn, username, oh, nh, client_ip):
        if not user_store.verify(username, oh):
            send_line(conn, "401 WRONG_PASSWORD"); return
        with user_store._lock:
            data = user_store._load()
            data[username]["pw_hash"] = nh
            data[username]["pw_changed"] = str(datetime.now())[:19]
            user_store._save(data)
        send_line(conn, "200 PASSWORD_CHANGED")
        log.info(f"[CHANGEPW] {username}")

    def _sharelink(self, conn, username, fname, expires):
        target = safe_path(username, fname)
        if target is None or not target.exists():
            send_line(conn, "404 NOT_FOUND"); return
        lid = share_mgr.create(username, fname, expires_s=expires)
        send_line(conn, f"200 LINK_ID={lid} EXPIRES={expires}s")
        log.info(f"[SHARELINK] {username} shared {fname} -> {lid}")

    def _getshared(self, conn, link_id, client_ip):
        entry = share_mgr.consume(link_id)
        if not entry: send_line(conn, "404 LINK_NOT_FOUND_OR_EXPIRED"); return
        target = safe_path(entry["username"], entry["file_path"])
        if not target or not target.exists():
            send_line(conn, "404 FILE_MISSING"); return
        fsize = target.stat().st_size; md5 = md5_of_file(target)
        send_line(conn, f"200 OK {fsize} MD5={md5} NAME={target.name}")
        with open(target, "rb") as f:
            while chunk := f.read(CHUNK_SIZE): conn.sendall(chunk)
        log.info(f"[GETSHARED] {client_ip} got {target.name}")

    def _status(self, conn):
        info = {"server": BANNER, "active_sessions": session_mgr.active_count(),
                "users": len(user_store.list_users()), "tls": USE_TLS,
                "features": ["compression","versioning","share_links","roles",
                             "rate_limiting","live_events","checksum","quota","copy","search"]}
        p = json.dumps(info).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)

    def _getlog(self, conn, nlines):
        lines = LOG_FILE.read_text(encoding="utf-8").splitlines()[-nlines:] if LOG_FILE.exists() else []
        p = json.dumps(lines).encode(); send_line(conn, f"200 OK {len(p)}"); conn.sendall(p)


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True; daemon_threads = True; max_children = MAX_CLIENTS


def generate_self_signed_cert():
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        import datetime as dt
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        KEY_FILE.write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, u"FileServer")])
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(dt.datetime.utcnow())
            .not_valid_after(dt.datetime.utcnow() + dt.timedelta(days=3650))
            .sign(key, hashes.SHA256()))
        CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        log.info("[TLS] Self-signed cert generated"); return True
    except ImportError:
        log.warning("[TLS] pip install cryptography  to enable TLS"); return False


def main():
    global USE_TLS
    parser = argparse.ArgumentParser(description="Advanced File Server v2.0")
    parser.add_argument("--host",  default="0.0.0.0")
    parser.add_argument("--port",  type=int, default=5000)
    parser.add_argument("--tls",   action="store_true")
    parser.add_argument("--quota", type=int, default=0, help="Default quota MB (0=unlimited)")
    args = parser.parse_args(); USE_TLS = args.tls
    SHARED_DIR.mkdir(exist_ok=True); VERSIONS_DIR.mkdir(exist_ok=True)
    if not user_store.list_users():
        user_store.add_user("admin", "admin123", role="admin", quota_mb=0)
        log.warning("Created: admin / admin123 — change this!")
    log.info(f"Starting {BANNER} on {args.host}:{args.port}")
    log.info(f"  TLS={args.tls}  Quota={args.quota}MB  Versioning=ON  Compression=ON")
    log.info(f"  Features: share_links rate_limit live_events checksum copy search roles")
    with ThreadedTCPServer((args.host, args.port), FileServerHandler) as server:
        if args.tls:
            if not CERT_FILE.exists() or not KEY_FILE.exists():
                if not generate_self_signed_cert(): return
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(CERT_FILE), str(KEY_FILE))
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
            log.info("[TLS] Encrypted socket active")
        try: server.serve_forever()
        except KeyboardInterrupt: log.info("Server stopped.")

if __name__ == "__main__":
    main()
