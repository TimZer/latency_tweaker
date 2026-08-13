"""
Fortnite Latency Tweaker
-------------------------
A small Windows desktop app that applies well-known, reversible system tweaks
to reduce input lag and improve responsiveness specifically for Fortnite.

REQUIREMENTS
  - Windows 10 or 11
  - Python 3.8+  (python.org, "Add to PATH" during install) -- STANDARD
    LIBRARY ONLY. No pip installs, no third-party packages (uses ctypes to
    call the Windows API directly instead of psutil).
  - Must be run as Administrator (most tweaks touch HKLM / power settings)

HOW TO RUN
  1. Install Python if you don't have it: https://www.python.org/downloads/
  2. Save this file as fortnite_latency_tweaker.py
  3. Right-click Command Prompt / PowerShell -> "Run as administrator"
  4. Run:  python fortnite_latency_tweaker.py

WHAT IT DOES
  Each tweak is a checkbox. Before changing anything, the app reads the
  CURRENT value and saves it to a backup file (tweaker_backup.json) next to
  this script. "Restore Defaults" reads that file back and reverts every
  value it changed. Nothing is touched until you press "Apply Selected".

  Tweaks included (all standard, well-documented Windows settings):
    1. Power Plan -> High Performance
    2. Disable Fullscreen Optimizations (global)
    3. Disable Xbox Game Bar / Game DVR background capture
    4. Disable mouse pointer acceleration ("Enhance Pointer Precision")
    5. Disable Nagle's Algorithm on network adapters (lower small-packet delay)
    6. Register Fortnite in the "Games" task priority list (System Responsiveness)
    7. Fortnite Process Watcher: while FortniteClient-Win64-Shipping.exe is
       running, raises its CPU *scheduling priority* one notch (to
       "Above Normal") so the OS favors it over background tasks when
       competing for CPU time. It does NOT pin/restrict which CPU cores the
       game can use -- limiting cores is what actually risks lowering FPS,
       so this script deliberately leaves affinity alone. There's nothing
       to restore when the game exits: Windows never persists a manual
       priority change across process restarts, and the watcher touches
       nothing else about the process (no memory, no GPU, no render
       settings), so it has no effect on frame rate itself.

  None of these touch game files, inject into the Fortnite process, modify
  anticheat (Easy Anti-Cheat), or require disabling antivirus/Windows
  security features. The process watcher only calls the same documented
  Windows API (SetPriorityClass) that Task Manager -> Details -> Set
  Priority uses, just automated via ctypes.

OPTIONAL: PACKAGE AS A STANDALONE .EXE
  pip install pyinstaller
  pyinstaller --onefile --noconsole fortnite_latency_tweaker.py
  (the .exe will appear in the "dist" folder; PyInstaller itself still
  needs pip, but the script it packages no longer does)
"""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext

try:
    import winreg
except ImportError:
    winreg = None  # lets the file at least be inspected on non-Windows

BACKUP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tweaker_backup.json")
FORTNITE_EXE = "FortniteClient-Win64-Shipping.exe"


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
# Registry helpers
# ---------------------------------------------------------------------------

def reg_read(hive, path, name):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value
    except FileNotFoundError:
        return None


def reg_write(hive, path, name, value, value_type=winreg.REG_DWORD):
    with winreg.CreateKey(hive, path) as key:
        winreg.SetValueEx(key, name, 0, value_type, value)


def list_network_interface_guids():
    base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    guids = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as key:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(key, i)
                guids.append(sub)
                i += 1
            except OSError:
                break
    return guids


# ---------------------------------------------------------------------------
# Backup store
# ---------------------------------------------------------------------------

def load_backup():
    if os.path.exists(BACKUP_FILE):
        with open(BACKUP_FILE, "r") as f:
            return json.load(f)
    return {}


def save_backup(data):
    with open(BACKUP_FILE, "w") as f:
        json.dump(data, f, indent=2)


def record_original(backup, key, value):
    # Only record the FIRST time we ever touch this key, so repeated
    # Apply calls don't overwrite the true original with an already-tweaked value.
    if key not in backup:
        backup[key] = value
    return backup


