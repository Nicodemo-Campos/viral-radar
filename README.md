# Viral Radar

Desktop app for discovering emerging YouTube Shorts opportunities with trend analysis, niche scoring and optional local AI.

## Current status

Viral Radar is currently in the **0.15.x** development line, focused on Windows packaging, first-run setup and release hardening.

### Main features

- YouTube Shorts discovery with local SQLite cache
- Viral, niche and opportunity scoring
- Snapshot-based velocity and acceleration tracking
- Desktop GUI built with PySide6
- Profile editor for multiple niches
- Optional external Ollama support
- Optional integrated GGUF inference through llama.cpp
- Windows installer flow with user data stored under LocalAppData
- YouTube API key stored outside the executable

## Privacy and local data

The repository intentionally excludes local/private data such as:

- `.env`
- YouTube API credentials
- SQLite databases
- downloaded GGUF models
- llama.cpp runtime binaries
- logs and backups
- virtual environments
- generated EXE/installer output

## Development

Python 3.13 is currently used during development.

The Windows release is built with PyInstaller and packaged with Inno Setup.

## License

No project license has been selected yet.
