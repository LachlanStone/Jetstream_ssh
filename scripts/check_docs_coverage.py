#!/usr/bin/env python3
"""Check that every module and module_util is documented and cross-linked.

Run from the collection root:

    python3 scripts/check_docs_coverage.py

Exits 0 when every check passes, 1 otherwise. Proves coverage and linking
only: a page can exist and still be wrong, which is why the docs are also
spot-checked by hand.
"""

import ast
import glob
import os
import re
import sys

MODULES_DIR = "plugins/modules"
USAGE_DIR = "docs/usage"
UTILS_DOC_DIR = "docs/development/module_utils"
INDEX = "docs/README.md"

failures = []


def fail(msg):
    failures.append(msg)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def modules():
    """Return {module_name: (source_path, [module_utils dotted paths])}."""
    found = {}
    for path in sorted(glob.glob(os.path.join(MODULES_DIR, "*.py"))):
        utils = set()
        for node in ast.walk(ast.parse(read(path))):
            if isinstance(node, ast.ImportFrom) and node.module:
                if "plugins.module_utils." in node.module:
                    utils.add(node.module.split("plugins.module_utils.", 1)[1])
        found[os.path.basename(path)[:-3]] = (path, sorted(utils))
    return found


def documented_options(path):
    """Return top-level option names from a module's DOCUMENTATION string."""
    match = re.search(r'DOCUMENTATION\s*=\s*r?"""(.*?)"""', read(path), re.S)
    if not match:
        fail(f"{path}: no DOCUMENTATION string")
        return []
    options = []
    in_options = False
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if stripped == "options:":
            in_options = True
            continue
        if in_options:
            indent = len(line) - len(line.lstrip())
            if stripped and indent == 0:
                in_options = False
            elif indent == 2 and stripped.endswith(":"):
                options.append(stripped[:-1])
    return options


def util_page(dotted):
    """Docs page for a module_utils dotted path, grouped by first component."""
    return os.path.join(UTILS_DOC_DIR, dotted.split(".")[0] + ".md")


def main():
    index = read(INDEX) if os.path.exists(INDEX) else ""
    if not index:
        fail(f"{INDEX}: missing docs index")

    importers = {}
    for name, (path, utils) in modules().items():
        page = os.path.join(USAGE_DIR, name + ".md")
        if not os.path.exists(page):
            fail(f"{page}: missing usage page for {path}")
            continue
        body = read(page)

        if f"(usage/{name}.md)" not in index:
            fail(f"{INDEX}: does not link usage/{name}.md")

        for option in documented_options(path):
            if not re.search(rf"\b{re.escape(option)}\b", body):
                fail(f"{page}: option '{option}' not documented")

        for dotted in utils:
            target = util_page(dotted)
            link = f"(../development/module_utils/{dotted.split('.')[0]}.md)"
            if not os.path.exists(target):
                fail(f"{target}: missing page for module_utils.{dotted}")
            elif link not in body:
                fail(f"{page}: does not link module_utils.{dotted} ({link})")
            importers.setdefault(dotted.split(".")[0], set()).add(name)

    for group, names in sorted(importers.items()):
        target = os.path.join(UTILS_DOC_DIR, group + ".md")
        if not os.path.exists(target):
            continue
        body = read(target)
        if f"(development/module_utils/{group}.md)" not in index:
            fail(f"{INDEX}: does not link development/module_utils/{group}.md")
        for name in sorted(names):
            if f"(../../usage/{name}.md)" not in body:
                fail(f"{target}: no backlink to usage/{name}.md")

    # Every relative markdown link must resolve to a file that exists.
    for path in sorted(glob.glob("docs/**/*.md", recursive=True)):
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", read(path)):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(path), target))):
                fail(f"{path}: broken link to {target}")

    for line in failures:
        print(f"FAIL {line}")
    print(f"{'FAILED' if failures else 'PASS'}: {len(failures)} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
