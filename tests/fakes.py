"""Stand-ins for paid or heavy services. Everything else in the tests is the real code."""

import json
import re
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

from reportlab.pdfgen import canvas


def make_pdf(*pages: str) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in pages:
        for row, line in enumerate(text.split("\n")):
            pdf.drawString(72, 720 - row * 16, line)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def words(text):
    return re.findall(r"\w+", text.lower())


class FakeEmbedder:
    """Texts that share words get similar vectors."""

    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.001] * 384
            for word in words(text):
                vector[zlib.crc32(word.encode()) % 384] += 1.0
            vectors.append(vector)
        return vectors


class FakeReranker:
    error = None

    def score(self, query, texts):
        if self.error:
            raise self.error
        wanted = set(words(query))
        return [float(len(wanted & set(words(text)))) for text in texts]


class FakeOcr:
    text = "SCANNED LEASE. The monthly rent is 900 dollars."

    def __init__(self):
        self.calls = 0

    def __call__(self, image):
        self.calls += 1
        return self.text


class FakeAI:
    """A local HTTP server that speaks enough of the OpenAI API to test the real client."""

    def __init__(self):
        self.requests = []
        self.replies = {}  # by schema name, or "text": a value, or a function of the prompt
        self.script = []  # used in order before anything else
        self.error = None  # (status, code) for every request
        self.model_errors = {}  # the same, for one model
        self.headers = {}
        self.models = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
        self.break_stream = False
        self.audio = []
        self.web_pages = []  # what the browser tool opens
        self.transcript = " What is the rent? "
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args):
                pass

            def reply(self, status, body, kind="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                for name, value in fake.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                rows = [
                    {"id": m, "object": "model", "created": 0, "owned_by": "x"} for m in fake.models
                ]
                self.reply(200, {"object": "list", "data": rows})

            def do_POST(self):
                if self.path.endswith("/audio/transcriptions"):
                    fake.audio.append(self.rfile.read(int(self.headers["Content-Length"])))
                    if fake.error:
                        code = fake.error[1]
                        return self.reply(fake.error[0], {"error": {"message": code, "code": code}})
                    return self.reply(200, {"text": fake.transcript})
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(request)
                scripted = fake.script.pop(0) if fake.script else None
                error = scripted if isinstance(scripted, tuple) else None
                error = error or fake.error or fake.model_errors.get(request["model"])
                if error:
                    status, code = error
                    return self.reply(status, {"error": {"message": code, "code": code}})
                text = scripted if isinstance(scripted, str) else fake.content(request)
                usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
                base = {"id": "1", "created": 0, "model": request["model"]}
                if not request.get("stream"):
                    message = {"role": "assistant", "content": text}
                    if any(t["type"] == "browser_search" for t in request.get("tools", [])):
                        opened = {"results": fake.web_pages}
                        message["executed_tools"] = [
                            {
                                "name": "browser.search",
                                "search_results": {"results": [{"url": "x"}]},
                            },
                            {"name": "browser.open", "search_results": opened},
                        ]
                    choice = {"index": 0, "finish_reason": "stop", "message": message}
                    return self.reply(
                        200,
                        {**base, "object": "chat.completion", "choices": [choice], "usage": usage},
                    )
                pieces = [text[i : i + 7] for i in range(0, len(text), 7)]
                if fake.break_stream:
                    pieces = pieces[:1]
                lines = [
                    {
                        **base,
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "finish_reason": None, "delta": {"content": p}}],
                    }
                    for p in pieces
                ]
                if fake.break_stream:
                    lines.append({"error": {"message": "lost", "code": "server_error"}})
                else:
                    lines.append(
                        {**base, "object": "chat.completion.chunk", "choices": [], "usage": usage}
                    )
                body = "".join(f"data: {json.dumps(line)}\n\n" for line in lines)
                self.reply(200, (body + "data: [DONE]\n\n").encode(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def content(self, request):
        name = request.get("response_format", {}).get("json_schema", {}).get("name", "text")
        reply = self.replies.get(name, "ANSWER [S1]")
        if callable(reply):
            reply = reply(prompt(request))
        return reply if isinstance(reply, str) else json.dumps(reply)

    def plan(self, *steps, reply="", question="standalone question"):
        self.replies["Plan"] = {
            "standalone_question": question,
            "reply": reply,
            "steps": [
                {"query": question, "documents": [], "depends_on": [], **step} for step in steps
            ],
        }

    def prompts(self, schema="text"):
        return [
            prompt(request)
            for request in self.requests
            if request.get("response_format", {}).get("json_schema", {}).get("name", "text")
            == schema
        ]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def prompt(request):
    return "\n".join(message["content"] for message in request["messages"])
