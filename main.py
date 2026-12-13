import multiprocessing
import os
import sys


def main():
    if sys.platform == "win32":
        try:  # crisp text on high-resolution screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    from docspotlight.app import App
    app = App()
    app.mainloop()
    os._exit(0)  # don't wait for background reader processes


if __name__ == "__main__":
    multiprocessing.freeze_support()  # needed once packaged as an .exe
    main()
