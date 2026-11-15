"""Inventory platform Chinese UI copy using JavaScript ASTs and HTML nodes.

    python scripts/ui_i18n_inventory.py --missing
    python scripts/ui_i18n_inventory.py --check
    python scripts/ui_i18n_inventory.py --json inventory.json --report report.json

The check requires the locked development tools installed by ``npm ci``.
"""

from __future__ import annotations

import argparse
import html.parser
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "marvis" / "static"
CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
TEXT_ATTRS = {
    "placeholder", "title", "aria-label", "alt", "aria-description", "data-tooltip",
    "data-panel-title", "data-panel-description", "data-tip", "data-i18n-content",
}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "pre", "code", "kbd", "iframe"}
PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+(?:\|t)?\}")
MARKUP = re.compile(r"</?[a-z][a-z0-9-]*(?:\s|/?>)", re.I)
ATTRIBUTE_FRAGMENT = re.compile(r"^\s*(?:data-[\w-]+|aria-[\w-]+|placeholder|class|id|role|title|disabled|required|type)(?:\s*=|\s+)")
CSS_TOKENS = re.compile(r'''/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''', re.S | re.X)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def canonical_template(text: str) -> str:
    """Runtime template matching is independent of capture names and |t."""
    return PLACEHOLDER.sub("{}", norm(text))


def _template_key(text: str) -> str:
    counter = 0

    def replace(match: re.Match) -> str:
        nonlocal counter
        token = "{%d|t}" % counter if match.group(1) == "T" else "{%d}" % counter
        counter += 1
        return token

    return re.sub(r"\x02([TR])\x02", replace, text)


class Inventory:
    def __init__(self) -> None:
        self.entries: dict[str, set[str]] = {}
        self.excluded: list[dict[str, object]] = []
        self.locale_alternatives: list[dict[str, object]] = []
        self.issues: list[dict[str, object]] = []

    def add(self, key: str, where: str) -> None:
        key = norm(_template_key(key))
        if key and CJK.search(key):
            self.entries.setdefault(key, set()).add(where)


class _HtmlCollector(html.parser.HTMLParser):
    def __init__(self, inventory: Inventory, where: str, start_line: int = 1) -> None:
        super().__init__(convert_charrefs=True)
        self.inventory = inventory
        self.where = where
        self.start_line = start_line
        self.stack: list[tuple[str, bool, bool]] = []
        self.scripts: list[tuple[int, str]] = []

    def location(self) -> str:
        return f"{self.where}:{self.start_line + self.getpos()[0] - 1}"

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        inherited_skip = bool(self.stack and self.stack[-1][1])
        skip = (
            inherited_skip or tag in SKIP_TAGS
            or attributes.get("translate") == "no" or "data-i18n-skip" in attributes
            or "agent-markdown" in classes or {"agent-message", "user"} <= classes
        )
        text_skip = bool(self.stack and self.stack[-1][2]) or tag == "textarea" or attributes.get("contenteditable") in {"", "true", "plaintext-only"}
        if not skip:
            for name, value in attrs:
                if value and (name in TEXT_ATTRS or (
                    name == "value" and tag == "input" and attributes.get("type") in {"button", "submit", "reset"}
                )):
                    self.inventory.add(value, self.location())
        if tag not in VOID_TAGS:
            self.stack.append((tag, skip, text_skip))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        while self.stack:
            current = self.stack.pop()
            if current[0] == tag:
                break

    def handle_data(self, data):
        if self.stack and self.stack[-1][0] == "script":
            self.scripts.append((self.start_line + self.getpos()[0] - 1, data))
        elif not self.stack or not (self.stack[-1][1] or self.stack[-1][2]):
            for chunk in data.split("\x01"):
                self.inventory.add(chunk, self.location())


def add_markup(inventory: Inventory, value: str, where: str, line: int) -> None:
    # Some renderers interpolate an attribute-only fragment inside an open tag.
    # Let the HTML parser consume it as attributes rather than inventing a text key.
    candidate = value.strip()
    if ATTRIBUTE_FRAGMENT.match(candidate):
        candidate = "<span " + candidate + ("" if ">" in candidate else ">")
    elif MARKUP.search(candidate) and candidate.rfind("<") > candidate.rfind(">"):
        candidate += ">"
    collector = _HtmlCollector(inventory, where, line)
    collector.feed(candidate)
    collector.close()


def add_string(inventory: Inventory, value: str, where: str, line: int = 1) -> None:
    if not CJK.search(value):
        return
    if MARKUP.search(value) or ATTRIBUTE_FRAGMENT.match(value):
        add_markup(inventory, value, where, line)
    else:
        inventory.add(value, f"{where}:{line}")


