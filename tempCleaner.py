"""
Windows Temp Cleaner
----------------------
Scans common temp/cache locations, shows you how much space each one is
using, and lets you pick what to clean -- same style as the other tools
in this set: nothing happens until you click a button, and you see exactly
what's being touched first.

WHY THIS DOESN'T NEED A "RESTORE" BUTTON
  Unlike the tweaker/debloater, temp and cache files are meant to be
  regenerated automatically by Windows/apps as needed -- that's what makes
  them safe to delete in the first place. There's nothing to "restore":
  if something turns out to still be needed, the app or OS just recreates
  it. (Recycle Bin is the one exception -- see the note on that item.)

WHAT IT DOES NOT TOUCH
  - No user documents, photos, downloads, or personal files.
  - No installed program files or save games.
  - No registry, no system settings -- pure file/folder deletion in
    well-known temp/cache locations only.
  - Files currently in use are skipped automatically (Windows won't let
    you delete a locked file, and this app just logs that and moves on
    rather than erroring out).

LOCATIONS COVERED
  - User Temp folder            (%TEMP%)
  - Windows Temp folder         (C:\\Windows\\Temp)
  - Windows Update cache        (C:\\Windows\\SoftwareDistribution\\Download)
  - Thumbnail cache
  - Recycle Bin                 (off by default -- see note below)
  - Browser caches: Chrome, Edge, Firefox (off by default, pick what you use)

NOTE ON RECYCLE BIN
  Unlike everything else on this list, the Recycle Bin holds files YOU
  chose to delete and may still want back. It's unchecked by default for
  that reason -- only check it if you're sure you don't need anything
  currently in there.

REQUIREMENTS
  - Windows 10 or 11, Python 3.8+
  - Run as Administrator (needed for C:\\Windows\\Temp and the Update cache)

HOW TO RUN
  python temp_cleaner.py
"""

import ctypes
import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, scrolledtext

USER_TEMP = os.environ.get("TEMP", os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp"))
WINDOWS_TEMP = r"C:\Windows\Temp"
UPDATE_CACHE = r"C:\Windows\SoftwareDistribution\Download"
THUMBNAIL_CACHE = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Microsoft", "Windows", "Explorer")

CHROME_CACHE = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Google", "Chrome", "User Data", "Default", "Cache")
EDGE_CACHE = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Microsoft", "Edge", "User Data", "Default", "Cache")
FIREFOX_PROFILES = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Mozilla", "Firefox", "Profiles")


# ---------------------------------------------------------------------------
# Admin check / relaunch
# ---------------------------------------------------------------------------

def is_admin() -> bool:
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    params = " ".join(f'"{a}"' for a in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    sys.exit(0)


# ---------------------------------------------------------------------------
# Size + cleanup helpers
# ---------------------------------------------------------------------------

def folder_size(path):
    total = 0
    if not os.path.exists(path):
        return 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def human_size(num_bytes):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} PB"


def clean_folder_contents(path, log):
    """Delete files/folders INSIDE path, but not path itself. Skips locked files."""
    if not os.path.exists(path):
        log(f"  (not found: {path})")
        return 0, 0
    freed = 0
    skipped = 0
    for entry in os.listdir(path):
        full = os.path.join(path, entry)
        try:
            if os.path.isdir(full) and not os.path.islink(full):
                size = folder_size(full)
                shutil.rmtree(full)
                freed += size
            else:
                size = os.path.getsize(full)
                os.remove(full)
                freed += size
        except (PermissionError, OSError):
            skipped += 1
    return freed, skipped


def find_firefox_cache_dirs():
    dirs = []
    if os.path.exists(FIREFOX_PROFILES):
        for profile in os.listdir(FIREFOX_PROFILES):
            cache_dir = os.path.join(FIREFOX_PROFILES, profile, "cache2")
            if os.path.exists(cache_dir):
                dirs.append(cache_dir)
    return dirs


def empty_recycle_bin(log):
    try:
        # SHEmptyRecycleBinW flags: 0x1 no confirm, 0x2 no progress UI, 0x4 no sound
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)
        log("Recycle Bin emptied.")
    except Exception as e:
        log(f"Could not empty Recycle Bin: {e}")


# ---------------------------------------------------------------------------
# Item definitions: (key, label, path-or-None, default_checked, is_recycle_bin)
# ---------------------------------------------------------------------------

