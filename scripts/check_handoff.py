"""Check project handoff files offline, without importing the app or opening its DB."""

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = (
    "AGENTS.md",
    "PROJECT_STATUS.md",
    "ARCHITECTURE.md",
    "ROADMAP.md",
    "CHANGELOG.md",
    "README.md",
)


def check(root):
    errors = []
    texts = {}
    for name in (*DOCS, "app.py", "index.html"):
        path = root / name
        texts[name] = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        if not texts[name].strip():
            errors.append(f"{name} is missing or empty")

    # Check ordinary inline Markdown links and the simple heading anchors in these guides.
    for name in DOCS:
        for ref in re.findall(r"\]\(([^)\s]+)\)", texts[name]):
            link = urlsplit(ref)
            if link.scheme or link.netloc:
                continue
            target = unquote(link.path) or name
            path = (root / target).resolve()
            if not path.is_relative_to(root) or not path.exists():
                errors.append(f"{name} has a broken link to {ref}")
            elif link.fragment and target in DOCS:
                headings = re.findall(r"^#{1,6} (.+)$", texts[target], re.MULTILINE)
                anchors = {
                    re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                    for h in headings
                }
                if unquote(link.fragment) not in anchors:
                    errors.append(f"{name} has a broken heading link to {ref}")

    patterns = {
        "app.py": r'"version"\s*:\s*"(\d+\.\d+\.\d+)"',
        "index.html": r"工作空间\s*/\s*V(\d+\.\d+\.\d+)",
        "README.md": r"^# CrossBorder Copilot (\d+\.\d+\.\d+)",
        "PROJECT_STATUS.md": r"\*\*已发布版本\*\*\s*v(\d+\.\d+\.\d+)",
        "CHANGELOG.md": r"^## \[v(\d+\.\d+\.\d+)\]",
    }
    versions = {}
    for name, pattern in patterns.items():
        match = re.search(pattern, texts[name], re.MULTILINE)
        if match:
            versions[name] = match[1]
        else:
            errors.append(f"Could not read the version in {name}")
    if len(set(versions.values())) > 1:
        errors.append(
            f"Review version differences (possibly unreleased work): {versions}"
        )
    return versions.get("app.py"), errors


if __name__ == "__main__":
    version, problems = check(ROOT)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        sys.exit(1)
    print(f"OK: {len(DOCS)} handoff documents, local links and version {version}.")
