from __future__ import annotations

import stat
import textwrap
from pathlib import Path

from app.ai.hardware import detect_hardware
from app.ai.llama_runtime import (
    EmbeddedRuntimeConfig,
    LlamaServerManager,
    embedded_model_identity,
    resolve_gguf_model,
)
from app.config import AppPreferences, SettingsStore


def _fake_server(tmp_path: Path) -> Path:
    script = tmp_path / "llama-server"
    script.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env python3
            import json
            import sys
            from http.server import BaseHTTPRequestHandler, HTTPServer

            args = sys.argv[1:]
            port = int(args[args.index("--port") + 1])

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_GET(self):
                    if self.path == "/health":
                        body = json.dumps({"status": "ok"}).encode()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    self.send_response(404)
                    self.end_headers()

            HTTPServer(("127.0.0.1", port), Handler).serve_forever()
            """
        ),
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_settings_persist_embedded(tmp_path: Path):
    store = SettingsStore(tmp_path / "config")
    prefs = AppPreferences(
        ai_provider="embedded",
        embedded_runtime_path="runtime/llama-server.exe",
        embedded_model_path="models/model.gguf",
        embedded_ctx_size=8192,
        embedded_threads=6,
        embedded_gpu_layers="auto",
    )
    store.save_preferences(prefs)
    loaded = store.load_preferences()

    assert loaded.ai_provider == "embedded"
    assert loaded.embedded_model_path == "models/model.gguf"
    assert loaded.embedded_ctx_size == 8192
    assert loaded.embedded_threads == 6


def test_runtime_manager_fake_server(tmp_path: Path):
    server = _fake_server(tmp_path)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF-test")

    config = EmbeddedRuntimeConfig(
        server_path=server,
        model_path=model,
        ctx_size=2048,
        gpu_layers="0",
        startup_timeout=8,
    )
    manager = LlamaServerManager(config)

    try:
        base_url = manager.ensure_started()
        assert base_url.startswith("http://127.0.0.1:")
        assert manager.is_running()
    finally:
        manager.stop()

    assert not manager.is_running()


def test_resolver_identity_hardware(tmp_path: Path):
    model = tmp_path / "abc.gguf"
    model.write_bytes(b"GGUF")

    assert resolve_gguf_model(str(model)) == model.resolve()

    identity = embedded_model_identity(model)
    assert "abc.gguf" in identity

    hardware = detect_hardware()
    assert hardware.cpu_threads >= 1
