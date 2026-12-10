#!/bin/bash
# usage: zframes.sh <in.jsonl> <out.zstd> : one zstd frame per line (dsh session.v4 layout)
: > "$2"; while IFS= read -r line; do printf '%s\n' "$line" | zstd -q -c >> "$2"; done < "$1"
