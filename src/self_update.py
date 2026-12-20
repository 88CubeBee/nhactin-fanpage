"""Tải và cài bản mới khi người dùng BẤM nút "Tải và cài" (không bao giờ tự chạy).

Các bước (không phụ thuộc giao diện, test được):
1. `download(asset, dest_dir, version)`: tải file zip của bản phát hành về `dest_dir\\.nhactin-update-<bản>.zip.part`.
   Chỉ tải qua https từ github.com và CDN của GitHub (kể cả từng lần chuyển hướng). So KÍCH THƯỚC rồi SHA-256 với số
   GitHub công bố; sai thì xoá file tạm và báo lỗi, không đụng tới exe.
2. `install(zip_path, exe_path)`: chỉ lấy `NhacTinFanpage.exe` (+ `HUONG_DAN.html` nếu có) trong zip, zip có đường
   dẫn lạ (../, ổ đĩa, đường dẫn tuyệt đối) thì bỏ cả zip. Ghi `<exe>.new`, đổi tên exe đang chạy thành
   `<tên>.old.exe` (Windows cho đổi tên file exe đang chạy), đổi `.new` thành tên gốc; lỗi giữa chừng thì đổi ngược.
3. `launch(exe_path)`: chạy bản mới với cờ `--after-update` (tách hẳn khỏi tiến trình này). Bản mới thấy bản cũ giữ
   cổng khoá thì tự thay không hỏi (như `--minimized`) rồi mở giao diện.
4. `cleanup_old(exe_path)`: bản mới khởi động thì xoá `<tên>.old.exe` và file tạm sót lại; lỗi thì để lần sau.

`Installer` chạy các bước trên ở luồng nền, giữ trạng thái (downloading | verifying | installing | restarting |
error) cho `/api/state` và ghi nhật ký từng bước.

Chạy thử bằng exe thật: `apply_test_override` trỏ việc kiểm tra + tải tới một máy chủ thử trên 127.0.0.1, CHỈ khi có
cả NHACTIN_DATA_DIR (thư mục dữ liệu cách ly) và NHACTIN_UPDATE_API. Bản dùng thật luôn chỉ tải từ GitHub.
"""
import hashlib
import http.client
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import update_check

EXE_NAME = "NhacTinFanpage.exe"
HELP_NAME = "HUONG_DAN.html"
PART_PREFIX = ".nhactin-update-"
AFTER_UPDATE_FLAG = "--after-update"
TEST_API_ENV = "NHACTIN_UPDATE_API"

# (scheme, host, port) được phép tải. Chuyển hướng thật của GitHub (kiểm 20/12/2026): github.com →
# release-assets.githubusercontent.com; objects.githubusercontent.com là địa chỉ cũ GitHub còn dùng.
DEFAULT_ORIGINS = frozenset({("https", "github.com", 443), ("https", "objects.githubusercontent.com", 443),
                             ("https", "release-assets.githubusercontent.com", 443)})
ALLOWED_ORIGINS = DEFAULT_ORIGINS
_LOOPBACK = ("127.0.0.1", "localhost")

DOWNLOAD_TIMEOUT = 30          # giây chờ mỗi lần đọc mạng
DOWNLOAD_DEADLINE = 15 * 60    # giây tối đa cho cả lượt tải (mạng nhỏ giọt không giữ trạng thái "đang tải" mãi)
RENAME_TRIES = 6               # phần mềm diệt virus hay giữ file exe vừa ghi 1–2 giây để quét → thử lại đổi tên
RENAME_WAIT = 0.5
CHUNK = 64 * 1024
MAX_REDIRECTS = 5
MAX_EXE_BYTES = 300 * 1024 * 1024
LAUNCH_TIMEOUT = 90            # giây chờ bản mới mở lên (rồi bảo bản này tắt) trước khi báo lỗi
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
BUSY_STATES = ("downloading", "verifying", "installing", "restarting")

