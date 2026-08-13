"""
ClamAV Scanner GUI
-------------------
A desktop app that lets you scan folders/drives for malware using ClamAV
(a real, actively-maintained open-source antivirus engine), and quarantine
or delete anything it finds.

WHY CLAMAV AND NOT A CUSTOM SCANNER
  A hand-written malware scanner without a real, constantly-updated
  signature database would give you false confidence, not real protection.
  ClamAV has an actual threat-signature database maintained by Cisco Talos,
  updated multiple times a day. This app is a GUI wrapper around it.

IMPORTANT
  - Keep Windows Defender's real-time protection ON. This tool is an
    on-demand supplementary scanner, not a replacement for real-time
    protection. Running two real-time antivirus engines at once causes
    conflicts -- this app only scans when you click Scan, it does not
    run in the background.
  - "Quarantine" moves a flagged file into a locked-down local folder
    (renamed so it can't be double-clicked/executed) rather than deleting
    it, so you can review or restore false positives. "Delete" permanently
    removes the file.

SETUP (one-time)
  1. Download and install ClamAV for Windows (official, free):
     https://www.clamav.net/downloads
     During install, note the install folder (default:
     C:\\Program Files\\ClamAV)
  2. Open Command Prompt as Administrator and run once, to download the
     virus signature database:
       cd "C:\\Program Files\\ClamAV"
       freshclam.exe
     (This creates the database ClamAV needs to detect anything. Re-run
     this periodically -- the app has an "Update Signatures" button that
     does this for you.)
  3. pip install nothing extra needed -- this script only uses the
     Python standard library.

HOW TO RUN
  python clamav_scanner_gui.py
  (Run as Administrator so it can scan protected system folders and
  quarantine/delete files without permission errors.)
"""

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

# Common install locations for ClamAV on Windows
CLAMAV_CANDIDATE_DIRS = [
    r"C:\Program Files\ClamAV",
    r"C:\Program Files (x86)\ClamAV",
    r"C:\ClamAV",
]

QUARANTINE_DIR = os.path.join(os.path.expanduser("~"), "ClamAV_Quarantine")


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
# Locate ClamAV
# ---------------------------------------------------------------------------

