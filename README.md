# Windows Gaming & System Tools

Three small, source-visible Windows desktop apps:

| Tool | What it does |
|---|---|
| `gaming_latency_tweaker.py` | Applies known Windows/network tweaks to reduce input lag |
| `fortnite_ping_overlay.py` | Floating always-on-top window showing live ping to your Fortnite server |
| `clamav_scanner_gui.py` | GUI wrapper around the real ClamAV antivirus engine — scan, quarantine, delete |
| `windows_debloater.py` | Removes common bloatware apps and disables telemetry/ads, with backup/restore |

All four are single-file Python scripts. No compiled binaries are included in this repo — you run the source directly, so you (or anyone reviewing it) can read exactly what each one does before granting it admin rights.

---

## Why you should read this before running any of them as Administrator

Every tool here needs Administrator privileges because they edit the registry, uninstall apps, or delete files. That's a lot of trust to hand any script. Here's what to know:

- **No network calls, no telemetry, no obfuscation.** Search each file for `requests`, `urllib`, `socket`, or `http` — the only networking that exists is the ping overlay pinging a host *you* specify, and ClamAV's own `freshclam` signature updater (which talks to ClamAV's official servers, not anything of mine).
- **Nothing is hidden or minified.** Every line is plain, commented Python. If you don't read Python, ask someone who does to skim it — it should take a few minutes.
- **If you got a compiled `.exe` version of these from somewhere, prefer the `.py` source instead**, or compile it yourself with PyInstaller so you know exactly what went in.

### A note on antivirus false positives
If you (or anyone you share these with) compiles these to `.exe` with PyInstaller, expect Windows SmartScreen and possibly some antivirus engines to flag the result as "unrecognized" or even a false-positive detection. This is extremely common for small, unsigned tools that request admin rights and edit the registry — it is not a sign anything is actually wrong, but it will look alarming. Signing the executable with a code-signing certificate removes this warning but costs money and isn't required to use the tools safely.

---

## Requirements (all tools)

- Windows 10 or 11
- Python 3.8+ — [python.org/downloads](https://www.python.org/downloads/) (check "Add to PATH" during install)
- Run each script as **Administrator** (right-click Command Prompt → *Run as administrator*, then `python <script>.py`)

---

## 1. Gaming Latency Tweaker

```
python gaming_latency_tweaker.py
```

Applies a checklist of reversible Windows tweaks aimed at reducing input lag:

| Tweak | What it changes |
|---|---|
| Power Plan → High Performance | Stops the CPU from downclocking during light load |
| Disable Fullscreen Optimizations | Reduces frame presentation delay in fullscreen games |
| Disable Xbox Game Bar / Game DVR | Removes background capture overhead |
| Disable mouse pointer acceleration | Removes "Enhance Pointer Precision" for raw 1:1 mouse movement |
| Disable Nagle's Algorithm | Reduces small-packet network delay (mainly helps fast-paced online games) |
| System Responsiveness + Games task priority | Tells Windows to prioritize game threads/GPU work |

**Every change is backed up first** to `tweaker_backup.json` (created next to the script). Click **Restore Defaults** at any time to revert everything to how it was before.

Some tweaks (mouse acceleration, Nagle's algorithm) need a sign-out or restart to fully apply — the app tells you when.

---

## 2. Fortnite Ping Overlay

```
pip install psutil
python fortnite_ping_overlay.py
```

A small draggable, always-on-top window showing live ping while you play.

**This is not a true in-game overlay.** Rendering text inside a game's own window (like Discord's overlay) requires injecting code into the game process — the same technique cheats use — and this tool deliberately does not do that. Instead it's a separate floating window that sits on top of a windowed/borderless game.

- Click **Auto-Detect** once you're in a match — it reads Fortnite's active network connections via `psutil` and pings the most likely server IP.
- Or use **Manual IP** to enter a target yourself.
- Color-coded: green (<40ms), yellow (40–80ms), red (>80ms).

**Caveat:** some game servers (including many on AWS, which Epic uses) block ICMP ping replies even when the real connection is fine. Persistent "no reply" doesn't necessarily mean anything is wrong — cross-check against Fortnite's own in-game ping counter (pause menu, bottom right), which measures real game-protocol latency and is more reliable than any external tool can be.

---

## 3. ClamAV Scanner GUI

```
python clamav_scanner_gui.py
```

A GUI wrapper around **ClamAV**, a real open-source antivirus engine with a signature database maintained by Cisco Talos — not a custom-written detector. On-demand scanning only; it does not run in the background.

### One-time setup
1. Install ClamAV for Windows: [clamav.net/downloads](https://www.clamav.net/downloads)
2. Open Command Prompt as Administrator:
   ```
   cd "C:\Program Files\ClamAV"
   freshclam.exe
   ```
   This downloads the signature database. Without it, the scanner has nothing to detect against. Re-run periodically, or use the **Update Signatures** button in the app.

### Usage
- Pick a folder or **Whole Drive (C:)**, click **Start Scan**.
- Infected files appear in a list as they're found.
- Select any and choose:
  - **Quarantine** — moves the file to `~/ClamAV_Quarantine`, renamed so it can't be double-clicked. Reversible — just move it back.
  - **Delete Permanently** — cannot be undone.

**Keep Windows Defender's real-time protection on.** This tool is a supplementary on-demand scanner, not a replacement — running two real-time AV engines simultaneously causes conflicts, which is why this only scans when you click the button.

---

## 4. Windows Debloater

```
python windows_debloater.py
```

Removes common preinstalled bloatware apps and disables telemetry/ads/clutter.

### Important limitation
- **Registry tweaks are fully reversible** — backed up to `debloater_backup.json`, restore anytime with **Restore Tweaks Only**.
- **App removal is NOT reversible by this tool.** Once uninstalled, getting an app back means reinstalling it from the Microsoft Store. Leave a box unchecked if unsure.

### What it can remove
Scrollable checklist including News, Weather, Solitaire, Candy Crush, Feedback Hub, and similar. Xbox-related apps (Xbox App, Game Bar, Xbox Identity Provider, etc.) are **unchecked by default** since removing them can affect Game Pass / Game Bar features some users rely on — only check those if you don't use them.

### What it can tweak (all reversible)
- Reduce telemetry to minimum
- Disable Start Menu ads/suggestions
- Disable Bing web results in Start search
- Remove Widgets icon from taskbar
- Remove Chat/Teams icon from taskbar
- Disable Store apps running in background

Removal uses Microsoft's own `Remove-AppxPackage` / `Remove-AppxProvisionedPackage` PowerShell cmdlets — the same mechanism Windows itself uses, nothing third-party.

---

## License / sharing

These are provided as-is, for personal use and modification. If you share them further, keep the source visible (don't distribute a stripped/obfuscated `.exe` without the matching `.py`) so anyone running them as Administrator can verify what they do first.
