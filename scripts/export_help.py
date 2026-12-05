"""Xuất trang Hướng dẫn (cùng nội dung nút Hướng dẫn trong app) ra file HTML để để cạnh exe.

Dùng: python scripts/export_help.py <đường-dẫn-ra>   (mặc định: HUONG_DAN.html)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import core  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows: tránh lỗi in tiếng Việt khi chạy qua pipe/CI

out = sys.argv[1] if len(sys.argv) > 1 else "HUONG_DAN.html"
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(core.HELP_HTML)
print(f"Đã xuất hướng dẫn: {out}")
