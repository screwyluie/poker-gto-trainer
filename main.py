"""Texas Hold'em GTO Trainer - Main Entry Point"""
import sys
import os

# Handle PyInstaller bundling paths
if getattr(sys, 'frozen', False):
    # Running in a PyInstaller bundle
    BASE_PATH = sys._MEIPASS
else:
    # Running in normal Python environment
    BASE_PATH = os.path.dirname(os.path.abspath(__file__))

# Add BASE_PATH to sys.path for imports
if BASE_PATH not in sys.path:
    sys.path.insert(0, BASE_PATH)

def _is_wsl() -> bool:
    try:
        with open("/proc/version") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def run_gui():
    """Run the PyQt6 GUI version."""
    # Under WSLg, Qt tries the Wayland plugin first, fails, and falls back to
    # X11 with a warning. Go straight to X11 there (users can still override).
    if _is_wsl() and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    from PyQt6.QtWidgets import QApplication
    from ui.qt.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


def run_console():
    """Run the console/terminal version."""
    from ui.game import run
    run()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Poker GTO Trainer")
    parser.add_argument("--gui", action="store_true", default=True,
                       help="Run GUI version (default)")
    parser.add_argument("--console", action="store_true",
                       help="Run console/terminal version")
    parser.add_argument("--no-gui", action="store_true",
                       help="Run console version (same as --console)")

    args = parser.parse_args()

    # Determine which version to run
    if args.console or args.no_gui:
        print("Starting Console Version...")
        run_console()
    else:
        print("Starting GUI Version...")
        run_gui()