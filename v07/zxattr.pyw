"""Runs zxattr.py without the DOS window. Double-click this one on Windows."""
import os
import runpy
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    runpy.run_path(os.path.join(sys.path[0], "zxattr.py"), run_name="__main__")
except Exception:                    # there is no DOS window to say what went wrong
    import traceback
    from tkinter import messagebox
    messagebox.showerror("zxattr", traceback.format_exc())
