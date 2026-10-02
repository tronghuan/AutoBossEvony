import pyautogui
import time


def show_cursor_position():
    """In toa do con tro chuot hien tai lien tuc."""
    print("[*] Di chuyen chuot de xem toa do. Nhan Enter de dung hien thi...")
    running = True
    try:
        while running:
            x, y = pyautogui.position()
            print(f"\rCursor: X={x:4d}  Y={y:4d}", end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    print("\nDa dung.")


def list_game_processes():
    """
    Liet ke cac tien trinh co the la Evony/Game de lay PID.
    Dung psutil de quet ten tien trinh chua 'evony' hoac 'game'.
    """
    try:
        import psutil
    except ImportError:
        print("[!] Thieu psutil. Chay: uv pip install psutil")
        return

    print("[*] Dang quet cac tien trinh co ten chua 'evony' hoac 'game'...")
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
        print("[!] Khong thay tien trinh nao chua 'evony'/\"game\".")
        print("   Hay mo Task Manager (Details) de tim ten tien trinh chinh xac, ")
        print("   hoac mo game roi chay lai chuc nang nay.")


def capture_region_to_file(x, y, w, h, filename):
    """Cat 1 vung man hinh va luu thanh file anh png."""
    shot = pyautogui.screenshot(region=(x, y, w, h))
    shot.save(filename)
    print(f"[OK] Da luu anh: {filename} ({w}x{h}px)")


def main():
    print("=" * 50)
    print("EVONY AUTO BOT - CONG CU HO TRO CHUP ANH")
    print("=" * 50)
    print("Chon che do:")
    print("1. Xem vi tri con tro chuot (giup tim region)")
    print("2. Cat 1 vung man hinh thanh anh template")
    print("3. Liet ke PID cua tien trinh game (de dien GAME_PID)")
    print("0. Thoat")

    choice = input("Nhap lua chon: ").strip()

    if choice == "1":
        show_cursor_position()
    elif choice == "2":
        print("Nhap toa do vung can cat (tinh tu goc trai tren).")
        try:
            x = int(input("  X = "))
            y = int(input("  Y = "))
            w = int(input("  Chieu rong W = "))
            h = int(input("  Chieu cao H = "))
            name = input("  Ten file (vd search_button) = ").strip()
            if not name:
                name = "captured"
            filename = f"templates/{name}.png"
            capture_region_to_file(x, y, w, h, filename)
        except ValueError:
            print("[!] Vui long nhap so hop le.")
    elif choice == "3":
        list_game_processes()
    else:
        print("Thoat.")


if __name__ == "__main__":
    main()
