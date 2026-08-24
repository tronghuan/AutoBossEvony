"""
debug_find_attack.py
====================
Công cụ TEST tìm nút "Tấn công" trên màn hình game Evony.

Cách dùng:
    1. Bật game Evony về màn hình CÓ hiển thị menu boss + nút "Tấn công"
       (click vào boss để menu radial hiện ra, nút Tấn công đang hiển thị).
    2. Chạy trong terminal:
           uv run python debug_find_attack.py
    3. Script sẽ:
       - Dùng các template trong thư mục /templates (*.png) để quét màn hình.
       - Thử nhiều mức confidence (ngưỡng khớp) khác nhau.
       - In ra: template nào tìm thấy, tọa độ, confidence.
       - Lưu ảnh màn hình có ĐÁNH DẤU (dấu X đỏ) ở vị trí tìm thấy vào
           find_result.png   (dễ mở lên xem đúng chưa)
       - Lưu chính màn hình gốc vào     screenshot_debug.png

Các tùy chọn dòng lệnh:
    --template <path>      Chỉ test 1 file template cụ thể (mặc định mọi file .png)
    --conf <0.5-0.95>      Chỉ thử 1 mức confidence duy nhất (mặc định: quét nhiều)
    --region               Giới hạn tìm trong vùng cửa sổ game (theo PID), như bot.
                           Nếu không đưa flag này, quét TOÀN màn hình.
    --nocrop-search        (mặc định) với flag này sẽ tìm luôn trên ảnh gốc,
                           không rescale.

Kết quả giúp trả lời:
    - Template nào khớp với nút Tấn công trên màn hình?
    - Với confidence bao nhiêu thì tìm thấy ổn định?
    - Vị trí (x, y) màn hình cần click là bao nhiêu?
"""

import sys
import os
import glob
import argparse
import logging

import cv2
import numpy as np
import pyautogui
from PIL import Image, ImageDraw

import config
import window_locator

# Ép stdout/stderr dùng UTF-8 để in đúng tiếng Việt trên console Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

DEFAULT_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

# Các mức confidence mặc định muốn thử (từ thấp đến cao)
DEFAULT_CONFIDENCES = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]


def get_game_region():
    """
    Lấy vùng cửa sổ game dựa trên GAME_PID trong config.py.

    Returns:
        (left, top, width, height) tọa độ MÀN HÌNH của window game,
        hoặc None nếu không tìm thấy (→ quét toàn màn hình).
    """
    pid = getattr(config, "GAME_PID", 0)
    if not pid:
        return None

    gw = window_locator.find_window_by_pid(pid)
    if gw is None:
        log.warning(f"Không tìm thấy cửa sổ game PID={pid}. Quét toàn màn hình.")
        return None

    # Bỏ qua thanh tiêu đề ~30px, giống bot (offset_y = top + 30)
    return (gw.left, gw.top + 30, gw.width, gw.height - 30)


def find_template_on_screen(template_path, region=None, confidence=0.85):
    """
    Template matching giống hệt image_processor.find_image_on_screen,
    nhưng trả về thêm cả điểm tương đồng (score) để debug.
    """
    template = cv2.imread(template_path)
    if template is None:
        return (None, 0.0)

    # Chụp màn hình vùng giới hạn
    if region:
        screen = pyautogui.screenshot(region=region)
        off_x, off_y = region[0], region[1]
    else:
        screen = pyautogui.screenshot()
        off_x, off_y = 0, 0

    screen_bgr = cv2.cvtColor(np.array(screen), cv2.COLOR_RGB2BGR)
    screen_gray = cv2.cvtColor(screen_bgr, cv2.COLOR_BGR2GRAY)
    template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)

    # Nếu template lớn hơn vùng màn hình thì không match được
    if template_gray.shape[0] > screen_gray.shape[0] or \
       template_gray.shape[1] > screen_gray.shape[1]:
        return (None, 0.0)

    res = cv2.matchTemplate(screen_gray, template_gray, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)

    if max_val >= confidence:
        h, w = template_gray.shape
        cx = max_loc[0] + w // 2 + off_x
        cy = max_loc[1] + h // 2 + off_y
        return ((cx, cy), max_val)
    return (None, max_val)


def run_single_test(template_path, region, confidences):
    """Test 1 template với danh sách các mức confidence."""
    name = os.path.basename(template_path)
    log.info(f"  ── Template: {name} ──")
    best = None

    for conf in confidences:
        pos, score = find_template_on_screen(template_path, region, conf)
        if pos:
            log.info(
                f"     ✅ Tìm thấy @ conf={conf:.2f}: vị trí MÀN HÌNH {pos} "
                f"(score thực {score:.3f})"
            )
            # Ghi nhận lần đầu tiên/điểm cao nhất
            if best is None or score > best[1]:
                best = (pos, conf, score)
        else:
            log.debug(f"     ✗ conf={conf:.2f} → không đạt (score max {score:.3f})")

    if best:
        log.info(
            f"     → Kết luận: tìm được tốt nhất tại {best[0]} "
            f"(conf={best[2]:.3f})"
        )
    else:
        # In score cao nhất dù dưới ngưỡng để biết gần đạt chưa
        _, score = find_template_on_screen(template_path, region, 1.01)
        log.info(
            f"     ✗ KHÔNG tìm thấy dù ở conf thấp nhất. "
            f"Score tương đồng tối đa: {score:.3f} (dưới 0.50)"
        )
    return best


