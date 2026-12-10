"""Write languages.yaml: PR-Agent 0.51.0's language table and bad extensions (settings/language_extensions.toml) and
the ignore rules (settings/ignore.toml), as the host's diff code reads them (prdiff.py).

    python3 -I checks/build_languages.py <pr_agent package dir> > languages.yaml
"""
import sys
import tomllib
from pathlib import Path

import yaml

pkg = Path(sys.argv[1])
lang = tomllib.loads((pkg / "settings" / "language_extensions.toml").read_text("utf-8"))
ign = tomllib.loads((pkg / "settings" / "ignore.toml").read_text("utf-8"))["ignore"]
out = {"language_extension_map_org": lang["language_extension_map_org"],
       "bad_extensions": lang["bad_extensions"]["default"],
       "ignore": {"glob": ign.get("glob", []), "regex": ign.get("regex", [])}}
sys.stdout.write("# PR-Agent 0.51.0's settings/language_extensions.toml (language_extension_map_org, bad_extensions.default)\n"
                 "# and settings/ignore.toml, for prdiff.py. Written by checks/build_languages.py; do not edit.\n"
                 "# MIT License, Copyright (c) 2026 The PR Agent (full notice in NOTES.md).\n"
                 + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=1 << 20))