def find_clamav_dir():
    for d in CLAMAV_CANDIDATE_DIRS:
        if os.path.exists(os.path.join(d, "clamscan.exe")):
            return d
    return None


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class ScannerApp:
    def __init__(self, root):
        self.root = root
        root.title("ClamAV Scanner")
        root.geometry("700x560")

        self.clamav_dir = find_clamav_dir()
        self.infected_files = []  # list of (path, threat_name)
        self.scanning = False

        header = tk.Frame(root)
        header.pack(fill="x", padx=15, pady=10)
        tk.Label(header, text="ClamAV Scanner", font=("Segoe UI", 16, "bold")).pack(side="left")

        status_text = f"ClamAV found: {self.clamav_dir}" if self.clamav_dir else "ClamAV NOT found -- see setup instructions in the script header"
        self.clamav_status = tk.Label(root, text=status_text,
                                       fg=("#2e7d32" if self.clamav_dir else "#c62828"),
                                       font=("Segoe UI", 9))
        self.clamav_status.pack(anchor="w", padx=15)

        path_frame = tk.Frame(root)
        path_frame.pack(fill="x", padx=15, pady=10)
        tk.Label(path_frame, text="Target:").pack(side="left")
        self.path_var = tk.StringVar(value=os.path.expanduser("~"))
        tk.Entry(path_frame, textvariable=self.path_var, width=55).pack(side="left", padx=5)
        tk.Button(path_frame, text="Browse Folder", command=self.browse_folder).pack(side="left", padx=3)
        tk.Button(path_frame, text="Whole Drive (C:)", command=lambda: self.path_var.set("C:\\")).pack(side="left", padx=3)

        btn_frame = tk.Frame(root)
        btn_frame.pack(fill="x", padx=15)
        self.scan_btn = tk.Button(btn_frame, text="Start Scan", bg="#2e7d32", fg="white", width=16,
                                   command=self.start_scan)
        self.scan_btn.pack(side="left", padx=3)
        tk.Button(btn_frame, text="Update Signatures", width=16, command=self.update_signatures).pack(side="left", padx=3)
        tk.Button(btn_frame, text="Open Quarantine Folder", width=20,
                  command=lambda: os.startfile(QUARANTINE_DIR) if os.path.exists(QUARANTINE_DIR) else messagebox.showinfo("Empty", "Quarantine folder is empty / doesn't exist yet.")).pack(side="left", padx=3)

        tk.Label(root, text="Scan Log:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=15, pady=(10, 0))
        self.log_box = scrolledtext.ScrolledText(root, height=14, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=15, pady=5)

        tk.Label(root, text="Infected files found:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=15)
        list_frame = tk.Frame(root)
        list_frame.pack(fill="both", padx=15, pady=(0, 10))
        self.infected_listbox = tk.Listbox(list_frame, height=6, selectmode="extended")
        self.infected_listbox.pack(side="left", fill="both", expand=True)
        scrollbar = tk.Scrollbar(list_frame, command=self.infected_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.infected_listbox.config(yscrollcommand=scrollbar.set)

        action_frame = tk.Frame(root)
        action_frame.pack(pady=(0, 10))
        tk.Button(action_frame, text="Quarantine Selected", bg="#f9a825", width=20,
                  command=self.quarantine_selected).pack(side="left", padx=5)
        tk.Button(action_frame, text="Delete Selected Permanently", bg="#c62828", fg="white", width=24,
                  command=self.delete_selected).pack(side="left", padx=5)

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.path_var.set(folder)

    def update_signatures(self):
        if not self.clamav_dir:
            messagebox.showerror("ClamAV not found", "Install ClamAV first -- see the setup instructions in the script header comment.")
            return
        self.log("Updating virus signature database (this can take a minute)...")

        def run():
            freshclam = os.path.join(self.clamav_dir, "freshclam.exe")
            try:
                result = subprocess.run([freshclam], capture_output=True, text=True)
                self.log(result.stdout)
                if result.returncode != 0:
                    self.log(result.stderr)
                self.log("Signature update finished.")
            except Exception as e:
                self.log(f"ERROR updating signatures: {e}")

        threading.Thread(target=run, daemon=True).start()

    def start_scan(self):
        if not self.clamav_dir:
            messagebox.showerror("ClamAV not found", "Install ClamAV first -- see the setup instructions in the script header comment.")
            return
        if self.scanning:
            return
        target = self.path_var.get().strip()
        if not os.path.exists(target):
            messagebox.showerror("Invalid path", "That folder/drive doesn't exist.")
            return

        self.scanning = True
        self.scan_btn.config(state="disabled", text="Scanning...")
        self.infected_files.clear()
        self.infected_listbox.delete(0, "end")
        self.log(f"\n--- Starting scan of {target} ---")
        threading.Thread(target=self._scan_worker, args=(target,), daemon=True).start()

    def _scan_worker(self, target):
        clamscan = os.path.join(self.clamav_dir, "clamscan.exe")
        try:
            process = subprocess.Popen(
                [clamscan, "-r", "--infected", "--stdout", target],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
            for line in process.stdout:
                line = line.rstrip()
                if not line:
                    continue
                self.root.after(0, self.log, line)
                if line.endswith("FOUND"):
                    # Format: "C:\path\to\file.exe: Threat.Name.Here FOUND"
                    path_part, rest = line.rsplit(":", 1)
                    threat_name = rest.strip().rsplit(" ", 1)[0]
                    self.infected_files.append((path_part.strip(), threat_name))
                    self.root.after(0, self.infected_listbox.insert, "end", f"{threat_name}  ->  {path_part.strip()}")
            process.wait()
            self.root.after(0, self.log, f"\n--- Scan complete. {len(self.infected_files)} infected file(s) found. ---")
        except Exception as e:
            self.root.after(0, self.log, f"ERROR during scan: {e}")
        finally:
            self.scanning = False
            self.root.after(0, lambda: self.scan_btn.config(state="normal", text="Start Scan"))

    def _get_selected_paths(self):
        selected_indices = self.infected_listbox.curselection()
        if not selected_indices:
            messagebox.showinfo("Nothing selected", "Select one or more infected files from the list first.")
            return []
        return [self.infected_files[i][0] for i in selected_indices]

    def quarantine_selected(self):
        paths = self._get_selected_paths()
        if not paths:
            return
        os.makedirs(QUARANTINE_DIR, exist_ok=True)
        for path in paths:
            try:
                base = os.path.basename(path)
                dest = os.path.join(QUARANTINE_DIR, base + ".quarantined")
                shutil.move(path, dest)
                self.log(f"Quarantined: {path} -> {dest}")
            except Exception as e:
                self.log(f"ERROR quarantining {path}: {e}")
        messagebox.showinfo("Done", "Selected files moved to quarantine.")

    def delete_selected(self):
        paths = self._get_selected_paths()
        if not paths:
            return
        if not messagebox.askyesno("Confirm permanent delete",
                                    f"Permanently delete {len(paths)} file(s)? This cannot be undone."):
            return
        for path in paths:
            try:
                os.remove(path)
                self.log(f"Deleted: {path}")
            except Exception as e:
                self.log(f"ERROR deleting {path}: {e}")
        messagebox.showinfo("Done", "Selected files deleted.")


def main():
    if sys.platform != "win32":
        print("This tool only works on Windows.")
        sys.exit(1)
    if not is_admin():
        relaunch_as_admin()
        return
    root = tk.Tk()
    ScannerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
