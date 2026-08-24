"""
coord_loader.py
================
Đọc danh sách tọa độ boss từ file text (mặc định bosses.txt) mỗi lần chạy.

Người dùng chỉ cần paste danh sách boss (copy từ game) vào file bosses.txt,
bot sẽ tự động nạp & chuyển thành danh sách (x, y) để săn lần lượt.
Nếu không tìm thấy file hoặc parse không ra, sẽ fallback về config.COORDINATES_LIST.
"""

import os
import re
import logging

import config

logger = logging.getLogger(__name__)

DEFAULT_INPUT_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "bosses.txt"
)


def parse_coordinates(text):
    """
    Trích xuất danh sách (x, y) từ text danh sách boss.

    Hỗ trợ các định dạng:
      - "(xy: 679 727) 47km"
      - "(xy: 679,727) 47km"
      - "(679, 727)"
    """
    results = []

    # Pattern chính: xy: X Y  (kèm km đi sau)
    pattern = re.compile(r"xy:\s*(\d+)\s*[ ,]+\s*(\d+)", re.IGNORECASE)

    if pattern.search(text):
        for m in pattern.finditer(text):
            x, y = int(m.group(1)), int(m.group(2))
            results.append((x, y))
    else:
        # Fallback: (X, Y)
        pattern_commas = re.compile(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)")
        for m in pattern_commas.finditer(text):
            x, y = int(m.group(1)), int(m.group(2))
            results.append((x, y))

    return results


def load_coordinates(input_file=None):
    """
    Đọc & parse tọa độ boss từ file text.

    Args:
        input_file: Đường dẫn file text (mặc định bosses.txt cạnh script này).

    Returns:
        list[(x, y)] danh sách tọa độ. Nếu không đọc được, trả về
        config.COORDINATES_LIST (fallback).
    """
    path = input_file or DEFAULT_INPUT_FILE

    try:
        text = None
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    text = f.read()
                break
            except (UnicodeDecodeError, FileNotFoundError):
                continue

        if text is None:
            raise FileNotFoundError(path)

        coords = parse_coordinates(text)

        if coords:
            logger.info(
                f"Đã đọc {len(coords)} tọa độ boss từ file: {path}"
            )
            return coords

        logger.warning(
            f"File {path} tồn tại nhưng không tìm thấy tọa độ hợp lệ. "
            "Dùng fallback COORDINATES_LIST trong config."
        )
        return config.COORDINATES_LIST

    except FileNotFoundError:
        logger.warning(
            f"Không tìm thấy file tọa độ: {path}. "
            "Dùng fallback COORDINATES_LIST trong config."
        )
        return config.COORDINATES_LIST
