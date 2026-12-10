"""Write research/gemini-cli-versions/ artifacts from the offline captures (runs/<label>/requests.jsonl).
Paths of the scratch run dirs become Harbor's: <run>/app -> /app, <run>/home -> /root, the npm bundle -> ${PKG}/bundle
(placeholder files) or /root/.nvm/versions/node/v22.X.Y/lib/node_modules/@google/gemini-cli/bundle (example JSON)."""
import json, re, sys, pathlib
S = pathlib.Path("/tmp/claude-1000/-home-mark-research/2afae0b1-d0ce-466e-bd43-ec4677d169a0/scratchpad")
OUT = pathlib.Path(__file__).resolve().parents[1]
PKG_REAL = "/root/.nvm/versions/node/v22.X.Y/lib/node_modules/@google/gemini-cli"
def subst(text, label, placeholders):
    run = str(S / "runs" / label)
    for b in (str(S / "gemini-patched"), str(S / "dl/gemini-npm/x/package")):
        text = text.replace(b, "${PKG}" if placeholders else PKG_REAL)
    text = text.replace(run + "/app", "${CWD}" if placeholders else "/app")
    text = text.replace(run + "/home", "${HOME}" if placeholders else "/root")
    if placeholders:
        text = text.replace("Thursday, November 26, 2026", "${DATE}")
    return text
def req(label, i=0):
    rs = [json.loads(l) for l in open(S / "runs" / label / "requests.jsonl")]
    return rs[i]
def body(label, i=0, placeholders=False):
    r = req(label, i)
    return json.loads(subst(r["body_text"], label, placeholders))
def headers(label, i=0):
    r = req(label, i)
    return [[k, "<redacted>" if "key" in k.lower() else v] for k, v in r["headers"]]
b1 = body("g1", placeholders=True)
(OUT / "system-prompt-0.71.1.txt").write_text(b1["systemInstruction"]["parts"][0]["text"])
bg = body("ggit", placeholders=True)
(OUT / "system-prompt-0.71.1-git.txt").write_text(bg["systemInstruction"]["parts"][0]["text"])
(OUT / "first-user-message-0.71.1.txt").write_text(b1["contents"][0]["parts"][0]["text"])
(OUT / "first-user-message-0.71.1-files.txt").write_text(bg["contents"][0]["parts"][0]["text"])
(OUT / "tools-0.71.1.json").write_text(json.dumps(body("g1")["tools"], indent=2, ensure_ascii=False) + "\n")
comp = body("gcomp", 0, placeholders=True)
(OUT / "compression-prompt-0.71.1.txt").write_text(comp["systemInstruction"]["parts"][0]["text"])
loop = body("gloop", 0, placeholders=True)
(OUT / "loop-detection-prompt-0.71.1.txt").write_text(loop["systemInstruction"]["parts"][0]["text"])
def entry(label, i, note):
    r = req(label, i)
    raw = subst(r["body_text"], label, False)
    return {"note": note, "request_line": r["request_line"].replace("/r/TRIAL/v1", "/r/<trial>/v1"),
            "headers": headers(label, i), "body_bytes_as_captured": r["body_len"], "body_bytes_with_harbor_paths": len(raw.encode()),
            "body": json.loads(raw)}
ex = {"what": "Gemini CLI 0.71.1 requests, rendered offline by the shipped bundle (drivers/), Harbor 0.27.0 settings and argv, task regex-log; "
              "paths rewritten to Harbor's (/app, /root, the nvm package dir); the body is sent compact (JSON.stringify), shown pretty here",
      "first_request": entry("g1", 0, "first main request (empty /app, not a git repo)"),
      "second_request": entry("g2", 0, "main request 2 from a synthetic history injected into the chat (one model turn: text + update_topic + run_shell_command calls; their two functionResponses)"),
      "first_request_no_effort": entry("gnoeff", 0, "first request with --model=kit.glm-5.3-flash and no Harbor effort alias (settings without modelConfigs)"),
      "compression_summary": entry("gcomp", 0, "forced compression, request 1 (summary); history with a plain user turn to split at"),
      "compression_verify": entry("gcomp", 1, "forced compression, request 2 (probe/verification), after a canned summary reply from the stub"),
      "after_compression": entry("gcomp", 2, "main request after the compression"),
      "loop_detection": entry("gloop", 0, "LLM loop check (normally from turn 30 of a prompt on), called directly on the injected history")}
(OUT / "example-request-0.71.1.json").write_text(json.dumps(ex, indent=1, ensure_ascii=False) + "\n")
print("ok")