def add_template(inventory: Inventory, parts, where: str, line: int = 1) -> None:
    pieces = [
        part["value"] if part["kind"] == "literal" else (
            "\x01" if part["markup"] else "\x02T\x02" if part["translate"] else "\x02R\x02"
        )
        for part in parts
    ]
    value = "".join(pieces)
    if MARKUP.search(value) or ATTRIBUTE_FRAGMENT.match(value):
        add_markup(inventory, value, where, line)
    else:
        for chunk in value.split("\x01"):
            inventory.add(chunk, f"{where}:{line}")


def build_inventory(static: Path = STATIC) -> Inventory:
    inventory = Inventory()
    collector = _HtmlCollector(inventory, "index.html")
    collector.feed((static / "index.html").read_text(encoding="utf-8"))
    collector.close()
    sources = [
        {"path": f"index.html:inline:{line}", "source": source}
        for line, source in collector.scripts
    ]
    for path in sorted(static.rglob("*.js")):
        relative = path.relative_to(static).as_posix()
        if relative not in {"js/i18n.js", "js/i18n-en.js"}:
            sources.append({"path": relative, "source": path.read_text(encoding="utf-8")})
    result = subprocess.run(
        [os.environ.get("NODE", "node"), str(ROOT / "scripts/ui_i18n_ast.mjs")],
        input=json.dumps({"sources": sources}), capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "JavaScript AST inventory failed")
    parsed = json.loads(result.stdout)
    inventory.locale_alternatives = parsed["localeAlternatives"]
    inventory.issues = parsed["issues"]
    for entry in parsed["entries"]:
        if entry["excluded"]:
            inventory.excluded.append(entry)
        elif entry["kind"] == "string":
            add_string(inventory, entry["value"], entry["path"], entry["line"])
        else:
            add_template(inventory, entry["parts"], entry["path"], entry["line"])
    # CSS-generated text is invisible to the DOM translator even when a key
    # exists. Require the copy in a translated HTML attribute used via attr().
    for path in sorted(static.rglob("*.css")):
        source = path.read_text(encoding="utf-8")
        source = CSS_TOKENS.sub(lambda match: re.sub(r"[^\n]", " ", match[0])
                                if match[0].startswith("/*") else match[0], source)
        for match in CSS_TOKENS.finditer(source):
            value = re.sub(r"\\([0-9a-fA-F]{1,6})\s?", lambda found: chr(int(found[1], 16))
                           if 0 < int(found[1], 16) <= 0x10FFFF else "\ufffd", match[0])
            if CJK.search(value) and re.search(r"\bcontent\s*:[^;{}]*$", source[:match.start()]):
                inventory.issues.append({"path": path.relative_to(static).as_posix(),
                    "line": source.count("\n", 0, match.start()) + 1, "binding": "content",
                    "reason": "css-generated-copy", "details": ["Move generated copy into a translated DOM attribute."]})
    return inventory


def translated_keys(static: Path = STATIC) -> set[str]:
    dictionary = static / "js/i18n-en.js"
    if not dictionary.exists():
        return set()
    script = (
        f"import {{ EN_UI }} from {json.dumps(dictionary.resolve().as_uri())};"
        "process.stdout.write(JSON.stringify(Object.entries(EN_UI)"
        ".filter(([, value]) => typeof value === 'string' && value.trim()).map(([key]) => key)));"
    )
    result = subprocess.run(
        [os.environ.get("NODE", "node"), "--input-type=module", "-e", script],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    return {canonical_template(key) for key in json.loads(result.stdout)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--static-dir", type=Path, default=STATIC, help="static root (also used by fixture tests)")
    parser.add_argument("--json", type=Path, help="write the full inventory as JSON")
    parser.add_argument("--report", type=Path, help="write missing keys and classified exclusions")
    parser.add_argument("--missing", action="store_true", help="print keys without an English entry")
    parser.add_argument("--check", action="store_true", help="fail when a platform UI key has no English entry")
    args = parser.parse_args(argv)
    try:
        inventory = build_inventory(args.static_dir)
        known = translated_keys(args.static_dir)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"i18n inventory error: {error}", file=sys.stderr)
        return 2
    payload = {key: sorted(files) for key, files in sorted(inventory.entries.items())}
    missing = {key: files for key, files in payload.items() if canonical_template(key) not in known}
    if args.json:
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.report:
        args.report.write_text(json.dumps({"inventory_count": len(payload), "missing": missing,
                                          "locale_alternatives": inventory.locale_alternatives,
                                          "issues": inventory.issues, "excluded": inventory.excluded},
                                         ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.missing or args.check:
        for key, files in missing.items():
            print(f"{key}\t{','.join(files)}")
        for issue in inventory.issues:
            label = "locale alternative" if issue["reason"] == "locale-alternative-incomplete" else "untranslated CSS content"
            print(f"{label}: {issue['path']}:{issue['line']} {issue['binding']}: {issue['details']}")
    print(f"inventory={len(payload)} translated={len(payload) - len(missing)} missing={len(missing)}", file=sys.stderr)
    return 1 if args.check and (missing or inventory.issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
