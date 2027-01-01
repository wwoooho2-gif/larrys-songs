# Larry's Songs — Windows Installation & Running Guide

This guide is for Windows users who want to run **Larry's Songs** locally on their PC.

---

## Option A: One-file EXE (easiest — nothing to install)

You don't need Python, FFmpeg, yt-dlp, or Node.js installed.

1. Download **[`LarrysSongs.exe`](https://github.com/wwoooho2-gif/larrys-songs/releases/latest/download/LarrysSongs.exe)**
   from the [latest release](https://github.com/wwoooho2-gif/larrys-songs/releases/latest)
   (or from the `LarrysSongs-Windows-x64` artifact of the latest
   [Build and Release](https://github.com/wwoooho2-gif/larrys-songs/actions/workflows/release.yml) run).
2. Save it anywhere (e.g. your Desktop) and **double-click `LarrysSongs.exe`**.
3. It starts the local server and opens <http://127.0.0.1:8765> in your browser automatically.
4. Keep the black console window open while you use it; close it to stop the server.

Everything (`yt-dlp`, `ffmpeg`, `node.exe`, and the web UI) is bundled inside the single
EXE. Downloads go to your browser's **Downloads** folder and cache goes to
`%LOCALAPPDATA%\LarrysSongs`.

> If Windows SmartScreen warns about an unsigned app, choose **More info → Run anyway**
> (the EXE is built by the public GitHub Actions workflow in this repo).

---

## Option B: Run from source with Python

### Prerequisites (What you need on Windows)

Larry's Songs runs as a local Python web server that uses `yt-dlp` and `ffmpeg` to download and tag audio. You will need:

1. **Python 3.10 or newer** (download from [python.org](https://www.python.org/downloads/)).
   > ⚠️ **Important during installation:** Check the box at the bottom of the installer that says **"Add Python to PATH"** before clicking Install Now.
2. **Git** (optional, or you can just download the ZIP from GitHub).
3. **FFmpeg** (required by yt-dlp to encode MP3s).

---

## Step 1: Install FFmpeg on Windows

1. Download a static Windows build of FFmpeg (for example, from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip) or yt-dlp's official builds).
2. Extract the zip folder (e.g., to `C:\ffmpeg`).
3. Add FFmpeg to your Windows Environment Variables (PATH):
   - Press the Windows Key, type **Environment Variables**, and click **Edit the system environment variables**.
   - Click the **Environment Variables...** button.
   - Under **System variables**, select `Path` and click **Edit**.
   - Click **New** and paste the path to your ffmpeg `bin` folder (e.g., `C:\ffmpeg\bin`).
   - Click **OK** on all windows.
4. Verify it works: open Command Prompt or PowerShell and type:
   ```cmd
   ffmpeg -version
   ```

---

## Step 2: Download Larry's Songs

### Option A: Using Git
Open Command Prompt or PowerShell and clone the repository:
```cmd
git clone https://github.com/wwoooho2-gif/larrys-songs.git
cd larrys-songs
```

### Option B: Download ZIP
1. Go to [github.com/wwoooho2-gif/larrys-songs](https://github.com/wwoooho2-gif/larrys-songs).
2. Click the green **Code** button and select **Download ZIP**.
3. Extract the ZIP file into a folder on your computer (e.g., `C:\Users\YourName\Documents\larrys-songs`).
4. Open Command Prompt (`cmd`) or PowerShell in that folder.

---

## Step 3: Install Python Dependencies (`yt-dlp`)

Larry's Songs requires `yt-dlp`. Install it using Python's package manager (`pip`):

```cmd
python -m pip install --upgrade pip yt-dlp
```

---

## Step 4: Run Larry's Songs

1. Open Command Prompt or PowerShell inside your `larrys-songs` folder.
2. Run the server:
   ```cmd
   python server.py
   ```
3. You will see output like:
   ```text
     Larry's Songs is running
     -> http://127.0.0.1:8765
     cache: C:\Users\YourName\AppData\Local\LarrysSongs
     Press Ctrl+C to stop.
   ```
4. **Open your web browser** (Chrome, Edge, Firefox) and go to:
   **`http://127.0.0.1:8765`**

---

## Step 5: (Optional) Create a Double-Click Windows Shortcut (`.bat` file)

So you don't have to type commands every time:

1. Open Notepad in your `larrys-songs` folder.
2. Paste the following lines:
   ```bat
   @echo off
   title Larry's Songs
   cd /d "%~dp0"
   start http://127.0.0.1:8765
   python server.py
   pause
   ```
3. Click **File > Save As**, set **Save as type** to **All Files (*.*)**, and name it **`run.bat`**.
4. Now you can just **double-click `run.bat`** whenever you want to start Larry's Songs!

---

## Tips & Troubleshooting

- **Keep the terminal/command window open:** Closing the black command window stops the server. Closing only your browser tab leaves the server running in the background.
- **Port already in use:** If port `8765` is busy, you can run on a different port using environment variables in PowerShell:
  ```powershell
  $env:LARRYS_SONGS_PORT="8766"
  python server.py
  ```
- **Updating yt-dlp:** YouTube frequently updates their player. If downloads ever fail, update yt-dlp with:
  ```cmd
  python -m pip install --upgrade yt-dlp
  ```
- **Downloads location:** Downloaded MP3s and ZIP files go straight to your browser's standard **Downloads** folder.

---

## Option C: Run with npm (if you have Node.js installed)

Alternative to Option B; still requires Python 3, yt-dlp and FFmpeg.

1. Install **Node.js LTS** from [nodejs.org](https://nodejs.org/), plus Python 3, yt-dlp and FFmpeg (Steps 1 & 3 above).
2. Clone or download the repo as in Step 2, then open PowerShell in the `larrys-songs` folder.
3. Run:
   ```cmd
   npm install
   npm start
   ```
   Or install globally so you can launch it from anywhere:
   ```cmd
   npm install -g .
   larrys-songs
   ```
4. It starts the server and opens `http://127.0.0.1:8765` in your browser.
