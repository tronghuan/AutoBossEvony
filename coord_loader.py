"""
coord_loader.py
================
Nạp danh sách tọa độ boss cho bot.

Mặc định bot dùng config.COORDINATES_LIST (cập nhật tự động bằng
fetch_bosses_chrome.py), không đọc bosses.txt nữa.
Vẫn có thể đọc từ file text bằng load_coordinates("đường_dẫn_file").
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
    Lấy danh sách tọa độ boss.

    Mặc định (input_file=None): dùng config.COORDINATES_LIST
    (được fetch_bosses_chrome.py cập nhật), KHÔNG đọc bosses.txt.

    Args:
        input_file: Nếu truyền đường dẫn file text -> đọc & parse từ file đó.

    Returns:
        list[(x, y)] danh sách tọa độ. Nếu đọc file thất bại, trả về
        config.COORDINATES_LIST (fallback).
    """
    if input_file is None:
        logger.info(
            f"Đã nạp {len(config.COORDINATES_LIST)} tọa độ boss từ "
            "config.COORDINATES_LIST"
        )
        return list(config.COORDINATES_LIST)

    path = input_file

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
