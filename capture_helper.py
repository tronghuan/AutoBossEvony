def show_cursor_position():
    """In tọa độ con trỏ chuột hiện tại liên tục."""
    print("📌 Di chuyển chuột để xem tọa độ. Nhấn Enter để dừng hiển thị...")
    running = True
    try:
        while running:
            x, y = pyautogui.position()
            print(f"\rCursor: X={x:4d}  Y={y:4d}", end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    print("\nĐã dừng.")


def list_game_processes():
    """
    Liệt kê các tiến trình có thể là Evony/Game để lấy PID.
    Dùng psutil để quét tên tiến trình chứa 'evony' hoặc 'game'.
    """
    try:
        import psutil
    except ImportError:
        print("❌ Thiếu psutil. Chạy: uv pip install psutil")
        return

    print("🔍 Đang quét các tiến trình có tên chứa 'evony' hoặc 'game'...")
    print("-" * 60)
    found = False
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info["name"] or "").lower()
            if "evony" in name or "game" in name:
                print(f"PID = {proc.info['pid']:>7}  Tên: {proc.info['name']}")
                found = True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not found:
        print("❌ Không thấy tiến trình nào chứa 'evony'/\"game\".")
        print("   Hãy mở Task Manager (Details) để tìm tên tiến trình chính xác, ")
        print("   hoặc mở game rồi chạy lại chức năng này.")


def capture_region_to_file(x, y, w, h, filename):
    """Cắt 1 vùng màn hình và lưu thành file ảnh png."""
    shot = pyautogui.screenshot(region=(x, y, w, h))
    shot.save(filename)
    print(f"✅ Đã lưu ảnh: {filename} ({w}x{h}px)")


def main():
    print("=" * 50)
    print("🐉 EVONY AUTO BOT - CÔNG CỤ HỖ TRỢ CHỤP ẢNH")
    print("=" * 50)
    print("Chọn chế độ:")
    print("1. Xem vị trí con trỏ chuột (giúp tìm region)")
    print("2. Cắt 1 vùng màn hình thành ảnh template")
    print("3. 🔎 Liệt kê PID của tiến trình game (để điền GAME_PID)")
    print("0. Thoát")

    choice = input("Nhập lựa chọn: ").strip()

    if choice == "1":
        show_cursor_position()
    elif choice == "2":
        print("Nhập tọa độ vùng cần cắt (tính từ góc trái trên).")
        try:
            x = int(input("  X = "))
            y = int(input("  Y = "))
            w = int(input("  Chiều rộng W = "))
            h = int(input("  Chiều cao H = "))
            name = input("  Tên file (vd search_button) = ").strip()
            if not name:
                name = "captured"
            filename = f"templates/{name}.png"
            capture_region_to_file(x, y, w, h, filename)
        except ValueError:
            print("❌ Vui lòng nhập số hợp lệ.")
    elif choice == "3":
        list_game_processes()
    else:
        print("Thoát.")


if __name__ == "__main__":
    main()
