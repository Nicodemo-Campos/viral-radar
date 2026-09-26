from __future__ import annotations

import asyncio
import stat
import textwrap
from datetime import datetime, timezone
from pathlib import Path

from app.ai.embedded import EmbeddedAIProvider
from app.ai.llama_runtime import stop_global_runtime
from app.config import Settings
from app.domain.models import ContentItem
from app.profiles.models import SearchProfile


def _fake_server(tmp_path: Path) -> Path:
    script = tmp_path / "llama-server"

    server_source = """#!/usr/bin/env python3
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

args = sys.argv[1:]
port = int(args[args.index("--port") + 1])
counter = {"posts": 0}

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

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        payload = json.loads(raw or b"{}")

        if self.path != "/v1/chat/completions":
            self.send_response(404)
            self.end_headers()
            return

        assert payload["response_format"]["type"] == "json_object"
        assert "json_schema" in payload
        assert payload["chat_template_kwargs"]["enable_thinking"] is False

        counter["posts"] += 1

        if counter["posts"] == 1:
            content = (
                '{"is_relevant":true,'
                '"niche_score":85,'
                '"topic":"Minecraft",'
                '"keywords":["minecraft'
            )
            finish = "length"
        else:
            content = json.dumps({
                "is_relevant": True,
                "niche_score": 85,
                "topic": "Minecraft",
                "subtopic": "Redstone",
                "content_format": "tutorial",
                "hook_type": "demostración",
                "why_relevant": "Contenido directamente relacionado con Minecraft.",
                "rejection_reason": "",
                "detected_meaning": "Tutorial de redstone en Minecraft.",
                "keywords": ["minecraft", "redstone"],
            })
            finish = "stop"

        body = json.dumps({
            "choices": [{
                "finish_reason": finish,
                "message": {
                    "content": content,
                },
            }],
        }).encode()

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

HTTPServer(("127.0.0.1", port), Handler).serve_forever()
"""

    script.write_text(
        textwrap.dedent(server_source),
        encoding="utf-8",
    )
    script.chmod(
        script.stat().st_mode
        | stat.S_IEXEC
    )
    return script


def test_embedded_recovers_from_truncated_json(
    tmp_path: Path,
):
    server = _fake_server(tmp_path)
    model = tmp_path / "qwen.gguf"
    model.write_bytes(b"GGUF-test")

    settings = Settings(
        youtube_api_key="",
        ollama_base_url="http://localhost:11434",
        ollama_model="gemma3:4b",
        db_path=tmp_path / "test.db",
        ai_provider="embedded",
        embedded_runtime_path=str(server),
        embedded_model_path=str(model),
        embedded_ctx_size=2048,
        embedded_threads=0,
        embedded_gpu_layers="0",
    )

    provider = EmbeddedAIProvider(settings)

    item = ContentItem(
        platform="youtube",
        external_id="abc",
        url="https://youtube.com/watch?v=abc",
        title="Minecraft Redstone Door",
        description="A redstone tutorial.",
        channel_id="channel",
        channel_title="Builder",
        published_at=datetime.now(timezone.utc),
        duration_seconds=30,
        views=1000,
        likes=100,
        comments=10,
    )

    profile = SearchProfile(
        name="minecraft",
        description="Minecraft content",
        search_queries=["minecraft"],
        topic_signals=["minecraft", "redstone"],
        min_views=0,
        viral_score_min=0,
        niche_score_min=0,
    )

    try:
        result = asyncio.run(
            provider.analyze_relevance(
                item,
                profile,
            )
        )
    finally:
        stop_global_runtime()

    assert result.is_relevant is True
    assert result.niche_score == 85
    assert result.topic == "Minecraft"