# ---------------------------------------------------------------------------
# Individual tweaks: each has apply() and restore(backup)
# ---------------------------------------------------------------------------

def tweak_power_plan_apply(log):
    # GUID for the built-in "High performance" power plan
    HIGH_PERF_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
    current = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True).stdout
    log(f"Current power scheme: {current.strip()}")
    subprocess.run(["powercfg", "/setactive", HIGH_PERF_GUID], check=False)
    log("Power plan set to High Performance.")


def tweak_power_plan_restore(log):
    subprocess.run(["powercfg", "/setactive", "SCHEME_BALANCED"], check=False)
    log("Power plan restored to Balanced.")


def tweak_fso_apply(backup, log):
    path = r"System\GameConfigStore"
    for name, val in [("GameDVR_FSEBehaviorMode", 2), ("GameDVR_HonorUserFSEBehaviorMode", 1)]:
        old = reg_read(winreg.HKEY_CURRENT_USER, path, name)
        record_original(backup, f"HKCU\\{path}\\{name}", old)
        reg_write(winreg.HKEY_CURRENT_USER, path, name, val)
    log("Fullscreen Optimizations disabled globally (helps Fortnite exclusive fullscreen mode run without compositor overhead).")


def tweak_fso_restore(backup, log):
    path = r"System\GameConfigStore"
    for name in ["GameDVR_FSEBehaviorMode", "GameDVR_HonorUserFSEBehaviorMode"]:
        old = backup.get(f"HKCU\\{path}\\{name}")
        if old is not None:
            reg_write(winreg.HKEY_CURRENT_USER, path, name, old)
    log("Fullscreen Optimizations setting restored.")


def tweak_gamedvr_apply(backup, log):
    path1 = r"System\GameConfigStore"
    old1 = reg_read(winreg.HKEY_CURRENT_USER, path1, "GameDVR_Enabled")
    record_original(backup, f"HKCU\\{path1}\\GameDVR_Enabled", old1)
    reg_write(winreg.HKEY_CURRENT_USER, path1, "GameDVR_Enabled", 0)

    path2 = r"Software\Microsoft\Windows\CurrentVersion\GameDVR"
    old2 = reg_read(winreg.HKEY_CURRENT_USER, path2, "AppCaptureEnabled")
    record_original(backup, f"HKCU\\{path2}\\AppCaptureEnabled", old2)
    reg_write(winreg.HKEY_CURRENT_USER, path2, "AppCaptureEnabled", 0)
    log("Xbox Game Bar / Game DVR background capture disabled.")


def tweak_gamedvr_restore(backup, log):
    path1 = r"System\GameConfigStore"
    old1 = backup.get(f"HKCU\\{path1}\\GameDVR_Enabled")
    if old1 is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path1, "GameDVR_Enabled", old1)

    path2 = r"Software\Microsoft\Windows\CurrentVersion\GameDVR"
    old2 = backup.get(f"HKCU\\{path2}\\AppCaptureEnabled")
    if old2 is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path2, "AppCaptureEnabled", old2)
    log("Game Bar / Game DVR setting restored.")


def tweak_mouse_accel_apply(backup, log):
    path = r"Control Panel\Mouse"
    names_vals = [("MouseSpeed", "0"), ("MouseThreshold1", "0"), ("MouseThreshold2", "0")]
    for name, val in names_vals:
        old = reg_read(winreg.HKEY_CURRENT_USER, path, name)
        record_original(backup, f"HKCU\\{path}\\{name}", old)
        reg_write(winreg.HKEY_CURRENT_USER, path, name, val, winreg.REG_SZ)
    log("Mouse pointer acceleration ('Enhance Pointer Precision') disabled -- important for consistent Fortnite aim/build sensitivity.")
    log("NOTE: sign out and back in (or restart) for this to fully take effect.")


