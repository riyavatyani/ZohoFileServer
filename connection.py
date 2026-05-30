"""
connection.py — Shared TCP connection layer
============================================
Used by both client_pyqt.py and client_flet.py.
Implements the full file server protocol over TCP.
"""

import os
import json
import socket
import hashlib
import threading
from pathlib import Path

CHUNK_SIZE = 65536


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class ServerConnection:
    """
    Thread-safe TCP connection to the Python file server.
    Each public method acquires _lock for command+response,
    but releases it during binary data streaming so other
    threads can still operate.
    """

    def __init__(self, host: str, port: int, username: str, password: str):
        self.host     = host
        self.port     = port
        self.username = username
        self.token: str | None = None
        self._sock: socket.socket | None = None
        self._rfile  = None
        self._lock   = threading.RLock()

        self._connect()
        self._authenticate(username, sha256(password))

    # ── Internal helpers ──────────────────────────────────

    def _connect(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(30)
        self._sock.connect((self.host, self.port))
        self._rfile = self._sock.makefile("rb")
        banner = self._recv_line()
        if "READY" not in banner:
            raise ConnectionError(f"Bad banner: {banner}")

    def _authenticate(self, username: str, pw_hash: str):
        self._send_line(f"AUTH {username} {pw_hash}")
        resp = self._recv_line()
        parts = resp.split()
        if parts[0] != "200":
            raise PermissionError("Wrong username or password")
        self.token = parts[2].strip()

    def _send_line(self, msg: str):
        self._sock.sendall((msg.strip() + "\n").encode("utf-8"))

    def _recv_line(self) -> str:
        line = self._rfile.readline(8192)
        if not line:
            raise ConnectionResetError("Server closed connection")
        return line.decode("utf-8").strip()

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self._rfile.read(n - len(buf))
            if not chunk:
                raise ConnectionResetError("Incomplete data from server")
            buf += chunk
        return buf

    def _recv_json(self) -> list | dict:
        resp = self._recv_line()
        parts = resp.split()
        if parts[0] != "200":
            raise RuntimeError(resp)
        size = int(parts[2])
        return json.loads(self._recv_exact(size))

    # ── Public API ────────────────────────────────────────

    def list_files(self, subpath: str = ".") -> list[dict]:
        with self._lock:
            self._send_line(f"LIST {subpath} {self.token}")
            return self._recv_json()

    def disk_info(self) -> dict:
        with self._lock:
            self._send_line(f"DISKINFO {self.token}")
            return self._recv_json()

    def server_status(self) -> dict:
        with self._lock:
            self._send_line("STATUS")
            return self._recv_json()

    def upload(self, local_path: str, remote_name: str,
               progress_cb=None) -> str:
        """Upload a file. progress_cb(sent_bytes, total_bytes) called during transfer."""
        fsize = os.path.getsize(local_path)
        # Phase 1: send command, wait for READY
        with self._lock:
            self._send_line(f"UPLOAD {remote_name} {fsize} {self.token}")
            resp = self._recv_line()
            if not resp.startswith("200"):
                raise RuntimeError(f"Upload rejected: {resp}")
        # Phase 2: stream data (no lock so UI can still refresh)
        sent = 0
        with open(local_path, "rb") as f:
            while chunk := f.read(CHUNK_SIZE):
                self._sock.sendall(chunk)
                sent += len(chunk)
                if progress_cb:
                    progress_cb(sent, fsize)
        # Phase 3: read confirmation
        with self._lock:
            return self._recv_line()

    def download(self, remote_path: str, local_path: str,
                 progress_cb=None) -> int:
        """Download a file. progress_cb(received, total) called during transfer."""
        with self._lock:
            self._send_line(f"DOWNLOAD {remote_path} {self.token}")
            resp = self._recv_line()
            parts = resp.split()
            if parts[0] != "200":
                raise RuntimeError(f"Download failed: {resp}")
            fsize = int(parts[2])
        received = 0
        with open(local_path, "wb") as f:
            while received < fsize:
                chunk = self._recv_exact(min(CHUNK_SIZE, fsize - received))
                f.write(chunk)
                received += len(chunk)
                if progress_cb:
                    progress_cb(received, fsize)
        return received

    def download_bytes(self, remote_path: str,
                       max_bytes: int = 2 * 1024 * 1024) -> tuple[bytes, int]:
        """Download up to max_bytes for preview. Returns (data, total_size)."""
        with self._lock:
            self._send_line(f"DOWNLOAD {remote_path} {self.token}")
            resp = self._recv_line()
            parts = resp.split()
            if parts[0] != "200":
                raise RuntimeError(resp)
            fsize = int(parts[2])
        to_read = min(fsize, max_bytes)
        data = self._recv_exact(to_read)
        # drain remainder so socket stays in sync
        remaining = fsize - to_read
        drained = 0
        while drained < remaining:
            chunk = self._rfile.read(min(CHUNK_SIZE, remaining - drained))
            if not chunk:
                break
            drained += len(chunk)
        return data, fsize

    def delete(self, remote_path: str) -> str:
        with self._lock:
            self._send_line(f"DELETE {remote_path} {self.token}")
            return self._recv_line()

    def mkdir(self, dir_path: str) -> str:
        with self._lock:
            self._send_line(f"MKDIR {dir_path} {self.token}")
            return self._recv_line()

    def rename(self, old_path: str, new_path: str) -> str:
        with self._lock:
            self._send_line(f"RENAME {old_path} {new_path} {self.token}")
            return self._recv_line()

    def change_password(self, old_pw: str, new_pw: str) -> str:
        old_hash = sha256(old_pw)
        new_hash = sha256(new_pw)
        with self._lock:
            self._send_line(f"CHANGEPW {old_hash} {new_hash} {self.token}")
            return self._recv_line()

    def disconnect(self):
        try:
            with self._lock:
                self._send_line("QUIT")
        except Exception:
            pass
        finally:
            try:
                self._rfile.close()
                self._sock.close()
            except Exception:
                pass

    def search_files(self, query: str) -> list:
        with self._lock:
            self._send_line(f"SEARCH {query} {self.token}")
            return self._recv_json()

    def copy_file(self, src: str, dst: str) -> str:
        with self._lock:
            self._send_line(f"COPY {src} {dst} {self.token}")
            return self._recv_line()

    def create_share_link(self, filename: str, expires_s: int = 3600) -> str:
        with self._lock:
            self._send_line(f"SHARELINK {filename} {expires_s} {self.token}")
            return self._recv_line()

    def get_my_links(self) -> list:
        with self._lock:
            self._send_line(f"MYLINKS {self.token}")
            return self._recv_json()

    def get_versions(self, filename: str) -> list:
        with self._lock:
            self._send_line(f"VERSIONS {filename} {self.token}")
            return self._recv_json()

    def restore_version(self, filename: str, ver_n: int) -> str:
        with self._lock:
            self._send_line(f"RESTORE {filename} {ver_n} {self.token}")
            return self._recv_line()

    def checksum(self, filename: str) -> str:
        with self._lock:
            self._send_line(f"CHECKSUM {filename} {self.token}")
            return self._recv_line()

    def set_role(self, target_user: str, role: str) -> str:
        with self._lock:
            self._send_line(f"SETROLE {target_user} {role} {self.token}")
            return self._recv_line()

    def set_quota(self, target_user: str, mb: int) -> str:
        with self._lock:
            self._send_line(f"SETQUOTA {target_user} {mb} {self.token}")
            return self._recv_line()

    def get_sessions(self) -> list:
        with self._lock:
            self._send_line(f"SESSIONS {self.token}")
            return self._recv_json()

    def get_log(self, lines: int = 50) -> list:
        with self._lock:
            self._send_line(f"GETLOG {lines} {self.token}")
            return self._recv_json()

    def upload_compressed(self, local_path: str, remote_name: str,
                          progress_cb=None) -> str:
        """Upload with gzip compression."""
        import gzip as _gz, os as _os
        with open(local_path, "rb") as f:
            raw = f.read()
        compressed = _gz.compress(raw, compresslevel=6)
        csize = len(compressed)
        with self._lock:
            self._send_line(f"UPLOAD {remote_name} {csize} {self.token} GZIP")
            resp = self._recv_line()
            if not resp.startswith("200"):
                raise RuntimeError(f"Rejected: {resp}")
        sent = 0
        chunk = 65536
        while sent < csize:
            end = min(sent + chunk, csize)
            self._sock.sendall(compressed[sent:end])
            sent = end
            if progress_cb:
                progress_cb(sent, csize)
        with self._lock:
            confirm = self._recv_line()
        return confirm

    # alias (corrected)
    def diskinfo(self) -> dict:
        return self.disk_info()

    def _subscribe_and_listen(self, callback, running_fn):
        """
        Subscribe to server events and call callback(event_dict) for each.
        Runs until running_fn() returns False.
        Uses a SEPARATE socket so main operations are unaffected.
        """
        import socket as _s, json as _j
        sock = _s.socket(_s.AF_INET, _s.SOCK_STREAM)
        sock.settimeout(5)
        sock.connect((self.host, self.port))
        rfile = sock.makefile("rb")
        def rl():
            line = rfile.readline(8192)
            return line.decode("utf-8").strip() if line else ""
        import hashlib as _h
        pw_hash = self._last_pw_hash if hasattr(self, "_last_pw_hash") else ""
        rl()  # banner
        sock.sendall(f"AUTH {self.username} {pw_hash}\n".encode("utf-8"))
        resp = rl()
        if "200" not in resp:
            sock.close(); return
        tok = resp.split()[2] if len(resp.split()) > 2 else ""
        sock.sendall(f"SUBSCRIBE\n".encode("utf-8"))
        rl()  # 200 SUBSCRIBED
        sock.settimeout(2)
        buf = b""
        while running_fn():
            try:
                chunk = sock.recv(4096)
                if not chunk: break
                buf += chunk
                while b"\n" in buf:
                    nl = buf.index(b"\n")
                    line = buf[:nl].decode("utf-8", errors="replace").strip()
                    buf = buf[nl+1:]
                    if line.startswith("EVENT "):
                        try:
                            size = int(line.split()[1])
                            payload = buf[:size].decode("utf-8")
                            buf = buf[size:]
                            event = _j.loads(payload)
                            callback(event)
                        except Exception:
                            pass
            except _s.timeout:
                continue
            except Exception:
                break
        try: sock.sendall(b"QUIT\n"); sock.close()
        except: pass
