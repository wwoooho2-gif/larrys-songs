#!/usr/bin/env node
/**
 * Larry's Songs — tiny Node launcher for the local Python server.
 *
 * Usage:
 *   npx .                     (from a clone)
 *   larrys-songs              (after npm install -g .)
 *   PORT=9876 larrys-songs
 *   LARRYS_SONGS_PORT=9876 larrys-songs
 *
 * Requires Python 3, yt-dlp and ffmpeg on PATH.
 */
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

const repoRoot = path.join(__dirname, '..');
const serverPath = path.join(repoRoot, 'server.py');

if (!fs.existsSync(serverPath)) {
  console.error("Error: server.py not found at", serverPath);
  process.exit(1);
}

const port = process.env.LARRYS_SONGS_PORT || process.env.PORT || '8765';
const host = process.env.LARRYS_SONGS_HOST || '127.0.0.1';
const url = `http://${host === '0.0.0.0' ? '127.0.0.1' : host}:${port}`;

// Try python3 first (Linux/macOS), then python (Windows / some setups).
const candidates = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];

function launch(index) {
  if (index >= candidates.length) {
    console.error('Error: Python 3 not found. Install Python from https://www.python.org/downloads/');
    console.error('and make sure it is on your PATH.');
    process.exit(1);
  }
  const child = spawn(candidates[index], [serverPath], {
    stdio: ['inherit', 'pipe', 'pipe'],
    env: { ...process.env },
  });

  let opened = false;
  child.stdout.on('data', (chunk) => {
    process.stdout.write(chunk);
    if (!opened && /Larry's Songs is running/i.test(String(chunk))) {
      opened = true;
      const openCmd = process.platform === 'win32' ? 'start' : process.platform === 'darwin' ? 'open' : 'xdg-open';
      const opener = spawn(openCmd, process.platform === 'win32' ? ['', url] : [url], {
        shell: process.platform === 'win32',
        stdio: 'ignore',
        detached: true,
      });
      opener.on('error', () => {});
      opener.unref();
      console.log(`Opening ${url} in your browser...`);
    }
  });
  child.stderr.on('data', (chunk) => process.stderr.write(chunk));
  child.on('error', () => launch(index + 1));
  child.on('close', (code) => process.exit(code || 0));
}

console.log("Starting Larry's Songs...");
launch(0);