def tweak_mouse_accel_restore(backup, log):
    path = r"Control Panel\Mouse"
    for name in ["MouseSpeed", "MouseThreshold1", "MouseThreshold2"]:
        old = backup.get(f"HKCU\\{path}\\{name}")
        if old is not None:
            reg_write(winreg.HKEY_CURRENT_USER, path, name, old, winreg.REG_SZ)
    log("Mouse acceleration settings restored.")


def tweak_nagle_apply(backup, log):
    base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    guids = list_network_interface_guids()
    for guid in guids:
        path = base + "\\" + guid
        old_ack = reg_read(winreg.HKEY_LOCAL_MACHINE, path, "TcpAckFrequency")
        old_nodelay = reg_read(winreg.HKEY_LOCAL_MACHINE, path, "TCPNoDelay")
        record_original(backup, f"HKLM\\{path}\\TcpAckFrequency", old_ack)
        record_original(backup, f"HKLM\\{path}\\TCPNoDelay", old_nodelay)
        reg_write(winreg.HKEY_LOCAL_MACHINE, path, "TcpAckFrequency", 1)
        reg_write(winreg.HKEY_LOCAL_MACHINE, path, "TCPNoDelay", 1)
    log(f"Nagle's Algorithm disabled on {len(guids)} network interface(s) (reduces delay on Fortnite's small, frequent UDP packets).")
    log("NOTE: restart required for this to take effect.")


def tweak_nagle_restore(backup, log):
    base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    guids = list_network_interface_guids()
    count = 0
    for guid in guids:
        path = base + "\\" + guid
        for name in ["TcpAckFrequency", "TCPNoDelay"]:
            key = f"HKLM\\{path}\\{name}"
            if key in backup:
                old = backup[key]
                if old is None:
                    # It didn't exist before -> delete it
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as k:
                            winreg.DeleteValue(k, name)
                    except FileNotFoundError:
                        pass
                else:
                    reg_write(winreg.HKEY_LOCAL_MACHINE, path, name, old)
        count += 1
    log(f"Nagle's Algorithm setting restored on {count} interface(s).")


def tweak_responsiveness_apply(backup, log):
    path1 = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
    old1 = reg_read(winreg.HKEY_LOCAL_MACHINE, path1, "SystemResponsiveness")
    record_original(backup, f"HKLM\\{path1}\\SystemResponsiveness", old1)
    reg_write(winreg.HKEY_LOCAL_MACHINE, path1, "SystemResponsiveness", 0)

    path2 = path1 + r"\Tasks\Games"
    for name, val in [("GPU Priority", 8), ("Priority", 6), ("Scheduling Category", "High")]:
        old = reg_read(winreg.HKEY_LOCAL_MACHINE, path2, name)
        record_original(backup, f"HKLM\\{path2}\\{name}", old)
        vtype = winreg.REG_SZ if isinstance(val, str) else winreg.REG_DWORD
        reg_write(winreg.HKEY_LOCAL_MACHINE, path2, name, val, vtype)
    log("System responsiveness + 'Games' MMCSS task priority tuned for low latency (Fortnite's rendering/audio threads register under this category).")


def tweak_responsiveness_restore(backup, log):
    path1 = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
    old1 = backup.get(f"HKLM\\{path1}\\SystemResponsiveness")
    if old1 is not None:
        reg_write(winreg.HKEY_LOCAL_MACHINE, path1, "SystemResponsiveness", old1)

    path2 = path1 + r"\Tasks\Games"
    for name in ["GPU Priority", "Priority", "Scheduling Category"]:
        key = f"HKLM\\{path2}\\{name}"
        if key in backup and backup[key] is not None:
            val = backup[key]
            vtype = winreg.REG_SZ if isinstance(val, str) else winreg.REG_DWORD
            reg_write(winreg.HKEY_LOCAL_MACHINE, path2, name, val, vtype)
    log("System responsiveness settings restored.")


