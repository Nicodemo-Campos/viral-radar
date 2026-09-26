# Viral Radar

Desktop app for discovering emerging YouTube Shorts opportunities with trend scoring, niche relevance and optional local AI.

Current version: **V0.15.3**

## What it does

Viral Radar discovers candidate videos from YouTube, stores metric snapshots in SQLite, calculates viral/trend signals and optionally uses local AI to estimate niche relevance.

Main capabilities:

- YouTube discovery with quota-safe local caching.
- Viral, Live Viral, Niche and Opportunity scores.
- Snapshot-based real velocity and acceleration.
- Desktop GUI with filters, scheduler, session history and video detail charts.
- Editable niche profiles stored as YAML.
- AI provider abstraction with external Ollama or integrated GGUF via llama.cpp.
- Intelligent semantic-analysis cache separated by provider/model/profile/prompt fingerprint.
- Diagnostics, rotating logs and SQLite backups.
- Windows packaging with PyInstaller + Inno Setup.
- Optional Qwen3 1.7B GGUF download; the model is not bundled in the installer.

## Security and local data

The release build does **not** embed a YouTube API key.

On Windows, the API key is stored in **Windows Credential Manager**. It is not written to:

- the executable,
- the installer,
- `.env`,
- `settings.json`,
- or `viral.db`.

Mutable application data lives under:

```text
%LOCALAPPDATA%\ViralRadar\
├── settings.json
├── data\viral.db
├── profiles\
├── models\
├── logs\
└── backups\
```

## Development

Python 3.12+ is supported.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pip install -r requirements-gui.txt
pip install -r requirements-v0.11.txt
```

For development-only environment variables:

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and add your own YouTube API key if you want to run the source version without using the GUI settings flow.

Run the GUI:

```powershell
python run_gui.py
```

Run tests:

```powershell
pytest -q
```

## Windows build

Build the application:

```powershell
.\BUILD_EXE.cmd
```

Build the Inno Setup installer:

```powershell
.\BUILD_INSTALLER.cmd
```

Or build both:

```powershell
.\BUILD_ALL.cmd
```

The build audit rejects accidental inclusion of `.env`, `settings.json`, `viral.db` and GGUF model files.

## Integrated AI

The Windows installer may include the llama.cpp runtime, but **does not bundle the GGUF model**.

From Viral Radar settings the user can optionally download the recommended Qwen3 1.7B Q4_K_M model. Downloads use a temporary `.part` file and SHA-256 verification before the final GGUF is activated.

External Ollama remains supported.

## Project status

V0.15.3 is the stable Windows packaging/API-persistence baseline.

Work toward **V0.16 Release Candidate** has started with a guided three-step
first-run wizard: verify YouTube, choose/configure local AI, and review the
initial setup before entering the app.

The remaining V0.16 work is focused on hardening, automated checks and
clean-machine testing rather than major new features.
