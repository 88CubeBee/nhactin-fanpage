"""Chặn token lọt vào repo. Chạy: python scripts/check_secrets.py  (exit 1 nếu thấy).

Dùng ở 3 lớp: git pre-commit hook (scripts/cai_hook_git.bat), chay_test.bat, GitHub Actions trước khi build.
Chỉ dò theo MẪU token, không chứa giá trị thật nào.

Trong repo git: quét đúng những gì SẼ được commit – file đã `git add` (đọc bản trong index, không phải
bản trên đĩa) + file mới chưa bị .gitignore bỏ qua. Không có git: quét cả thư mục.
"""
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows: tránh lỗi in tiếng Việt khi chạy qua pipe/CI

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SKIP_DIRS = {".git", "dist", "build", "release", "__pycache__", ".venv",
             ".claude", ".agentkit", ".agents", "plans"}  # thư mục cục bộ, đã bị .gitignore bỏ qua
SKIP_EXT = {".exe", ".zip", ".png", ".jpg", ".ico", ".pyc"}
PATTERNS = [
    ("Token Facebook", re.compile(r"EAA[A-Za-z0-9]{20,}")),
    ("Token bot Zalo", re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}")),
    ("Token gán cứng", re.compile(
        r"(page_token|zalo_token|access_token)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_:\-]{20,}[\"']", re.I)),
]
FORBIDDEN_FILES = {"config.json"}  # cài đặt thật của app (có token) không bao giờ được commit
# CSDL 2.0 (token nằm trong đó), bản sao lưu/bản hỏng của nó và bản sao cài đặt 1.x
FORBIDDEN_SUFFIXES = (".env", ".db", ".db-wal", ".db-shm", ".v1-backup.json")
FORBIDDEN_PARTS = (".db.broken-", ".bak-v0-", ".db.bak-")  # .db.bak-v<n>-: sao lưu trước khi nâng lược đồ


def is_forbidden(name):
    """True nếu file (đường dẫn hoặc tên) là cài đặt/dữ liệu có bí mật, không bao giờ được nằm trong repo."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return (base in FORBIDDEN_FILES or base.endswith(FORBIDDEN_SUFFIXES)
            or any(part in base for part in FORBIDDEN_PARTS))


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def candidates():
    """[(đường dẫn tương đối, hàm đọc nội dung bytes)]."""
    try:
        staged = set(_git("ls-files", "-z", "--cached").decode("utf-8").split("\0")) - {""}
        new = set(_git("ls-files", "-z", "--others", "--exclude-standard").decode("utf-8").split("\0")) - {""}
    except (OSError, subprocess.CalledProcessError):
        staged, new = None, None
    if staged is not None:
        out = [(p, lambda p=p: _git("show", f":{p}")) for p in sorted(staged)]
        out += [(p, lambda p=p: open(os.path.join(ROOT, p), "rb").read()) for p in sorted(new - staged)]
        return out
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = os.path.join(base, name)
            out.append((os.path.relpath(path, ROOT).replace(os.sep, "/"), lambda path=path: open(path, "rb").read()))
    return out


def scan():
    found = []
    for rel, read in candidates():
        name = rel.rsplit("/", 1)[-1]
        if is_forbidden(name):
            found.append(f"{rel}: file cài đặt/bí mật không được nằm trong repo")
            continue
        if os.path.splitext(name)[1].lower() in SKIP_EXT:
            continue
        try:
            lines = read().decode("utf-8", errors="ignore").splitlines()
        except (OSError, subprocess.CalledProcessError):
            continue
        for no, line in enumerate(lines, 1):
            for label, pat in PATTERNS:
                if pat.search(line):
                    # không in bất kỳ ký tự nào của token: log CI của repo công khai ai cũng đọc được
                    found.append(f"{rel}:{no}: {label}")
    return found


if __name__ == "__main__":
    hits = scan()
    if hits:
        print("CHẶN: phát hiện thứ giống token/bí mật – không commit/build:")
        print("\n".join("  - " + h for h in hits))
        sys.exit(1)
    print("OK: không thấy token/bí mật.")
