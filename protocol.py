"""
protocol.py — Shared TCP client for the file server.
Used by both PyQt6 and Flet desktop clients.
Thread-safe. Pure Python stdlib, no external deps.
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
    One instance per login session.
    """

    def __init__(self, host: str, port: int, username: str, password: str):
        self.host     = host
        self.port     = port
        self.username = username
        self.token    = None
        self._sock    = None
        self._rfile   = None
        self._lock    = threading.RLock()

        self._connect()
        self._authenticate(username, sha256(password))

    # ── Internal ────────────────────────────────

    def _connect(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(30)
        self._sock.connect((self.host, self.port))
        self._rfile = self._sock.makefile("rb")
        banner = self._recv_line()
        if "READY" not in banner:
            raise ConnectionError(f"Unexpected banner: {banner}")

    def _authenticate(self, username: str, pw_hash: str):
        self._send_line(f"AUTH {username} {pw_hash}")
        resp = self._recv_line()
        parts = resp.split()
        if parts[0] != "200":
            raise PermissionError("Wrong username or password.")
        self.token = parts[2].strip()

    def _send_line(self, msg: str):
        self._sock.sendall((msg.strip() + "\n").encode("utf-8"))

    def _recv_line(self) -> str:
        line = self._rfile.readline(8192)
        if not line:
            raise ConnectionResetError("Server closed connection.")
        return line.decode("utf-8").strip()

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self._rfile.read(n - len(buf))
            if not chunk:
                raise ConnectionResetError("Incomplete data from server.")
            buf += chunk
        return buf

    def _recv_json(self) -> list | dict:
        resp = self._recv_line()
        parts = resp.split()
        if parts[0] != "200":
            raise RuntimeError(resp)
        size = int(parts[2])
        data = self._recv_exact(size)
        return json.loads(data)

    # ── Public API ──────────────────────────────

    def list_files(self, subpath: str = ".") -> list[dict]:
        with self._lock:
            self._send_line(f"LIST {subpath} {self.token}")
            return self._recv_json()

    def diskinfo(self) -> dict:
        with self._lock:
            self._send_line(f"DISKINFO {self.token}")
            return self._recv_json()

    def server_status(self) -> dict:
        with self._lock:
            self._send_line("STATUS")
            return self._recv_json()

    def upload(self, local_path: str, remote_name: str,
               progress_cb=None) -> str:
        """Upload a file. progress_cb(sent_bytes, total_bytes)."""
        fsize = os.path.getsize(local_path)
        with self._lock:
            self._send_line(f"UPLOAD {remote_name} {fsize} {self.token}")
            resp = self._recv_line()
            if not resp.startswith("200"):
                raise RuntimeError(f"Upload rejected: {resp}")
        sent = 0
        with open(local_path, "rb") as f:
            while chunk := f.read(CHUNK_SIZE):
                self._sock.sendall(chunk)
                sent += len(chunk)
                if progress_cb:
                    progress_cb(sent, fsize)
        with self._lock:
            confirm = self._recv_line()
        return confirm

    def download(self, remote_name: str, local_path: str,
                 progress_cb=None) -> int:
        """Download a file. progress_cb(received_bytes, total_bytes)."""
        with self._lock:
            self._send_line(f"DOWNLOAD {remote_name} {self.token}")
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

    def download_bytes(self, remote_name: str,
                       max_bytes: int = 2 * 1024 * 1024) -> tuple[bytes, int]:
        """Download up to max_bytes for preview. Returns (data, total_size)."""
        with self._lock:
            self._send_line(f"DOWNLOAD {remote_name} {self.token}")
            resp = self._recv_line()
            parts = resp.split()
            if parts[0] != "200":
                raise RuntimeError(resp)
            fsize = int(parts[2])
        to_read = min(fsize, max_bytes)
        data    = self._recv_exact(to_read)
        # drain remainder so socket stays clean
        remaining = fsize - to_read
        drained   = 0
        while drained < remaining:
            chunk = self._rfile.read(min(CHUNK_SIZE, remaining - drained))
            if not chunk:
                break
            drained += len(chunk)
        return data, fsize

    def delete(self, name: str) -> str:
        with self._lock:
            self._send_line(f"DELETE {name} {self.token}")
            return self._recv_line()

    def mkdir(self, name: str) -> str:
        with self._lock:
            self._send_line(f"MKDIR {name} {self.token}")
            return self._recv_line()

    def rename(self, old: str, new: str) -> str:
        with self._lock:
            self._send_line(f"RENAME {old} {new} {self.token}")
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


# ── Helpers ─────────────────────────────────────

def fmt_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def fmt_speed(bps: float) -> str:
    return fmt_size(int(bps)) + "/s"


FILE_ICONS = {
    "dir":   "📁",
    ".py":   "🐍", ".js": "📜", ".ts": "📜", ".jsx": "📜", ".tsx": "📜",
    ".html": "🌐", ".css": "🎨",
    ".jpg":  "🖼", ".jpeg": "🖼", ".png": "🖼", ".gif": "🖼",
    ".bmp":  "🖼", ".webp": "🖼", ".svg": "🖼",
    ".mp4":  "🎬", ".avi": "🎬", ".mkv": "🎬",
    ".mp3":  "🎵", ".wav": "🎵", ".flac": "🎵",
    ".pdf":  "📕", ".doc": "📄", ".docx": "📄",
    ".txt":  "📄", ".md": "📄", ".log": "📄",
    ".csv":  "📊", ".xlsx": "📊", ".xls": "📊",
    ".zip":  "📦", ".tar": "📦", ".gz": "📦", ".rar": "📦",
    ".exe":  "⚙",  ".sh": "⚙",  ".bat": "⚙",
    ".json": "📋", ".xml": "📋", ".yaml": "📋", ".yml": "📋",
    ".sql":  "🗄", ".db": "🗄",
}

TEXT_EXTS  = {".txt",".py",".js",".ts",".jsx",".tsx",".html",".css",".md",
              ".json",".xml",".csv",".log",".sh",".bat",".ini",".cfg",
              ".yaml",".yml",".sql",".java",".c",".cpp",".h",".cs",".go",
              ".rs",".rb",".php",".toml",".env",".gitignore"}
IMAGE_EXTS = {".jpg",".jpeg",".png",".gif",".bmp",".webp"}


def get_icon(name: str, ftype: str) -> str:
    if ftype == "dir":
        return FILE_ICONS["dir"]
    return FILE_ICONS.get(Path(name).suffix.lower(), "📄")


def is_text(name: str)  -> bool:
    return Path(name).suffix.lower() in TEXT_EXTS

def is_image(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTS
