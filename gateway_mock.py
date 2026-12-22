"""Loopback-only mock OpenAI-compatible gateway used for isolated tests.
No upstream inference and no real work. Do not deploy as a live provider.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, time, uuid
MAX_BODY=65536
class MockHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,payload):
        body=json.dumps(payload,ensure_ascii=False).encode()
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)
    def do_POST(self):
        if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}:
            return self.reply(403,{"error":{"message":"Local access only"}})
        if self.path!="/v1/chat/completions":
            return self.reply(404,{"error":{"message":"Not found"}})
        auth=self.headers.get("Authorization","")
        if not auth.startswith("Bearer "):return self.reply(401,{"error":{"message":"Invalid local key"}})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=MAX_BODY:return self.reply(413,{"error":{"message":"Invalid request size"}})
            content=json.loads(self.rfile.read(size))
            if not isinstance(content,dict):raise ValueError()
            model=content.get("model")
            if not isinstance(model,str) or model not in {"codex/mock","gemini/mock","claude/mock","ollama/mock"}:
                return self.reply(400,{"error":{"message":"Only explicit mock model routes supported"}})
            if not isinstance(content.get("messages"),list):raise ValueError()
        except (ValueError,TypeError,UnicodeError):
            return self.reply(400,{"error":{"message":"Invalid JSON request"}})
        decision=self.server.keys.authorize(auth[7:],model)
        if not decision["ok"]:
            status={"invalid_key":401,"scope_denied":403,"rate_limited":429}.get(decision["reason"],400)
            return self.reply(status,{"error":{"message":decision["reason"]}})
        self.reply(200,{"id":"mock-"+uuid.uuid4().hex,"object":"chat.completion","created":int(time.time()),"model":model,"choices":[{"index":0,"message":{"role":"assistant","content":"MOCK ONLY: no upstream model was called."},"finish_reason":"stop"}],"usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0},"jarvis_mock":True})
def create_mock_server(keys,port=0):
    s=ThreadingHTTPServer(("127.0.0.1",port),MockHandler);s.keys=keys;return s