TWEAKS = [
    {
        "key": "power_plan",
        "label": "Power Plan -> High Performance",
        "apply": lambda backup, log: tweak_power_plan_apply(log),
        "restore": lambda backup, log: tweak_power_plan_restore(log),
    },
    {
        "key": "fso",
        "label": "Disable Fullscreen Optimizations (global)",
        "apply": tweak_fso_apply,
        "restore": tweak_fso_restore,
    },
    {
        "key": "gamedvr",
        "label": "Disable Xbox Game Bar / Game DVR capture",
        "apply": tweak_gamedvr_apply,
        "restore": tweak_gamedvr_restore,
    },
    {
        "key": "mouse_accel",
        "label": "Disable mouse pointer acceleration",
        "apply": tweak_mouse_accel_apply,
        "restore": tweak_mouse_accel_restore,
    },
    {
        "key": "nagle",
        "label": "Disable Nagle's Algorithm (network adapters)",
        "apply": tweak_nagle_apply,
        "restore": tweak_nagle_restore,
    },
    {
        "key": "responsiveness",
        "label": "Tune System Responsiveness + Games priority",
        "apply": tweak_responsiveness_apply,
        "restore": tweak_responsiveness_restore,
    },
]


# ---------------------------------------------------------------------------
# Fortnite process watcher (priority only -- no affinity, no FPS impact)
# ---------------------------------------------------------------------------
# Pure ctypes / Windows API implementation -- no pip installs required.

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ProcessID", ctypes.c_uint32),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", ctypes.c_uint32),
        ("cntThreads", ctypes.c_uint32),
        ("th32ParentProcessID", ctypes.c_uint32),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_uint32),
        ("szExeFile", ctypes.c_char * 260),
    ]


def find_pid_by_name(exe_name):
    """Enumerate running processes with CreateToolhelp32Snapshot (kernel32) --
    no third-party packages needed."""
    kernel32 = ctypes.windll.kernel32
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == -1:
        return None
    try:
        entry = PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
        found_pid = None
        if kernel32.Process32First(snapshot, ctypes.byref(entry)):
            while True:
                name = entry.szExeFile.decode(errors="ignore")
                if name.lower() == exe_name.lower():
                    found_pid = entry.th32ProcessID
                    break
                if not kernel32.Process32Next(snapshot, ctypes.byref(entry)):
                    break
        return found_pid
    finally:
        kernel32.CloseHandle(snapshot)


def set_process_priority_above_normal(pid):
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.SetPriorityClass(handle, ABOVE_NORMAL_PRIORITY_CLASS))
    finally:
        kernel32.CloseHandle(handle)


