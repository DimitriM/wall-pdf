"""Remove the parts of fontTools that the report never uses, to make the Docker image smaller.

fpdf2 requires fontTools (for embedding custom fonts), but this report only uses the built-in
Helvetica font. fpdf2 still imports part of fontTools on startup, so the package can't be removed
completely. This script renders a sample report with main.generate_pdf(), records which fontTools
modules were loaded, and deletes all other fontTools modules.

Only run this inside the Docker build: it deletes files from the installed packages.
"""

import os
import sys

import fontTools

import main

FONTTOOLS_DIR = os.path.dirname(fontTools.__file__)


def render_sample_report() -> None:
    """Render a report with dummy sessions, using the same code path as a real run."""
    sample_row = [
        "0",
        "Organization",
        "Charger name 123456",
        "123456789",
        "2026-01-01 00:00:00",
        "2026-01-01 23:59:59",
        "12:34:56",
        "12.34",
        "0.1234",
        "EUR",
        "1.23",
    ]
    total_row = ["Total"] + [""] * (len(main.COLUMNS) - 2) + ["123.45"]
    # Enough rows to span two pages, so page breaks and repeated headers are included
    rows = [sample_row] * 80 + [total_row]
    main.generate_pdf(rows)


def module_name(path: str) -> str:
    """Turn a file path inside fontTools into its module name, e.g. fontTools.misc.textTools."""
    relative = os.path.relpath(path, os.path.dirname(FONTTOOLS_DIR))
    name = relative.split(".")[0].replace(os.sep, ".")
    return name.removesuffix(".__init__")


def main_prune() -> None:
    render_sample_report()
    used = {name for name in sys.modules if name == "fontTools" or name.startswith("fontTools.")}

    removed_bytes = 0
    for folder, _, files in os.walk(FONTTOOLS_DIR):
        for file in files:
            path = os.path.join(folder, file)
            # C/Cython sources are only needed to compile fontTools, never at runtime
            is_source = file.endswith((".pyx", ".c"))
            is_unused = file.endswith((".py", ".so")) and module_name(path) not in used
            if is_source or is_unused:
                removed_bytes += os.path.getsize(path)
                os.remove(path)

    # Remove the compiled bytecode of the deleted modules, and folders that are now empty
    for folder, _, files in os.walk(FONTTOOLS_DIR, topdown=False):
        if os.path.basename(folder) == "__pycache__":
            for file in files:
                source = os.path.join(os.path.dirname(folder), file.split(".")[0] + ".py")
                if not os.path.exists(source):
                    path = os.path.join(folder, file)
                    removed_bytes += os.path.getsize(path)
                    os.remove(path)
        if not os.listdir(folder):
            os.rmdir(folder)

    print(f"Kept {len(used)} fontTools modules, removed {removed_bytes / 1_000_000:.1f} MB")


if __name__ == "__main__":
    main_prune()
