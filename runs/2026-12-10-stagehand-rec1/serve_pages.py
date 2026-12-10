"""The trial's offline world: MiniWoB++ v1.1's static pages (and the smoke page) on http://127.0.0.1:8000.

    python -I serve_miniwob.py <html root> <smoke.html> <rewards.jsonl> <pages dir> [port]

Copied from runs/2026-12-10-browser-use-rec1/serve_miniwob.py (the same MiniWoB++ pages and changes), plus
/pages/<name>.html: the Stagehand run's own local pages (WebVoyager-style shop, recipe and search pages), served as
committed.

Serves <html root> (miniwob-plusplus a7658beb, miniwob/html: core/, common/, miniwob/<task>.html) read-only, and
/smoke.html. Each /miniwob/<task>.html gets one script before </body>, so a page is a fixed problem that waits for the
agent instead of MiniWoB's 10-second RL episodes:

- `Math.seedrandom(<task name>)` right before the problem is made: the same page, the same problem, in every trial
  and after every reload (MiniWoB's genProblem draws from Math.random; core.js ships seedrandom);
- `core.EPISODE_MAX_TIME` one hour (the page's own value, 10 s or email-inbox's 30 s, would end the episode with
  reward -1 while the model is still thinking);
- the START cover skipped: `core.startEpisodeReal()` on load (the cover is RL-environment synchronisation);
- the first episode's end is reported to POST /__reward (navigator.sendBeacon) and the cover then reads DONE and
  starts nothing; the server appends {"ts", "task", "raw", "reward", "reason", "path"} to <rewards.jsonl>.
  `raw` is MiniWoB's reward (1 solved, -1 wrong or timed out).

Nothing else changes: the page's HTML, scripts and styles are served as committed (miniwob-html.sha256). The
model reads the task from the page (#query), as a MiniWoB agent does; the reward never reaches the model.
"""
from __future__ import annotations

import json
import re
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT, SMOKE, REWARDS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3])
PAGES = Path(sys.argv[4]).resolve()
PORT = int(sys.argv[5]) if len(sys.argv) > 5 else 8000
TASK_PAGE = re.compile(r"^/miniwob/([a-z0-9-]+)\.html$")

INJECT = """<script>/* mouseion: a fixed problem that waits (runs/2026-12-10-browser-use-rec1/serve_miniwob.py) */
(function () {
  var TASK = %s, reported = false, end = core.endEpisode;
  core.EPISODE_MAX_TIME = 3600000;
  core.endEpisode = function (reward, timeProportional, reason) {
    var first = core.EP_TIMER !== null && !reported;
    end.apply(this, arguments);
    if (!first) return;
    reported = true;
    navigator.sendBeacon('/__reward', JSON.stringify({task: TASK, raw: WOB_RAW_REWARD_GLOBAL,
      reward: WOB_REWARD_GLOBAL, reason: WOB_REWARD_REASON}));
    core.cover_div.innerHTML = 'DONE';
    core.cover_div.onclick = null;
  };
  window.addEventListener('load', function () {
    Math.seedrandom(TASK);
    core.startEpisodeReal();
  });
})();
</script>
"""


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, fmt, *args):  # stderr, one line per request (the trial's serve.log)
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _send(self, body: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path == "/smoke.html":
            return self._send(SMOKE.read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/pages/") and re.fullmatch(r"/pages/[a-z0-9-]+\.html", path) and (PAGES / path[7:]).is_file():
            return self._send((PAGES / path[7:]).read_bytes(), "text/html; charset=utf-8")
        m = TASK_PAGE.match(path)
        if m and (ROOT / "miniwob" / f"{m[1]}.html").is_file():
            html = (ROOT / "miniwob" / f"{m[1]}.html").read_text("utf-8")
            i = html.rfind("</body>")
            if i < 0:
                self.send_error(500, "no </body>")
                return None
            html = html[:i] + INJECT % json.dumps(m[1]) + html[i:]
            return self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        return super().do_GET()

    def do_POST(self):
        if self.path != "/__reward":
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            entry = json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            entry = {"unreadable": True}
        with REWARDS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), **entry, "path": self.headers.get("Referer")}) + "\n")
        self.send_response(204)
        self.end_headers()

    def list_directory(self, path):  # no directory listings: the world is the pages, not the tree
        self.send_error(404)
        return None


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
