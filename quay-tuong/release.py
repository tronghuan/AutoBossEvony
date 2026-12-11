"""
release.py
==========
Gọi bởi build.bat sau khi PyInstaller xong:
  - nén dist\\QuayTuong\\{QuayTuong.exe, _internal} thành dist\\QuayTuong-<phiên bản>.zip
    (KHÔNG kèm settings.json / state.json / log / my_templates của bạn)
  - tính SHA-256 + kích thước, ghi dist\\QuayTuong-<phiên bản>.update.json:
    đoạn "update" để dán vào server\\remote_config.json (rồi ký lại) - app sẽ tự cập nhật.

    python release.py [--repo user/ten-repo]
"""

import hashlib
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from endpoints import APP_VERSION  # noqa: E402

DIST = os.path.join(HERE, "dist")
APP = os.path.join(DIST, "QuayTuong")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    repo = sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv else "tronghuan/quaytuong"
    name = f"QuayTuong-{APP_VERSION}.zip"
    out = os.path.join(DIST, name)
    if not os.path.isfile(os.path.join(APP, "QuayTuong.exe")):
        sys.exit("Chưa có dist\\QuayTuong\\QuayTuong.exe - hãy build trước.")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(os.path.join(APP, "QuayTuong.exe"), "QuayTuong.exe")
        for root, _, files in os.walk(os.path.join(APP, "_internal")):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, APP).replace(os.sep, "/"))
    sha = hashlib.sha256()
    with open(out, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            sha.update(chunk)
    size = os.path.getsize(out)
    tag = f"v{APP_VERSION}"
    update = {
        "latest_version": APP_VERSION,
        "min_version": "",
        "download_url": f"https://github.com/{repo}/releases/tag/{tag}",
        "guide_url": f"https://github.com/{repo}/blob/main/huong_dan_cap_nhat.md",
        "package_url": f"https://github.com/{repo}/releases/download/{tag}/{name}",
        "package_sha256": sha.hexdigest(),
        "package_size": size,
        "notes": {"vi": "Ghi chú bản mới...", "en": "Release notes..."},
    }
    info = os.path.join(DIST, f"QuayTuong-{APP_VERSION}.update.json")
    with open(info, "w", encoding="utf-8") as f:
        json.dump({"update": update}, f, ensure_ascii=False, indent=2)
    print(f"Gói:        {out}  ({size / 2 ** 20:.1f} MB)")
    print(f"SHA-256:    {sha.hexdigest()}")
    print(f"Đoạn cấu hình cập nhật: {info}")


if __name__ == "__main__":
    main()