def draw_marker(screenshot_path, pos, text):
    """Vẽ dấu X đỏ + nhãn tọa độ lên ảnh, lưu thành file mới."""
    img = Image.open(screenshot_path).convert("RGB")
    draw = ImageDraw.Draw(img)
    x, y = pos
    r = 8
    # Dấu chéo X
    draw.line([(x - r, y - r), (x + r, y + r)], fill="red", width=4)
    draw.line([(x + r, y - r), (x - r, y + r)], fill="red", width=4)
    draw.ellipse([(x - r, y - r), (x + r, y + r)], outline="red", width=3)
    # Nhãn tọa độ
    draw.text((x + 12, y - 12), text, fill="red")
    img.save("find_result.png")
    log.info(f"   ✅ Đã lưu ảnh đánh dấu tại find_result.png (marker tại {pos})")


def main():
    parser = argparse.ArgumentParser(description="Test tìm nút Tấn công trên màn hình game Evony")
    parser.add_argument("--template", default=None,
                        help="Chỉ test 1 file template (vd templates/Step7.png)")
    parser.add_argument("--conf", type=float, default=None,
                        help="Chỉ thử 1 mức confidence duy nhất (vd 0.7)")
    parser.add_argument("--region", action="store_true",
                        help="Giới hạn tìm trong vùng cửa sổ game theo PID (như bot)")
    parser.add_argument("--nocrop", action="store_true",
                        help="Không áp dụng (giữ chức năng tương thích)")
    args = parser.parse_args()

    # Xác định region: giới hạn cửa sổ game hoặc toàn màn hình
    region = None
    region_desc = "TOÀN MÀN HÌNH"
    if args.region:
        region = get_game_region()
        if region:
            region_desc = f"CỬA SỔ GAME {region}"
    log.info("=" * 60)
    log.info("DEBUG TÌM NÚT TẤN CÔNG / TEMPLATE TRÊN MÀN HÌNH")
    log.info("=" * 60)
    log.info(f"Region quét: {region_desc}")
    log.info("Hãy chắc chắn nút cần tìm ĐANG HIỂN THỊ trên màn hình game.")
    log.info("=" * 60)

    # Chọn danh sách template cần test
    if args.template:
        if not os.path.exists(args.template):
            log.error(f"File template không tồn tại: {args.template}")
            sys.exit(1)
        template_list = [args.template]
    else:
        template_list = sorted(glob.glob(os.path.join(DEFAULT_TEMPLATES_DIR, "*.png")))
        if not template_list:
            log.error(f"Không có ảnh template nào trong {DEFAULT_TEMPLATES_DIR}")
            sys.exit(1)

    # Xác định danh sách confidence
    if args.conf is not None:
        confidences = [args.conf]
    else:
        confidences = DEFAULT_CONFIDENCES

    # Chụp ảnh gốc (toàn màn hình) để làm ảnh gốc
    screenshot = pyautogui.screenshot()
    screenshot.save("screenshot_debug.png")
    log.info(f"📸 Đã chụp toàn màn hình -> screenshot_debug.png "
             f"({screenshot.width}x{screenshot.height})")

    log.info("\nBắt đầu tìm kiếm...\n")

    any_found = False
    summary = []
    for tpl in template_list:
        best = run_single_test(tpl, region, confidences)
        if best:
            any_found = True
            summary.append((os.path.basename(tpl), best[0], best[2]))

    log.info("\n" + "=" * 60)
    log.info("TỔNG KẾT")
    log.info("=" * 60)
    if any_found:
        for name, pos, score in summary:
            log.info(f"  • {name}: vị trí MÀN HÌNH {pos} (score {score:.3f})")
            draw_marker("screenshot_debug.png", pos, f"{name}@{pos}")
        log.info("\n→ Mở file find_result.png để xem các điểm đánh dấu trên màn hình.")
    else:
        log.warning(
            "Không tìm thấy template nào với các mức confidence đã thử.\n"
            "Nếu nút Tấn công đang hiển thị trên màn hình, có thể:\n"
            "  1. Ảnh template chưa khớp (khác kích thước/màu/vị trí).\n"
            "  2. Cần cắt lại template chuẩn hơn (chỉ riêng nút).\n"
            "  3. Thử --region để chỉ quét trong cửa sổ game.\n"
            "\nHãy mở screenshot_debug.png xem màn hình thực tế để so sánh."
        )


if __name__ == "__main__":
    main()