TEXTS = {
    "not_frozen": "Chỉ bản exe mới tự tải và cài được. Bản chạy từ mã nguồn: tải tay ở GitHub.",
    "busy": "Đang tải và cài bản mới, chờ chút.",
    "installed": "Đã cài bản mới. Thoát app rồi mở lại file NhacTinFanpage.exe để dùng bản mới.",
    "no_asset": "Bản mới này chưa có file cài tự động. Tải tay ở GitHub.",
    "release_changed": "Danh sách bản mới vừa đổi. Bấm Kiểm tra bản mới rồi thử lại.",
    "no_write": "App đang nằm trong thư mục không ghi được (ví dụ Program Files) nên không tự cài được. Tải tay ở "
                "GitHub rồi chép đè, hoặc chuyển app ra thư mục khác (ví dụ Desktop).",
    "bad_asset": "Thông tin file cài trên GitHub không đầy đủ nên app không tải. Tải tay ở GitHub.",
    "bad_host": "Địa chỉ tải không phải của GitHub nên app không tải. Tải tay ở GitHub.",
    "net": "Không tải được bản mới (mất mạng hoặc GitHub chậm). Thử lại sau, hoặc tải tay ở GitHub.",
    "bad_file": "File tải về không khớp với thông tin GitHub công bố nên app KHÔNG cài. App vẫn giữ bản đang dùng. "
                "Thử lại sau, hoặc tải tay ở GitHub.",
    "disk": "Không ghi được file tải về (ổ đĩa đầy hoặc bị chặn). App vẫn giữ bản đang dùng.",
    "bad_zip": "File cài không đúng dạng nên app không cài. App vẫn giữ bản đang dùng. Tải tay ở GitHub.",
    "swap": "Không thay được file app (có thể phần mềm diệt virus đang chặn). App vẫn giữ bản đang dùng. "
            "Tải tay ở GitHub.",
    "swap_broken": "Không thay được file app và không đổi lại được. Bản cũ đang nằm ở file NhacTinFanpage.old.exe "
                   "cùng thư mục: đổi tên nó lại thành NhacTinFanpage.exe, hoặc tải tay ở GitHub.",
    # launch / no_restart: chỉ dùng SAU KHI đã trả bản cũ về đúng chỗ (rollback_swap thành công)
    "launch": "Bản mới không mở được nên app đã trả lại bản đang dùng (vẫn nhắc tin bình thường). Thử lại sau, "
              "hoặc tải tay ở GitHub.",
    "no_restart": "Bản mới không mở lên được nên app đã trả lại bản đang dùng (vẫn nhắc tin bình thường). Thử lại "
                  "sau, hoặc tải tay ở GitHub.",
    "kept_new": "Đã cài bản mới nhưng bản mới chưa tự mở lên. Hãy thoát hẳn app (icon lá cờ ở khay → Thoát hẳn) rồi "
                "mở lại file NhacTinFanpage.exe.",
    "internal": "Có lỗi không lường trước khi cài. App vẫn giữ bản đang dùng. Tải tay ở GitHub.",
}


class UpdateError(Exception):
    """code: mã máy (khoá của TEXTS); message: câu dễ hiểu cho người dùng; detail: chi tiết kỹ thuật cho nhật ký."""

    def __init__(self, code, detail=None):
        super().__init__(TEXTS.get(code, TEXTS["internal"]))
        self.code = code
        self.message = TEXTS.get(code, TEXTS["internal"])
        self.detail = detail


# ------------------------------------------------------------------ địa chỉ được phép

def _origin(url):
    """URL → (scheme, host, port) hoặc None (có user@, không có host, cổng sai)."""
    try:
        parts = urllib.parse.urlsplit(str(url))
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname or "@" in parts.netloc:
        return None
    scheme = parts.scheme.lower()
    return scheme, parts.hostname.lower(), port or {"https": 443, "http": 80}.get(scheme)


def _allowed(url):
    return _origin(url) in ALLOWED_ORIGINS


