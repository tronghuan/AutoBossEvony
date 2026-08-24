"""
parse_coords.py
================
Công cụ phân tích danh sách boss (text) thành COORDINATES_LIST cho config.py.

Cách dùng:
    1. Dán nội dung danh sách boss (copy từ game) vào file text, ví dụ bosses.txt
    2. Chạy:
         uv run python parse_coords.py bosses.txt

    Ngoài ra bạn cũng có thể dán trực tiếp chuỗi khi chạy:
         uv run python parse_coords.py

Script sẽ:
    - Quét toàn bộ nội dung tìm cặp tọa độ (xy: X Y) hoặc (X, Y).
    - Xuất ra danh sách COORDINATES_LIST sẵn sàng dán vào config.py.

Các tùy chọn:
    --sort=<key>   Sắp xếp tọa độ: 'distance' (theo km, mặc định), 'none'
                   (giữ nguyên thứ tự), 'x', 'y'
"""

import sys
import re
import argparse

# Ép UTF-8 để in đúng tiếng Việt
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def parse_coordinates(text):
    """
    Trích xuất danh sách (x, y, distance) từ text.

    Hỗ trợ nhiều định dạng:
      - "(xy: 679 727) 47km"
      - "(xy: 679,727) 47km"
      - "(679, 727)"
      - "679,727"  (dòng đơn giản)
    """
    results = []

    # Pattern chính theo định dạng game: (xy: X Y) ... <distance>km
    pattern = re.compile(
        r"xy:\s*(\d+)\s*[ ,]+\s*(\d+)", re.IGNORECASE
    )

    # Fallback 1: (X, Y)
    pattern_commas = re.compile(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)")

    fallback = pattern.search(text)

    if fallback:
        # Dùng pattern xy: X Y, và tìm km distance đi kèm
        for m in pattern.finditer(text):
            x, y = int(m.group(1)), int(m.group(2))
            # Tìm khoảng cách km ngay sau (trong vòng 20 ký tự)
            km_match = re.search(r"(\d+)km", text[m.end():m.end() + 30])
            dist = int(km_match.group(1)) if km_match else 0
            results.append((x, y, dist))
    else:
        # Fallback dùng (X, Y)
        for m in pattern_commas.finditer(text):
            x, y = int(m.group(1)), int(m.group(2))
            results.append((x, y, 0))

    return results


def format_output(points, sort_key="distance"):
    """Định dạng danh sách COORDINATES_LIST theo key sắp xếp."""
    # points: list of (x, y, dist)
    if sort_key == "distance":
        points = sorted(points, key=lambda p: p[2])
    elif sort_key == "x":
        points = sorted(points, key=lambda p: p[0])
    elif sort_key == "y":
        points = sorted(points, key=lambda p: p[1])
    # 'none' -> giữ nguyên thứ tự xuất hiện

    lines = ["COORDINATES_LIST = ["]
    for x, y, _ in points:
        lines.append(f"    ({x}, {y}),")
    lines.append("]")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Phân tích danh sách boss thành COORDINATES_LIST"
    )
    parser.add_argument("input_file", nargs="?", default=None,
                        help="Đường dẫn file text chứa danh sách boss")
    parser.add_argument("--sort", default="distance",
                        choices=["distance", "x", "y", "none"],
                        help="Cách sắp xếp tọa độ")
    args = parser.parse_args()

    # Đọc input
    if args.input_file:
        try:
            with open(args.input_file, "r", encoding="utf-8") as f:
                text = f.read()
        except (FileNotFoundError, UnicodeDecodeError):
            try:
                with open(args.input_file, "r", encoding="cp1252") as f:
                    text = f.read()
            except FileNotFoundError:
                print(f"❌ Không tìm thấy file: {args.input_file}")
                sys.exit(1)
    else:
        print("Dán nội dung danh sách boss vào đây rồi nhấn Ctrl+Z (Windows) + Enter, hoặc Ctrl+D:")
        text = sys.stdin.read()

    points = parse_coordinates(text)

    if not points:
        print("❌ Không tìm thấy tọa độ nào trong nội dung.")
        print("   Đảm bảo nội dung có dạng (xy: X Y) hoặc (X, Y).")
        sys.exit(1)

    total = len(points)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    print(f"✅ Tìm thấy {total} tọa độ boss.")
    print(f"   Phạm vi X: {min(xs)} - {max(xs)}")
    print(f"   Phạm vi Y: {min(ys)} - {max(ys)}")
    print("\n" + "=" * 45)
    print(f"COORDINATES_LIST (sắp xếp theo {args.sort}):")
    print("=" * 45)
    print(format_output(points, args.sort))

    # Lưu ra file phụ để dễ copy
    with open("coordinates_output.py", "w", encoding="utf-8") as f:
        f.write(format_output(points, args.sort))
    print("\n(Đã lưu vào coordinates_output.py để dễ copy)")


if __name__ == "__main__":
    main()
