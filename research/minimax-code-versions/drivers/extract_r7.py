"""Round 7 part 2: write the research files for ZCode 4.0.0 and MiniMax Code 0.7.10 from the offline captures.

extract_r7.py zcode|mcode OUTDIR
Reads $SP/runs/<label>/requests.jsonl (mstub's records) and writes system-prompt-*, first-messages-*, tools-*,
example-request-*, plus the compaction and sub-agent texts. Host values become ${NAME}. Run with python3 -I.
"""
import base64, json, re, sys
from pathlib import Path

SP = Path("/tmp/claude-1000/-home-mark-research/1a21e797-18eb-4599-bf5a-c5fd8c0e720d/scratchpad")
which, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)


def reqs(label):
    rows = []
    for line in (SP / "runs" / label / "requests.jsonl").read_text().splitlines():
        r = json.loads(line)
        body = base64.b64decode(r["body_b64"]).decode("utf-8") if r["body_len"] else ""
        rows.append({"seq": r["seq"], "method": r["method"], "path": r["path"], "headers": r["headers"], "body": body})
    return rows


def subst(text, label):
    run = str(SP / "runs" / label)
    t = text.replace(run + "/app", "${CWD}").replace(run + "/home", "${HOME}").replace(run + "/data", "${DATA_DIR}")
    t = t.replace(run + "/tmp", "${TMPDIR}")
    t = re.sub(r"\bsess_[0-9a-f-]{36}\b", "${SESSION_ID}", t)
    t = re.sub(r"\bagent_[0-9a-f-]{36}\b", "${AGENT_ID}", t)
    t = re.sub(r"\bmvs_[0-9a-f]{32}\b", "${SESSION_ID}", t)
    t = re.sub(r"\bapp-[0-9a-f]{16}\b", "${PROJECT_KEY}", t)
    t = t.replace("Today's date is 2026-11-26.", "Today's date is ${DATE}.")
    t = re.sub(r"date: \w{3} \w{3} \d{2} \d{4} \d{2}:\d{2} GMT\+0000 \(Coordinated Universal Time\)", "date: ${DATE_TIME}", t)
    t = t.replace("linux 6.8.0-151-generic x64", "${OS_VERSION}")
    t = t.replace("Ubuntu 24.04.5 LTS (${OS_VERSION})", "${OS_RELEASE} (${OS_VERSION})")
    t = t.replace("bash 5.2.21 (/bin/bash)", "${SHELL_VERSION}")
    t = re.sub(r"17-\d\d-\d\d-\d{3}-session_[A-Za-z0-9]+", "${SESSION_DIR}", t)
    t = re.sub(r"<duration_ms>\d+</duration_ms>", "<duration_ms>${DURATION_MS}</duration_ms>", t)
    t = re.sub(r"<subagent_tokens>\d+</subagent_tokens>", "<subagent_tokens>${SUBAGENT_TOKENS}</subagent_tokens>", t)
    return t


def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content)


def headers_sanitized(h, label):
    keep = []
    for k, v in h:
        if k.lower() == "authorization":
            v = "Bearer ${API_KEY}"
        elif k.lower() == "host":
            v = "${HOST}"
        elif k.lower() in ("x-request-id", "x-query-id", "x-session-id", "x-zcode-trace-id"):
            v = "${UUID}"
        elif k.lower() == "x-mavis-session-id":
            v = "${SESSION_ID}"
        elif k.lower() == "x-os-version":
            v = "${KERNEL_RELEASE}"
        keep.append([k, v])
    return keep


def example(label, seq, note):
    r = next(x for x in reqs(label) if x["seq"] == seq)
    body = json.loads(subst(r["body"], label)) if r["body"] else None
    return {"note": note, "run": label, "method": r["method"], "path": r["path"],
            "headers_in_order": headers_sanitized(r["headers"], label), "body": body}


def write(name, text):
    (out / name).write_text(text)
    print("wrote", out / name, len(text))