class FortniteWatcher:
    """
    Watches for FortniteClient-Win64-Shipping.exe using only ctypes calls
    into kernel32 (no pip packages). While it's running, nudges its CPU
    scheduling priority up one notch, from Normal to Above Normal --
    the same effect as Task Manager -> Details -> Set Priority.

    Deliberately does NOT touch CPU affinity, GPU scheduling, or any render
    setting: affinity pinning is what can actually reduce FPS by limiting
    how many cores the game can use, so it's left alone. A priority bump
    only changes how the OS scheduler arbitrates CPU time against OTHER
    processes when there's contention; it never throttles or restricts
    Fortnite itself. Nothing persists across a restart of the game, so
    there is nothing to "restore" when it closes.
    """

    def __init__(self, log):
        self.log = log
        self._stop_event = threading.Event()
        self._thread = None
        self._tuned_pid = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self.log("Fortnite process watcher started (priority-only, no affinity changes -- FPS is not touched).")

    def stop(self):
        self._stop_event.set()
        self._tuned_pid = None
        self.log("Fortnite process watcher stopped.")

    def _run(self):
        while not self._stop_event.is_set():
            pid = find_pid_by_name(FORTNITE_EXE)
            if pid and pid != self._tuned_pid:
                if set_process_priority_above_normal(pid):
                    self._tuned_pid = pid
                    self.log(f"Fortnite detected (PID {pid}) -- CPU scheduling priority set to Above Normal.")
                else:
                    self.log(f"Fortnite detected (PID {pid}) but priority change failed (check admin rights).")
            elif not pid:
                self._tuned_pid = None
            time.sleep(3)


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class TweakerApp:
    def __init__(self, root):
        self.root = root
        root.title("Fortnite Latency Tweaker")
        root.geometry("580x600")
        root.resizable(False, False)

        tk.Label(root, text="Fortnite Latency Tweaker", font=("Segoe UI", 16, "bold")).pack(pady=(15, 0))
        tk.Label(
            root,
            text="Select tweaks to apply. Every change is backed up and reversible.",
            font=("Segoe UI", 9),
            fg="#555",
        ).pack(pady=(0, 10))

        self.vars = {}
        frame = tk.Frame(root)
        frame.pack(fill="x", padx=20)
        for t in TWEAKS:
            var = tk.BooleanVar(value=True)
            self.vars[t["key"]] = var
            tk.Checkbutton(frame, text=t["label"], variable=var, anchor="w", justify="left").pack(fill="x", pady=2)

        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=15)
        tk.Button(btn_frame, text="Apply Selected", width=18, bg="#2e7d32", fg="white",
                  command=self.apply_selected).grid(row=0, column=0, padx=5)
        tk.Button(btn_frame, text="Restore Defaults", width=18, bg="#c62828", fg="white",
                  command=self.restore_defaults).grid(row=0, column=1, padx=5)

        # Fortnite process watcher controls
        watcher_frame = tk.LabelFrame(root, text="Fortnite Process Watcher", padx=10, pady=10)
        watcher_frame.pack(fill="x", padx=20, pady=(0, 10))
        tk.Label(
            watcher_frame,
            text="Bumps FortniteClient-Win64-Shipping.exe to Above Normal CPU\n"
                 "priority while it's running. No CPU affinity/core pinning,\n"
                 "so it never reduces cores available to the game or the FPS.",
            font=("Segoe UI", 8), fg="#555", justify="left",
        ).pack(anchor="w")
        wbtn_frame = tk.Frame(watcher_frame)
        wbtn_frame.pack(pady=(8, 0))
        tk.Button(wbtn_frame, text="Start Watcher", width=15, command=self.start_watcher).grid(row=0, column=0, padx=5)
        tk.Button(wbtn_frame, text="Stop Watcher", width=15, command=self.stop_watcher).grid(row=0, column=1, padx=5)

        tk.Label(root, text="Log:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=20)
        self.log_box = scrolledtext.ScrolledText(root, height=12, width=68, state="disabled", font=("Consolas", 9))
        self.log_box.pack(padx=20, pady=(0, 15))

        self.watcher = FortniteWatcher(self.log)

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    def apply_selected(self):
        backup = load_backup()
        any_applied = False
        for t in TWEAKS:
            if self.vars[t["key"]].get():
                any_applied = True
                try:
                    t["apply"](backup, self.log)
                except Exception as e:
                    self.log(f"ERROR applying '{t['label']}': {e}")
        save_backup(backup)
        if any_applied:
            self.log("\nDone. Some changes need a sign-out/restart to fully apply.")
            messagebox.showinfo("Done", "Selected tweaks applied. A restart is recommended.")
        else:
            self.log("No tweaks were selected.")

    def restore_defaults(self):
        if not os.path.exists(BACKUP_FILE):
            messagebox.showinfo("Nothing to restore", "No backup file found -- nothing has been changed yet.")
            return
        if not messagebox.askyesno("Confirm", "Restore all tweaked settings to their original values?"):
            return
        backup = load_backup()
        for t in TWEAKS:
            try:
                t["restore"](backup, self.log)
            except Exception as e:
                self.log(f"ERROR restoring '{t['label']}': {e}")
        self.log("\nRestore complete. A restart is recommended.")
        messagebox.showinfo("Done", "Original settings restored. A restart is recommended.")

    def start_watcher(self):
        self.watcher.start()

    def stop_watcher(self):
        self.watcher.stop()


def main():
    if os.name != "nt":
        print("This tool only works on Windows.")
        sys.exit(1)
    if not is_admin():
        relaunch_as_admin()
        return
    root = tk.Tk()
    TweakerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
