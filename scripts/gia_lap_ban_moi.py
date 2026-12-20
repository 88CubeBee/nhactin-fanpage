"""Máy chủ GitHub GIẢ trên 127.0.0.1 để xem trước luồng "có bản mới" mà không cần phát hành thật.

Chỉ dành cho người phát triển (dùng qua scripts\\xem_truoc_ban_moi.bat). App chỉ nghe máy chủ này khi có cả
NHACTIN_DATA_DIR và NHACTIN_UPDATE_API=http://127.0.0.1:<cổng>; bản dùng thật luôn hỏi GitHub.

Giả 3 bản: <bản mới> (ghi chú lấy từ mục [Unreleased] của CHANGELOG.md, có file zip để thử nút "Tải và cài"),
một bản giữa (ghi chú mẫu, không có zip) và bản đang chạy. Zip chứa --new-exe (mặc định: chính exe đang chạy).
"""
import argparse
import hashlib
import http.server
import io
import json
import pathlib
import re
import shutil
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "88CubeBee/nhactin-fanpage"

MIDDLE_NOTES = """### Thay đổi

Bản giả để xem khung liệt kê nhiều bản mới hơn.

- **Ví dụ một thay đổi nhỏ.** Dòng này chỉ có ở máy chủ giả.
- Gạch đầu dòng không in đậm thì app lấy khoảng 120 ký tự đầu làm tiêu đề, như dòng này.
"""


def unreleased_notes():
    """Mục [Unreleased] của CHANGELOG.md, thêm "### Thay đổi" ở đầu giống release.yml."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(r"^## \[Unreleased\]\s*\n(.*?)(?=^## \[)", text, re.S | re.M)
    body = m.group(1).strip() if m else "- **Chưa có ghi chú.** Mục [Unreleased] trống."
    return "### Thay đổi\n\n" + body + "\n"


def make_zip(exe_path, version):
    """Zip giống release.yml: NhacTinFanpage/NhacTinFanpage.exe (+ HUONG_DAN.html nếu nằm cạnh exe)."""
    exe = pathlib.Path(exe_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, "NhacTinFanpage/NhacTinFanpage.exe")
        guide = exe.with_name("HUONG_DAN.html")
        if guide.exists():
            z.write(guide, "NhacTinFanpage/HUONG_DAN.html")
    data = buf.getvalue()
    return f"NhacTinFanpage-v{version}-windows.zip", data


def release(version, body, base, asset=None):
    item = {"tag_name": f"v{version}", "draft": False, "prerelease": False, "body": body,
            "html_url": f"https://github.com/{REPO}/releases/tag/v{version}", "assets": []}
    if asset:
        name, data = asset
        item["assets"].append({"name": name, "size": len(data),
                               "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                               "browser_download_url": f"{base}/dl/{name}"})
    return item


def prepare_src(dest, version):
    """Chép src\\ sang dest rồi đổi APP_VERSION thành `version` (để build exe giả; không sửa src\\ thật)."""
    dest = pathlib.Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(ROOT / "src", dest, ignore=shutil.ignore_patterns("__pycache__"))
    core = dest / "core.py"
    text, n = re.subn(r'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"', core.read_text(encoding="utf-8"),
                      count=1, flags=re.M)
    if n != 1:
        raise SystemExit("Không thấy APP_VERSION trong core.py")
    core.write_text(text, encoding="utf-8")
    print(f"Đã chép src sang {dest}, APP_VERSION = {version}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=47950)
    ap.add_argument("--current", default="2.2.0", help="bản app đang chạy")
    ap.add_argument("--new", default="2.3.0", help="số bản mới giả")
    ap.add_argument("--middle", default="2.2.5", help="bản giữa giả; '' để bỏ")
    ap.add_argument("--new-exe", help="exe đóng vào zip của bản mới (nên là exe build với số bản --new)")
    ap.add_argument("--prepare-src", metavar="DIR", help="chỉ chép src sang DIR với số bản --new rồi thoát")
    args = ap.parse_args()
    if args.prepare_src:
        return prepare_src(args.prepare_src, args.new)

    base = f"http://127.0.0.1:{args.port}"
    asset = make_zip(args.new_exe, args.new) if args.new_exe else None
    releases = [release(args.new, unreleased_notes(), base, asset)]
    if args.middle:
        releases.append(release(args.middle, MIDDLE_NOTES, base))
    releases.append(release(args.current, "### Thay đổi\n\n- **Bản đang dùng.**\n", base))
    files = {f"/dl/{asset[0]}": asset[1]} if asset else {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == f"/repos/{REPO}/releases":
                self._send(200, json.dumps(releases).encode("utf-8"), "application/json")
            elif path in files:
                self._send(200, files[path], "application/zip")
            else:
                self._send(404, b"not found", "text/plain")

        def _send(self, code, data, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Máy chủ GitHub giả: {base}  (bản mới {args.new}"
          f"{', zip ' + str(len(asset[1])) + ' byte' if asset else ', không có zip'})")
    print("Đóng cửa sổ này để tắt.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