class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    """Mỗi lần chuyển hướng phải tới địa chỉ được phép; không thì dừng ngay (không tải từ nơi lạ)."""
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise UpdateError("bad_host", f"chuyển hướng tới {_origin(newurl)}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def apply_test_override(environ=None):
    """Chạy thử exe thật: có NHACTIN_DATA_DIR + NHACTIN_UPDATE_API=http://127.0.0.1:<cổng> thì kiểm tra bản mới và
    tải zip từ máy chủ thử đó. Thiếu một trong hai, hoặc không phải 127.0.0.1 → không đổi gì. Trả gốc mới hoặc None."""
    global ALLOWED_ORIGINS
    environ = os.environ if environ is None else environ
    api = (environ.get(TEST_API_ENV) or "").strip()
    if not api or not environ.get("NHACTIN_DATA_DIR"):
        return None
    origin = _origin(api)
    if origin is None or origin[0] != "http" or origin[1] not in _LOOPBACK:
        return None
    try:
        explicit_port = urllib.parse.urlsplit(api).port
    except ValueError:
        return None
    if not explicit_port:
        return None
    base = f"http://127.0.0.1:{explicit_port}"
    update_check.API_BASE = base
    update_check.DOWNLOAD_PREFIX = base + "/"
    ALLOWED_ORIGINS = DEFAULT_ORIGINS | {("http", "127.0.0.1", explicit_port)}
    return base


# ------------------------------------------------------------------ 1) tải + kiểm tra

def _valid_asset(asset):
    return (isinstance(asset, dict) and isinstance(asset.get("url"), str) and type(asset.get("size")) is int
            and 0 < asset["size"] <= MAX_EXE_BYTES and isinstance(asset.get("sha256"), str)
            and _SHA256_HEX.fullmatch(asset["sha256"]) is not None)


def _remove_quietly(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def download(asset, dest_dir, version, progress=None, timeout=DOWNLOAD_TIMEOUT, deadline=DOWNLOAD_DEADLINE):
    """Tải zip `asset` ({url, size, sha256}) về dest_dir, kiểm kích thước rồi SHA-256. Trả đường dẫn file đã kiểm.

    progress(done_bytes, total_bytes) được gọi trong lúc tải. Quá `deadline` giây cho cả lượt → lỗi mạng.
    Lỗi → UpdateError (file tạm đã xoá).
    """
    if not _valid_asset(asset):
        raise UpdateError("bad_asset", repr(asset)[:200])
    parsed = update_check.parse_version(version)
    if parsed is None:
        raise UpdateError("bad_asset", f"số bản lạ: {version!r}")
    if not _allowed(asset["url"]):
        raise UpdateError("bad_host", f"địa chỉ {_origin(asset['url'])}")
    size, want = asset["size"], asset["sha256"]
    part = os.path.join(dest_dir, f"{PART_PREFIX}{'.'.join(map(str, parsed))}.zip.part")
    opener = urllib.request.build_opener(_GuardedRedirect)
    req = urllib.request.Request(asset["url"], headers={"User-Agent": "NhacTinFanpage-update"})
    digest = hashlib.sha256()
    done = 0
    end = time.monotonic() + deadline
    try:
        with opener.open(req, timeout=timeout) as resp:
            if not _allowed(resp.geturl()):
                raise UpdateError("bad_host", f"tải từ {_origin(resp.geturl())}")
            if getattr(resp, "status", 200) != 200:
                raise UpdateError("net", f"HTTP {resp.status}")
            announced = (resp.headers.get("Content-Length") or "").strip()
            try:
                out = open(part, "wb")
            except OSError as e:
                raise UpdateError("disk", repr(e)) from None
            with out:
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    done += len(chunk)
                    if time.monotonic() > end:
                        raise UpdateError("net", f"tải quá {deadline} giây")
                    if done > size:
                        raise UpdateError("bad_file", f"lớn hơn {size} byte GitHub công bố")
                    digest.update(chunk)
                    try:
                        out.write(chunk)
                    except OSError as e:
                        raise UpdateError("disk", repr(e)) from None
                    if progress:
                        progress(done, size)
        if done < size and announced.isdigit() and int(announced) > done:
            # máy chủ báo gửi N byte nhưng đóng kết nối sớm → đứt mạng giữa chừng, không phải file sai
            raise UpdateError("net", f"kết nối bị ngắt sau {done}/{announced} byte")
        if done != size:
            raise UpdateError("bad_file", f"tải được {done} byte, GitHub công bố {size} byte")
        got = digest.hexdigest()
        if got != want:
            raise UpdateError("bad_file", f"SHA-256 {got} khác {want}")
        return part
    except UpdateError:
        _remove_quietly(part)
        raise
    except urllib.error.HTTPError as e:
        _remove_quietly(part)
        raise UpdateError("net", f"HTTP {e.code}") from None
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        # HTTPException: máy chủ đóng kết nối giữa chừng (IncompleteRead), trả dòng trạng thái lạ…
        _remove_quietly(part)
        raise UpdateError("net", f"{type(e).__name__}: {getattr(e, 'reason', e)}") from None
    except Exception:
        _remove_quietly(part)
        raise


# ------------------------------------------------------------------ 2) cài (thay exe tại chỗ)

def _retry(fn, *args):
    """Đổi tên/xoá file, thử lại RENAME_TRIES lần nếu file đang bị giữ (phần mềm diệt virus, công cụ lập chỉ mục).
    File không tồn tại thì báo ngay, không thử lại."""
    for attempt in range(RENAME_TRIES):
        try:
            return fn(*args)
        except FileNotFoundError:
            raise
        except OSError:
            if attempt == RENAME_TRIES - 1:
                raise
            time.sleep(RENAME_WAIT)
    return None


def _restore_old(old, exe_path):
    """Đưa bản cũ về đúng đường dẫn exe: đổi tên, không được thì chép (đọc file exe đang chạy vẫn được)."""
    try:
        _retry(os.replace, old, exe_path)
    except OSError as e:
        try:
            shutil.copy2(old, exe_path)
        except OSError as e2:
            raise UpdateError("swap_broken", f"đổi lại: {e!r}; chép lại: {e2!r}") from None


def old_path(exe_path):
    """`...\\NhacTinFanpage.exe` → `...\\NhacTinFanpage.old.exe` (nơi giữ tạm bản đang chạy)."""
    stem = exe_path[:-4] if exe_path.lower().endswith(".exe") else exe_path
    return stem + ".old.exe"


def _safe_member(name):
    """Tên trong zip chỉ được là đường dẫn tương đối bình thường (không ../, ổ đĩa, đường dẫn tuyệt đối, ký tự NUL)."""
    norm = name.replace("\\", "/")
    if not norm or norm.startswith("/") or ":" in norm or "\x00" in norm:
        return False
    return all(part not in ("..",) for part in norm.split("/"))


def _pick_members(z):
    """→ (thông tin exe, thông tin hướng dẫn hoặc None). Chỉ nhận file ở gốc zip hoặc trong MỘT thư mục."""
    exes, helps = [], []
    for info in z.infolist():
        if not _safe_member(info.filename):
            raise UpdateError("bad_zip", f"đường dẫn lạ trong zip: {info.filename!r}")
        if info.is_dir():
            continue
        parts = [p for p in info.filename.replace("\\", "/").split("/") if p]
        if len(parts) > 2:
            continue
        if parts[-1] == EXE_NAME:
            exes.append(info)
        elif parts[-1] == HELP_NAME:
            helps.append(info)
    if len(exes) != 1:
        raise UpdateError("bad_zip", f"zip có {len(exes)} file {EXE_NAME}")
    if exes[0].file_size > MAX_EXE_BYTES:
        raise UpdateError("bad_zip", f"{EXE_NAME} quá lớn ({exes[0].file_size} byte)")
    return exes[0], (helps[0] if len(helps) == 1 else None)


def _extract(z, info, dest, check_exe=False):
    """Giải nén một mục ra đúng đường dẫn `dest` (tên do app chọn, không dùng tên trong zip)."""
    with z.open(info) as src, open(dest, "wb") as out:
        head = src.read(2)
        if check_exe and head != b"MZ":
            raise UpdateError("bad_zip", f"{EXE_NAME} không phải chương trình Windows")
        out.write(head)
        shutil.copyfileobj(src, out, CHUNK)


def install(zip_path, exe_path):
    """Thay exe_path bằng exe trong zip; bản đang chạy giữ ở old_path(exe_path). Trả True nếu đã thay cả hướng dẫn.

    Lỗi → UpdateError; exe_path giữ nguyên bản cũ (đã đổi ngược nếu lỗi giữa chừng), file .new đã xoá.
    """
    folder = os.path.dirname(os.path.abspath(exe_path))
    new_exe = exe_path + ".new"
    help_path = os.path.join(folder, HELP_NAME)
    new_help = help_path + ".new"
    try:
        z = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as e:
        raise UpdateError("bad_zip", repr(e)) from None
    try:
        with z:
            exe_info, help_info = _pick_members(z)
            _extract(z, exe_info, new_exe, check_exe=True)
            if help_info is not None:
                _extract(z, help_info, new_help)
    except UpdateError:
        _remove_quietly(new_exe)
        _remove_quietly(new_help)
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, ValueError, NotImplementedError) as e:
        _remove_quietly(new_exe)
        _remove_quietly(new_help)
        raise UpdateError("bad_zip", repr(e)) from None
    except OSError as e:
        _remove_quietly(new_exe)
        _remove_quietly(new_help)
        raise UpdateError("disk", repr(e)) from None

    old = old_path(exe_path)
    _remove_quietly(exe_path + ".failed")  # bản mới hỏng của lần trước (nếu còn)
    try:
        if os.path.exists(old):
            _retry(os.remove, old)         # bản cũ của lần cài trước còn sót
        _retry(os.replace, exe_path, old)  # đổi tên exe đang chạy
    except OSError as e:
        _remove_quietly(new_exe)
        _remove_quietly(new_help)
        raise UpdateError("swap", f"đổi tên bản đang chạy: {e!r}") from None
    try:
        _retry(os.replace, new_exe, exe_path)
    except OSError as e:
        _restore_old(old, exe_path)        # đổi ngược: exe về đúng chỗ cũ (lỗi → swap_broken)
        _remove_quietly(new_exe)
        _remove_quietly(new_help)
        raise UpdateError("swap", f"đặt bản mới: {e!r}") from None
    if help_info is None:
        return False
    try:
        os.replace(new_help, help_path)  # hướng dẫn không quan trọng bằng exe: lỗi thì giữ bản cũ
        return True
    except OSError:
        _remove_quietly(new_help)
        return False


# ------------------------------------------------------------------ 3) mở bản mới, 4) dọn dẹp

def _under(path, root):
    try:
        return os.path.commonpath([os.path.normcase(os.path.abspath(path)),
                                   os.path.normcase(os.path.abspath(root))]) == os.path.normcase(
            os.path.abspath(root))
    except ValueError:  # khác ổ đĩa
        return False


def _child_env():
    """Biến môi trường cho bản mới: bỏ dấu vết thư mục giải nén tạm (_MEI…) của exe đang chạy để bản mới tự giải
    nén của riêng nó (bản cũ tắt sẽ xoá thư mục tạm của mình)."""
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    for key in list(env):
        if key == "_MEIPASS2" or key.startswith("_PYI_"):
            env.pop(key)
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        for key in ("TCL_LIBRARY", "TK_LIBRARY"):
            if key in env and _under(env[key], mei):
                env.pop(key)
        if "PATH" in env:
            env["PATH"] = os.pathsep.join(p for p in env["PATH"].split(os.pathsep) if p and not _under(p, mei))
    return env


def launch(exe_path):
    """Chạy bản mới (cờ --after-update), tách hẳn khỏi tiến trình này, không chờ. Trả Popen. Lỗi → UpdateError."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        return subprocess.Popen([exe_path, AFTER_UPDATE_FLAG], cwd=os.path.dirname(os.path.abspath(exe_path)),
                         env=_child_env(), close_fds=True, creationflags=flags, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError) as e:
        raise UpdateError("launch", repr(e)) from None


def cleanup_old(exe_path):
    """Xoá bản cũ `<tên>.old.exe` và file tạm của lần cài trước. Không bao giờ xoá exe đang chạy.
    Trả các file chưa xoá được (bản cũ còn đang tắt…) để thử lại sau; không ném lỗi."""
    folder = os.path.dirname(os.path.abspath(exe_path))
    me = os.path.normcase(os.path.abspath(exe_path))
    targets = [old_path(exe_path), exe_path + ".new", exe_path + ".failed", os.path.join(folder, HELP_NAME + ".new")]
    try:
        targets += [os.path.join(folder, n) for n in os.listdir(folder)
                    if n.startswith(PART_PREFIX) and n.endswith(".part")]
    except OSError:
        pass
    left = []
    for path in targets:
        if os.path.normcase(os.path.abspath(path)) == me or not os.path.exists(path):
            continue
        try:
            os.remove(path)
        except OSError:
            left.append(path)
    return left


def rollback_swap(exe_path):
    """Đã thay file nhưng bản mới không lên (không chạy được / không thay được bản cũ): trả bản cũ về exe_path để
    tiến trình đang chạy (đọc tiếp mã từ đúng đường dẫn đó) và lối tắt tự mở cùng Windows vẫn dùng được.

    → "restored": bản cũ đã về chỗ, bản mới để ở `<exe>.failed`.
    → "kept_new": không dời được bản mới (đang bị giữ) → để nguyên bản mới ở exe_path (vẫn chạy được).
    UpdateError("swap_broken"): exe_path không còn file nào chạy được.
    """
    old = old_path(exe_path)
    if not os.path.exists(old):
        if os.path.exists(exe_path):
            return "kept_new"
        raise UpdateError("swap_broken", "không còn cả bản mới lẫn bản cũ")
    if os.path.exists(exe_path):
        _remove_quietly(exe_path + ".failed")
        try:
            _retry(os.replace, exe_path, exe_path + ".failed")
        except FileNotFoundError:
            pass                           # vừa bị phần mềm diệt virus xoá: coi như đã dời đi
        except OSError:
            return "kept_new"
    _restore_old(old, exe_path)
    return "restored"


def cleanup_old_with_retry(exe_path, log, tries=20, wait=3.0, sleep=time.sleep):
    """Lúc bản mới khởi động: bản cũ có thể còn đang tắt (file còn bị giữ) → thử lại vài lần, im lặng."""
    had_old = os.path.exists(old_path(exe_path))
    left = cleanup_old(exe_path)
    for _ in range(tries):
        if not left:
            break
        sleep(wait)
        left = cleanup_old(exe_path)
    if left:
        log("Chưa xoá được file bản cũ sau khi cập nhật, lần mở sau app sẽ thử lại.", detail=", ".join(left))
    elif had_old:
        log("Đã xoá file bản cũ còn sót sau khi cập nhật.", detail=old_path(exe_path))


# ------------------------------------------------------------------ điều phối (luồng nền + trạng thái)

class Installer:
    """Một lượt "Tải và cài" tại một thời điểm. start() kiểm tra điều kiện rồi chạy các bước ở luồng nền;
    status() trả trạng thái cho /api/state (None = chưa bấm)."""

    def __init__(self, log, frozen=None, exe_path=None, download=download, install=install, launch=launch,
                 rollback=None, spawn=None, launch_timeout=LAUNCH_TIMEOUT, sleep=time.sleep, banners=None):
        self.log = log
        self.rollback = rollback or rollback_swap
        self.banners = banners if banners is not None else []   # lỗi nặng: hiện mãi ở Tổng quan (Services.banners)
        self.frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
        self.exe_path = exe_path or sys.executable
        self.download, self.install, self.launch = download, install, launch
        self.spawn = spawn or (lambda fn: threading.Thread(target=fn, name="self-update", daemon=True).start())
        self.launch_timeout = launch_timeout
        self.sleep = sleep
        self._lock = threading.Lock()
        self._state = None
        self._installed = False   # file đã thay: không cài chồng lần nữa trong tiến trình này

    @property
    def supported(self):
        return self.frozen

    def status(self):
        with self._lock:
            return dict(self._state) if self._state else None

    def _set(self, **changes):
        with self._lock:
            self._state.update(changes)

    def _check_writable(self, folder):
        try:
            with tempfile.TemporaryFile(dir=folder, prefix=PART_PREFIX):
                pass
        except OSError as e:
            raise UpdateError("no_write", f"{folder}: {e!r}") from None

    def start(self, releases, version):
        """releases: các bản mới hơn (mới → cũ); version: bản người dùng vừa xác nhận. Lỗi → UpdateError."""
        with self._lock:
            if not self.frozen:
                raise UpdateError("not_frozen")
            if self._state and self._state["state"] in BUSY_STATES:
                raise UpdateError("busy")
            if self._installed:
                raise UpdateError("installed")
            rel = releases[0] if releases else None
            if not isinstance(rel, dict):
                raise UpdateError("no_asset")
            if rel.get("version") != version:
                raise UpdateError("release_changed", f"bấm {version}, mới nhất {rel.get('version')}")
            if not rel.get("asset"):
                raise UpdateError("no_asset")
            self._check_writable(os.path.dirname(os.path.abspath(self.exe_path)))
            self._state = {"state": "downloading", "version": version, "percent": 0, "code": None, "error": None,
                           "manual_url": rel.get("url") or update_check.RELEASES_URL}
        self.spawn(lambda: self._run(rel))

    def _progress(self, done, total):
        percent = min(100, int(done * 100 / total)) if total else 0
        self._set(percent=percent, state="verifying" if done >= total else "downloading")

    def _run(self, rel):
        version, asset = rel["version"], rel["asset"]
        folder = os.path.dirname(os.path.abspath(self.exe_path))
        swapped = False
        try:
            self.log(f"Tải bản mới {version}: bắt đầu tải ({asset['size'] / 1048576:.1f} MB).", detail=asset["url"])
            zip_path = self.download(asset, folder, version, progress=self._progress)
            self.log(f"Đã tải và kiểm tra bản {version} (đúng kích thước và SHA-256 GitHub công bố).")
            self._set(state="installing", percent=100)
            try:
                self.install(zip_path, self.exe_path)
            finally:
                _remove_quietly(zip_path)
            swapped = True
            self.log(f"Đã thay file app bằng bản {version} (bản đang chạy giữ tạm ở "
                     f"{os.path.basename(old_path(self.exe_path))}).", detail=self.exe_path)
            self._set(state="restarting")
            self.log(f"Mở bản {version}; bản đang chạy sẽ tự tắt khi bản mới lên.")
            proc = self.launch(self.exe_path)
            waited = self._wait_for_takeover(proc)
            # Vẫn còn ở đây = bản mới không thay được bản này (thành công thì bản này đã bị tắt).
            self._stop(proc)
            raise UpdateError("no_restart", f"bản mới không thay bản này sau {waited:.0f} giây"
                                            f"{'' if proc is None or proc.poll() is None else f', mã thoát {proc.poll()}'}")
        except UpdateError as e:
            if swapped:
                e = self._undo(version, e)
            self._fail(version, e.code, e.message, e.detail)
        except Exception as e:  # noqa: BLE001 – lỗi lạ: báo câu dễ hiểu, chi tiết vào nhật ký
            err = UpdateError("internal", f"{type(e).__name__}: {e}")
            if swapped:
                err = self._undo(version, err)
            self._fail(version, err.code, err.message, err.detail)
        finally:
            st = self.status()
            if st and st["state"] in BUSY_STATES:   # luồng bị dừng bất thường: không để giao diện chờ mãi
                self._set(state="error", code="internal", error=TEXTS["internal"])

    def _wait_for_takeover(self, proc, step=0.5):
        """Chờ bản mới bảo bản này tắt (tối đa launch_timeout giây). Bản mới thoát trước đó (lỗi lúc mở, không thay
        được) thì thôi chờ ngay: trong lúc chờ, exe ở đúng đường dẫn là bản mới nên bản này không nạp thêm mã được."""
        waited = 0.0
        while waited < self.launch_timeout:
            if proc is not None and proc.poll() is not None:
                break
            self.sleep(step)
            waited += step
        return waited

    @staticmethod
    def _stop(proc):
        """Bản mới mở chậm/kẹt: dừng nó trước khi trả bản cũ về chỗ (tránh nó lên sau và chạy từ file .failed)."""
        try:
            if proc is not None and proc.poll() is None:
                proc.kill()
        except (OSError, AttributeError):
            pass

    def _undo(self, version, err):
        """Sau khi đã thay file mà bản mới không lên: trả bản cũ về chỗ. Trả lỗi cuối cùng để hiện cho người dùng.

        Tiến trình này đọc mã Python (import lần đầu) từ đúng đường dẫn exe, nên để bản mới ở đó là bản này có thể
        lỗi bất cứ lúc nào; trả bản cũ về thì bản này chạy tiếp bình thường và lối tắt tự mở vẫn đúng."""
        try:
            result = self.rollback(self.exe_path)
        except UpdateError as e:
            self.banners.append(TEXTS["swap_broken"])
            self.log("Không trả lại được bản đang dùng sau khi cài lỗi.", detail=e.detail, level="error")
            return UpdateError("swap_broken", f"{err.code}: {err.detail}; {e.detail}")
        if result == "kept_new":
            self._installed = True
            self.banners.append(TEXTS["kept_new"])
            self.log(f"Bản {version} đã cài nhưng chưa tự mở lên; cần thoát hẳn app rồi mở lại.", level="warn")
            return UpdateError("kept_new", f"{err.code}: {err.detail}")
        self._installed = False
        self.log(f"Bản {version} không mở lên: đã trả lại bản đang dùng.", detail=f"{err.code}: {err.detail}",
                 level="warn")
        return err

    def _fail(self, version, code, message, detail):
        self._set(state="error", code=code, error=message)
        self.log(f"Tải và cài bản {version} chưa xong: {message}", detail=detail, level="warn")
