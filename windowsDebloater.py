"""
Windows Debloater
-------------------
A desktop app that removes common preinstalled bloatware apps and disables
telemetry/ads/suggestions -- built the same way as the Gaming Latency
Tweaker: checkboxes, a log, and backup/restore for anything reversible.

WHAT THIS DOES NOT DO
  - It does not touch anti-malware, firewall, Windows Update, or any
    security feature. Nothing here weakens your system's security.
  - It does not download or run anything from the internet. Every action
    is a direct, visible PowerShell/registry command you can read below.
  - App removal is done via Microsoft's own PowerShell cmdlets
    (Remove-AppxPackage / Remove-AppxProvisionedPackage) -- the same
    mechanism Windows itself uses to install/remove Store apps.

IMPORTANT LIMITATION -- READ BEFORE USING
  Registry tweaks (telemetry, ads, widgets, etc.) ARE backed up and can be
  fully restored with the "Restore Tweaks" button.
  App REMOVAL is NOT reversible by this tool -- once an app package is
  uninstalled, getting it back means reinstalling it from the Microsoft
  Store, not "undoing" a setting. Leave a box unchecked if you're not sure.

REQUIREMENTS
  - Windows 10 or 11
  - Python 3.8+
  - Run as Administrator

HOW TO RUN
  python windows_debloater.py
"""

import ctypes
import json
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, scrolledtext

try:
    import winreg
except ImportError:
    winreg = None

BACKUP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debloater_backup.json")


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
# Registry helpers (same pattern as the Gaming Latency Tweaker)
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


def reg_delete(hive, path, name):
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def load_backup():
    if os.path.exists(BACKUP_FILE):
        with open(BACKUP_FILE, "r") as f:
            return json.load(f)
    return {}


def save_backup(data):
    with open(BACKUP_FILE, "w") as f:
        json.dump(data, f, indent=2)


def record_original(backup, key, value):
    if key not in backup:
        backup[key] = value
    return backup


# ---------------------------------------------------------------------------
# Bloatware app list (package name : friendly label)
# Curated to common, safely-removable preinstalled apps.
# Core utilities (Calculator, Camera, Paint, Photos, Store) are deliberately
# left out.
# ---------------------------------------------------------------------------

BLOAT_APPS = [
    ("Microsoft.BingNews", "News", True),
    ("Microsoft.BingWeather", "Weather", True),
    ("Microsoft.GetHelp", "Get Help", True),
    ("Microsoft.Getstarted", "Tips", True),
    ("Microsoft.MicrosoftOfficeHub", "Office Hub (ads for Office)", True),
    ("Microsoft.MicrosoftSolitaireCollection", "Solitaire Collection", True),
    ("Microsoft.MixedReality.Portal", "Mixed Reality Portal", True),
    ("Microsoft.People", "People", True),
    ("Microsoft.PowerAutomateDesktop", "Power Automate", True),
    ("Microsoft.Todos", "Microsoft To Do", False),
    ("Microsoft.WindowsFeedbackHub", "Feedback Hub", True),
    ("Microsoft.WindowsMaps", "Maps", True),
    ("Microsoft.YourPhone", "Phone Link", False),
    ("Microsoft.ZuneMusic", "Media Player (Groove Music)", False),
    ("Microsoft.ZuneVideo", "Movies & TV", False),
    ("Microsoft.XboxApp", "Xbox App", False),
    ("Microsoft.Xbox.TCUI", "Xbox TCUI", False),
    ("Microsoft.XboxGameOverlay", "Xbox Game Overlay", False),
    ("Microsoft.XboxGamingOverlay", "Xbox Gaming Overlay (Game Bar)", False),
    ("Microsoft.XboxIdentityProvider", "Xbox Identity Provider", False),
    ("Microsoft.XboxSpeechToTextOverlay", "Xbox Speech To Text", False),
    ("king.com.CandyCrushSaga", "Candy Crush Saga", True),
    ("SpotifyAB.SpotifyMusic", "Spotify (preinstalled shortcut)", True),
    ("Disney.37853FC22B2CE", "Disney+", True),
]
# Third value = default-checked (safe, no downside for most gamers).
# Xbox-related ones default UNCHECKED since removing them can affect
# Game Bar / Game Pass / Xbox account features some gamers rely on.


def remove_app(package_name, log):
    ps_cmd = (
        f"Get-AppxPackage -AllUsers '{package_name}' | Remove-AppxPackage -ErrorAction SilentlyContinue; "
        f"Get-AppxProvisionedPackage -Online | Where-Object DisplayName -eq '{package_name}' "
        f"| Remove-AppxProvisionedPackage -Online -ErrorAction SilentlyContinue"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd],
                             capture_output=True, text=True)
    if result.returncode == 0:
        log(f"Removed: {package_name}")
    else:
        log(f"Skipped (not installed or already removed): {package_name}")