if which == "zcode":
    V = "4.0.0"
    first = json.loads(reqs("z2")[0]["body"])
    write(f"system-prompt-{V}.txt", subst(first["messages"][0]["content"], "z2"))
    parts = []
    for i, m in enumerate(first["messages"][1:], 1):
        parts.append(f"===== message {i} ({m['role']}) =====\n{subst(text_of(m['content']), 'z2')}")
    write(f"first-messages-{V}.txt", "\n".join(parts) + "\n")
    git = json.loads(reqs("z6git")[0]["body"])
    gm = [m for m in git["messages"] if "# gitStatus" in text_of(m["content"])][0]
    write(f"first-messages-{V}-git-extra.txt", subst(text_of(gm["content"]), "z6git") + "\n")
    (out / f"tools-{V}.json").write_text(json.dumps(first["tools"], ensure_ascii=False, indent=1) + "\n")
    print("tools", len(first["tools"]))
    cmp = json.loads(reqs("z5cmp")[2]["body"])
    write(f"compaction-request-last-message-{V}.txt", subst(text_of(cmp["messages"][-1]["content"]), "z5cmp") + "\n")
    after = json.loads(reqs("z5cmp")[3]["body"])
    write(f"compaction-after-{V}.txt", "\n".join(
        f"===== message {i} ({m['role']}) =====\n" + (subst(text_of(m["content"]), "z5cmp") if m.get("content") is not None else
                                                       "(content null) tool_calls=" + subst(json.dumps(m.get("tool_calls")), "z5cmp"))
        for i, m in enumerate(after["messages"])) + "\n")
    sub = json.loads(reqs("z7sub")[1]["body"])
    write(f"subagent-explore-system-prompt-{V}.txt", subst(sub["messages"][0]["content"], "z7sub"))
    (out / f"subagent-explore-tools-{V}.json").write_text(json.dumps(sub["tools"], ensure_ascii=False, indent=1) + "\n")
    notif = json.loads(reqs("z7sub")[4]["body"])
    write(f"subagent-launch-and-notification-{V}.txt",
          "===== Agent tool result =====\n" + subst(notif["messages"][-3]["content"], "z7sub") +
          "\n===== notification turn (user) =====\n" + subst(text_of(notif["messages"][-1]["content"]), "z7sub") + "\n")
    ex = [
        example("z2", 1, "first request (no git), reasoningLevel high"),
        example("z2", 3, "third request: Read result, unknown tool, unparseable arguments (stored as {})"),
        example("z5cmp", 3, "compaction summary request (x-zcode-query-source: compact)"),
        example("z5cmp", 4, "first request after compaction"),
        example("z7sub", 2, "Explore sub-agent's first request (x-zcode-session-type: subagent)"),
        example("z6git", 2, "git repo variant, second request: Bash echo hi result"),
    ]
    (out / f"example-request-{V}.json").write_text(json.dumps(ex, ensure_ascii=False, indent=1) + "\n")
    print("examples", len(ex))
else:
    V = "0.7.10"
    first = json.loads(reqs("m2")[1]["body"])
    write(f"system-prompt-{V}.txt", subst(first["messages"][0]["content"], "m2"))
    parts = []
    for i, m in enumerate(first["messages"][1:], 1):
        shape = "string" if isinstance(m["content"], str) else "parts " + json.dumps([{k: v for k, v in p.items() if k != "text"} for p in m["content"]])
        parts.append(f"===== message {i} ({m['role']}, content as {shape}) =====\n{subst(text_of(m['content']), 'm2')}")
    write(f"first-messages-{V}.txt", "\n".join(parts) + "\n")
    (out / f"tools-{V}.json").write_text(json.dumps(first["tools"], ensure_ascii=False, indent=1) + "\n")
    print("tools", len(first["tools"]))
    cmp = json.loads(reqs("m4cmp")[3]["body"])
    write(f"compaction-request-last-message-{V}.txt", subst(text_of(cmp["messages"][-1]["content"]), "m4cmp") + "\n")
    after = json.loads(reqs("m4cmp")[4]["body"])
    write(f"compaction-after-{V}.txt", "\n".join(
        f"===== message {i} ({m['role']}) =====\n" + subst(text_of(m["content"]), "m4cmp")
        for i, m in enumerate(after["messages"]) if i > 0) + "\n")
    sub = json.loads(reqs("m5sub")[2]["body"])
    write(f"subagent-explore-system-prompt-{V}.txt", subst(sub["messages"][0]["content"], "m5sub"))
    write(f"subagent-explore-first-user-{V}.txt", "\n".join(subst(text_of(m["content"]), "m5sub") for m in sub["messages"][1:]) + "\n")
    (out / f"subagent-explore-tools-{V}.json").write_text(json.dumps(sub["tools"], ensure_ascii=False, indent=1) + "\n")
    ex = [
        example("m2", 1, "token-count probe POST {base}/responses/input_tokens (sent once, before the first chat request; the stub answered 404)"),
        example("m2", 2, "first chat request, Harbor's config + thinking.defaultEffort high"),
        example("m2", 4, "third request: read result, unknown tool, truncated arguments repaired by the stream parser"),
        example("m4cmp", 4, "compaction (checkpoint) request: shared prefix, tools kept"),
        example("m4cmp", 5, "first request after compaction"),
        example("m5sub", 3, "explore sub-agent's first request"),
        example("m5sub", 5, "parent after the foreground task result"),
        example("m1", 2, "first chat request with Harbor's config unchanged (no effort set: reasoning_effort medium)"),
    ]
    (out / f"example-request-{V}.json").write_text(json.dumps(ex, ensure_ascii=False, indent=1) + "\n")
    print("examples", len(ex))
