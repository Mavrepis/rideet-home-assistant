#!/usr/bin/env python3
"""Set real publisher metadata before uploading this template to GitHub."""

import argparse
import json
import re
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("owner", help="GitHub username or organization")
parser.add_argument("--repository", default="rideet-home-assistant")
parser.add_argument("--maintainer", help="Maintainer username if owner is an organization")
args = parser.parse_args()
for value in (args.owner, args.maintainer or args.owner):
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", value):
        parser.error("Use a GitHub username, without @ or a URL")
if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.repository) or args.repository in {".", ".."}:
    parser.error("Invalid repository name")
root = Path(__file__).resolve().parents[1]
path = root / "custom_components" / "rideet" / "manifest.json"
manifest = json.loads(path.read_text())
url = f"https://github.com/{args.owner}/{args.repository}"
manifest.update(
    documentation=url,
    issue_tracker=f"{url}/issues",
    codeowners=[f"@{args.maintainer or args.owner}"],
)
path.write_text(json.dumps(manifest, indent=2) + "\n")
print(f"Publisher metadata set to {url}")
print(
    f"Upload this folder's contents to that public repository "
    f"and create release v{manifest['version']}."
)