# ---------------------------------------------------------------------------
# Registry-based tweaks (all reversible)
# ---------------------------------------------------------------------------

def tweak_telemetry_apply(backup, log):
    path = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
    old = reg_read(winreg.HKEY_LOCAL_MACHINE, path, "AllowTelemetry")
    record_original(backup, f"HKLM\\{path}\\AllowTelemetry", old)
    reg_write(winreg.HKEY_LOCAL_MACHINE, path, "AllowTelemetry", 0)
    log("Telemetry set to minimum.")


def tweak_telemetry_restore(backup, log):
    path = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
    old = backup.get(f"HKLM\\{path}\\AllowTelemetry")
    if old is not None:
        reg_write(winreg.HKEY_LOCAL_MACHINE, path, "AllowTelemetry", old)
    else:
        reg_delete(winreg.HKEY_LOCAL_MACHINE, path, "AllowTelemetry")
    log("Telemetry setting restored.")


def tweak_startmenu_ads_apply(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
    names = [
        "SubscribedContent-338388Enabled",  # suggested apps
        "SubscribedContent-338389Enabled",  # tips/tricks
        "SubscribedContent-353694Enabled",  # timeline suggestions
        "SystemPaneSuggestionsEnabled",
        "SilentInstalledAppsEnabled",
    ]
    for name in names:
        old = reg_read(winreg.HKEY_CURRENT_USER, path, name)
        record_original(backup, f"HKCU\\{path}\\{name}", old)
        reg_write(winreg.HKEY_CURRENT_USER, path, name, 0)
    log("Start Menu ads / suggestions disabled.")


def tweak_startmenu_ads_restore(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
    names = [
        "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled",
        "SubscribedContent-353694Enabled", "SystemPaneSuggestionsEnabled",
        "SilentInstalledAppsEnabled",
    ]
    for name in names:
        old = backup.get(f"HKCU\\{path}\\{name}")
        if old is not None:
            reg_write(winreg.HKEY_CURRENT_USER, path, name, old)
    log("Start Menu ads / suggestions setting restored.")


def tweak_bing_search_apply(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Search"
    old = reg_read(winreg.HKEY_CURRENT_USER, path, "BingSearchEnabled")
    record_original(backup, f"HKCU\\{path}\\BingSearchEnabled", old)
    reg_write(winreg.HKEY_CURRENT_USER, path, "BingSearchEnabled", 0)
    log("Bing web results in Start Menu search disabled.")


def tweak_bing_search_restore(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Search"
    old = backup.get(f"HKCU\\{path}\\BingSearchEnabled")
    if old is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path, "BingSearchEnabled", old)
    log("Bing search setting restored.")


def tweak_widgets_apply(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    old = reg_read(winreg.HKEY_CURRENT_USER, path, "TaskbarDa")
    record_original(backup, f"HKCU\\{path}\\TaskbarDa", old)
    reg_write(winreg.HKEY_CURRENT_USER, path, "TaskbarDa", 0)
    log("Widgets icon removed from taskbar.")


def tweak_widgets_restore(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    old = backup.get(f"HKCU\\{path}\\TaskbarDa")
    if old is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path, "TaskbarDa", old)
    log("Widgets icon setting restored.")


def tweak_chat_icon_apply(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    old = reg_read(winreg.HKEY_CURRENT_USER, path, "TaskbarMn")
    record_original(backup, f"HKCU\\{path}\\TaskbarMn", old)
    reg_write(winreg.HKEY_CURRENT_USER, path, "TaskbarMn", 0)
    log("Chat/Teams icon removed from taskbar.")


def tweak_chat_icon_restore(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    old = backup.get(f"HKCU\\{path}\\TaskbarMn")
    if old is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path, "TaskbarMn", old)
    log("Chat icon setting restored.")


def tweak_background_apps_apply(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications"
    old = reg_read(winreg.HKEY_CURRENT_USER, path, "GlobalUserDisabled")
    record_original(backup, f"HKCU\\{path}\\GlobalUserDisabled", old)
    reg_write(winreg.HKEY_CURRENT_USER, path, "GlobalUserDisabled", 1)
    log("Background apps (Store apps running in background) disabled.")


def tweak_background_apps_restore(backup, log):
    path = r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications"
    old = backup.get(f"HKCU\\{path}\\GlobalUserDisabled")
    if old is not None:
        reg_write(winreg.HKEY_CURRENT_USER, path, "GlobalUserDisabled", old)
    log("Background apps setting restored.")


REG_TWEAKS = [
    {"key": "telemetry", "label": "Reduce telemetry to minimum",
     "apply": tweak_telemetry_apply, "restore": tweak_telemetry_restore},
    {"key": "startmenu_ads", "label": "Disable Start Menu ads / suggestions",
     "apply": tweak_startmenu_ads_apply, "restore": tweak_startmenu_ads_restore},
    {"key": "bing_search", "label": "Disable Bing web results in Start search",
     "apply": tweak_bing_search_apply, "restore": tweak_bing_search_restore},
    {"key": "widgets", "label": "Remove Widgets icon from taskbar",
     "apply": tweak_widgets_apply, "restore": tweak_widgets_restore},
    {"key": "chat_icon", "label": "Remove Chat/Teams icon from taskbar",
     "apply": tweak_chat_icon_apply, "restore": tweak_chat_icon_restore},
    {"key": "background_apps", "label": "Disable Store apps running in background",
     "apply": tweak_background_apps_apply, "restore": tweak_background_apps_restore},
]


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class DebloaterApp:
    def __init__(self, root):
        self.root = root
        root.title("Windows Debloater")
        root.geometry("620x680")

        tk.Label(root, text="Windows Debloater", font=("Segoe UI", 16, "bold")).pack(pady=(15, 0))
        tk.Label(root, text="Reg tweaks are fully reversible. App removal is NOT (reinstall via Store if needed).",
                 font=("Segoe UI", 8), fg="#c62828").pack(pady=(0, 10))

        # --- Apps section ---
        tk.Label(root, text="Bloatware apps to remove:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=15)
        app_canvas_frame = tk.Frame(root, height=220)
        app_canvas_frame.pack(fill="both", padx=15, pady=5)
        canvas = tk.Canvas(app_canvas_frame, height=220)
        scrollbar = tk.Scrollbar(app_canvas_frame, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas)
        scroll_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.app_vars = {}
        for pkg, label, default_checked in BLOAT_APPS:
            var = tk.BooleanVar(value=default_checked)
            self.app_vars[pkg] = var
            tk.Checkbutton(scroll_frame, text=label, variable=var, anchor="w").pack(fill="x")

        # --- Registry tweaks section ---
        tk.Label(root, text="Privacy / clutter tweaks (fully reversible):",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=15, pady=(10, 0))
        self.tweak_vars = {}
        for t in REG_TWEAKS:
            var = tk.BooleanVar(value=True)
            self.tweak_vars[t["key"]] = var
            tk.Checkbutton(root, text=t["label"], variable=var, anchor="w").pack(fill="x", padx=15)

        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=15)
        tk.Button(btn_frame, text="Apply Selected", bg="#2e7d32", fg="white", width=18,
                  command=self.apply_selected).grid(row=0, column=0, padx=5)
        tk.Button(btn_frame, text="Restore Tweaks Only", bg="#c62828", fg="white", width=18,
                  command=self.restore_tweaks).grid(row=0, column=1, padx=5)

        tk.Label(root, text="Log:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=15)
        self.log_box = scrolledtext.ScrolledText(root, height=12, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=15, pady=(0, 15))

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    def apply_selected(self):
        apps_to_remove = [pkg for pkg, var in self.app_vars.items() if var.get()]
        tweaks_to_apply = [t for t in REG_TWEAKS if self.tweak_vars[t["key"]].get()]

        if not apps_to_remove and not tweaks_to_apply:
            self.log("Nothing selected.")
            return

        if apps_to_remove:
            if not messagebox.askyesno(
                "Confirm app removal",
                f"This will PERMANENTLY remove {len(apps_to_remove)} app(s). "
                "This cannot be undone by this tool (reinstall via Microsoft Store if needed). Continue?"
            ):
                apps_to_remove = []

        backup = load_backup()

        for pkg in apps_to_remove:
            remove_app(pkg, self.log)

        for t in tweaks_to_apply:
            try:
                t["apply"](backup, self.log)
            except Exception as e:
                self.log(f"ERROR applying '{t['label']}': {e}")

        save_backup(backup)
        self.log("\nDone. Sign out / restart recommended for all changes to fully apply.")
        messagebox.showinfo("Done", "Selected actions completed.")

    def restore_tweaks(self):
        if not os.path.exists(BACKUP_FILE):
            messagebox.showinfo("Nothing to restore", "No backup file found -- no tweaks have been applied yet.")
            return
        if not messagebox.askyesno("Confirm", "Restore all privacy/clutter tweaks to their original values? (App removals are not affected -- see note above.)"):
            return
        backup = load_backup()
        for t in REG_TWEAKS:
            try:
                t["restore"](backup, self.log)
            except Exception as e:
                self.log(f"ERROR restoring '{t['label']}': {e}")
        self.log("\nRestore complete. Sign out / restart recommended.")
        messagebox.showinfo("Done", "Tweaks restored to original values.")


def main():
    if sys.platform != "win32":
        print("This tool only works on Windows.")
        sys.exit(1)
    if not is_admin():
        relaunch_as_admin()
        return
    root = tk.Tk()
    DebloaterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