def build_items():
    items = [
        {"key": "user_temp", "label": "User Temp folder", "path": USER_TEMP, "default": True},
        {"key": "windows_temp", "label": "Windows Temp folder", "path": WINDOWS_TEMP, "default": True},
        {"key": "update_cache", "label": "Windows Update cache (will re-download if needed)", "path": UPDATE_CACHE, "default": True},
        {"key": "thumbnails", "label": "Thumbnail cache", "path": os.path.join(THUMBNAIL_CACHE), "default": True, "pattern": "thumbcache"},
        {"key": "chrome_cache", "label": "Chrome browser cache", "path": CHROME_CACHE, "default": False},
        {"key": "edge_cache", "label": "Edge browser cache", "path": EDGE_CACHE, "default": False},
        {"key": "firefox_cache", "label": "Firefox browser cache", "path": None, "default": False, "special": "firefox"},
        {"key": "recycle_bin", "label": "Recycle Bin (files YOU deleted -- make sure you don't need them)", "path": None, "default": False, "special": "recycle_bin"},
    ]
    return items


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class CleanerApp:
    def __init__(self, root):
        self.root = root
        root.title("Windows Temp Cleaner")
        root.geometry("600x600")

        tk.Label(root, text="Windows Temp Cleaner", font=("Segoe UI", 16, "bold")).pack(pady=(15, 0))
        tk.Label(root, text="Scan first to see sizes, then choose what to clean.",
                 font=("Segoe UI", 9), fg="#555").pack(pady=(0, 10))

        self.items = build_items()
        self.vars = {}
        self.size_labels = {}

        list_frame = tk.Frame(root)
        list_frame.pack(fill="x", padx=20)
        for item in self.items:
            row = tk.Frame(list_frame)
            row.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=item["default"])
            self.vars[item["key"]] = var
            tk.Checkbutton(row, text=item["label"], variable=var, anchor="w", width=48, justify="left").pack(side="left")
            size_lbl = tk.Label(row, text="-- ", fg="#777", width=10, anchor="e")
            size_lbl.pack(side="right")
            self.size_labels[item["key"]] = size_lbl

        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=12)
        tk.Button(btn_frame, text="Scan (show sizes)", width=18, command=self.scan).grid(row=0, column=0, padx=5)
        self.clean_btn = tk.Button(btn_frame, text="Clean Selected", width=18, bg="#2e7d32", fg="white",
                                    command=self.clean_selected)
        self.clean_btn.grid(row=0, column=1, padx=5)

        self.total_label = tk.Label(root, text="Total found: --", font=("Segoe UI", 10, "bold"))
        self.total_label.pack()

        tk.Label(root, text="Log:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=20, pady=(10, 0))
        self.log_box = scrolledtext.ScrolledText(root, height=14, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=20, pady=(0, 15))

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    def scan(self):
        self.log("Scanning...")
        total = 0
        for item in self.items:
            if item.get("special") == "recycle_bin":
                self.size_labels[item["key"]].config(text="n/a")
                continue
            if item.get("special") == "firefox":
                dirs = find_firefox_cache_dirs()
                size = sum(folder_size(d) for d in dirs)
            else:
                size = folder_size(item["path"])
            total += size
            self.size_labels[item["key"]].config(text=human_size(size))
        self.total_label.config(text=f"Total found: {human_size(total)}")
        self.log("Scan complete.")

    def clean_selected(self):
        selected = [item for item in self.items if self.vars[item["key"]].get()]
        if not selected:
            self.log("Nothing selected.")
            return

        recycle_selected = any(i.get("special") == "recycle_bin" for i in selected)
        warn = "This will permanently delete files in the selected locations."
        if recycle_selected:
            warn += "\n\nThis INCLUDES emptying the Recycle Bin -- anything in it will be unrecoverable."
        if not messagebox.askyesno("Confirm cleanup", warn):
            return

        total_freed = 0
        for item in selected:
            self.log(f"\nCleaning: {item['label']}")
            if item.get("special") == "recycle_bin":
                empty_recycle_bin(self.log)
                continue
            if item.get("special") == "firefox":
                dirs = find_firefox_cache_dirs()
                if not dirs:
                    self.log("  No Firefox profiles found.")
                    continue
                for d in dirs:
                    freed, skipped = clean_folder_contents(d, self.log)
                    total_freed += freed
                    self.log(f"  Freed {human_size(freed)} ({skipped} file(s) in use, skipped)")
                continue

            freed, skipped = clean_folder_contents(item["path"], self.log)
            total_freed += freed
            self.log(f"  Freed {human_size(freed)} ({skipped} file(s) in use, skipped)")

        self.log(f"\n--- Done. Approx. {human_size(total_freed)} freed. ---")
        messagebox.showinfo("Done", f"Cleanup complete. Approx. {human_size(total_freed)} freed.")
        self.scan()  # refresh sizes


def main():
    if sys.platform != "win32":
        print("This tool only works on Windows.")
        sys.exit(1)
    if not is_admin():
        relaunch_as_admin()
        return
    root = tk.Tk()
    CleanerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
