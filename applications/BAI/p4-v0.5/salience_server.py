"""Optional versioned local P4.3.1 view. Retrieval itself never loads a model."""
from argparse import ArgumentParser
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

from integration import SalienceApp, ROOT
from knowledge_server import Handler, HERE as PRIOR
from benchmark import run


class SalienceHandler(Handler):
    def permitted(self, mutation=False):
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        allowed = {f"127.0.0.1:{port}"}
        if port == 8779:
            allowed.add("127.0.0.1:18779")
        if len(hosts) == 1 and hosts[0] in allowed and (origins == [f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if self.path not in ("/","/salience.js","/api/benchmark"):
            return super().do_GET()
        if not self.permitted():
            return
        if self.path == "/api/benchmark":
            return self.json(200,self.server.metrics)
        if self.path == "/salience.js":
            return self.reply(200,(ROOT/"salience.js").read_bytes(),"text/javascript")
        html = (PRIOR/"index.html").read_text().replace("BAI P4.3","BAI P4.3.1")
        html = html.replace("</head>",'<script src="/salience.js" defer></script></head>')
        self.reply(200,html.encode(),"text/html")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--source-checkpoint",type=Path)
    parser.add_argument("--live",action="store_true")
    args = parser.parse_args()
    with (closing(SalienceApp(args.live,args.source_checkpoint)) as app,
          ThreadingHTTPServer(("127.0.0.1",8779),SalienceHandler) as server):
        server.app = app
        server.metrics = run()
        print("P4.3.1 http://127.0.0.1:8779/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
