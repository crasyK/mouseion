"""Check that Python's json.dumps reproduces Crush's request bytes: parse each recorded body keeping key order, write it
back with ensure_ascii=False and compact separators, escape U+2028/U+2029 as Go does, compare byte for byte."""
import base64, json, sys
def go_dumps(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return s.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
n = ok = 0
for path in sys.argv[1:]:
    for line in open(path):
        r = json.loads(line)
        if r["method"] != "POST":
            continue
        raw = base64.b64decode(r["body_b64"])
        obj = json.loads(raw, object_pairs_hook=dict)
        n += 1
        if go_dumps(obj).encode() == raw:
            ok += 1
        else:
            a = go_dumps(obj).encode()
            i = next((i for i in range(min(len(a), len(raw))) if a[i] != raw[i]), min(len(a), len(raw)))
            print("DIFF", path, r["seq"], raw[i-60:i+60], a[i-60:i+60])
print(f"{ok} of {n} bodies byte-identical")
