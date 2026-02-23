#!/usr/bin/env python3
"""
notion-to-obsidian — Migrate a Notion export to an Obsidian vault.

Usage:
    python migrate.py <vault_path> [options]
    python migrate.py /path/to/vault --dry-run
    python migrate.py /path/to/vault --config my_config.yml
    python migrate.py /path/to/vault --skip-step 4   # skip reorganization

Steps:
    1  Delete Notion default template pages
    2  Strip UUID suffixes from all filenames and folders
    3  Merge root-level index .md files into their subdirectories
    4  Reorganize into category folders  (requires --config or config.yml)
    5  Convert Notion internal links to Obsidian [[wiki]] format
    6  Generate category index pages + home dashboard
"""

import argparse
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

# ── UUID patterns in Notion exports ───────────────────────────────
# Full 32-char hex: "Page Name 0bfa792fd3e64ff385928f7b04c96cc9"
UUID_FULL_RE  = re.compile(r'^(.*?)\s+([0-9a-f]{32})(_all)?$')
# Abbreviated 8-char hex: "Page Name d9ed-8f45"
UUID_SHORT_RE = re.compile(r'^(.*?)\s+([0-9a-f]{4}-[0-9a-f]{4})$')

# ── Notion built-in templates (always safe to delete) ─────────────
DEFAULT_TEMPLATES = [
    "Christmas Party Planner",
    "Life Planner Template",
    "Blog Post",
    "People",
    "Home",
    "Getting Started",
]

# ── Markdown patterns ──────────────────────────────────────────────
MD_LINK_RE  = re.compile(r'(?<!!)\[([^\]]*)\]\(([^)]+)\)')
IMG_LINK_RE = re.compile(r'!\[([^\]]*)\]\(([^)]+)\)')

SKIP_DIRS = {'.obsidian', '.git', '__pycache__', 'node_modules'}


# ══════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════

def strip_notion_uuid(stem: str):
    """
    Remove Notion's UUID suffix from a file/folder stem.
    Returns (clean_name, had_uuid).

    Handles both patterns:
      - Full 32-char: "My Note 0bfa792fd3e64ff385928f7b04c96cc9"
      - Abbrev 8-char: "My Note d9ed-8f45"
    The rare "_all" suffix (Notion database full-view CSV) is preserved
    as part of the clean name to avoid filename collisions.
    """
    m = UUID_FULL_RE.match(stem)
    if m:
        base   = m.group(1).strip()
        suffix = m.group(3) or ''
        return (base + suffix) if suffix else base, True
    m = UUID_SHORT_RE.match(stem)
    if m:
        return m.group(1).strip(), True
    return stem, False


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIRS for part in path.parts)


def log(msg: str, dry_run: bool = False):
    prefix = "[DRY] " if dry_run else ""
    print(f"  {prefix}{msg}")


# ══════════════════════════════════════════════════════════════════
# Step 1 — Delete Notion default template pages
# ══════════════════════════════════════════════════════════════════

def step1_delete_templates(vault: Path, templates: list[str], dry_run: bool):
    print("\n── Step 1: Delete Notion default templates ──────────────")
    for name in templates:
        folder = vault / name
        if folder.exists() and folder.is_dir():
            if not dry_run:
                shutil.rmtree(folder)
            log(f"[DELETE DIR]  {name}/", dry_run)

        # Also delete any matching root-level .md / .csv files
        for f in list(vault.iterdir()):
            if f.is_file() and f.suffix in ('.md', '.csv'):
                clean, _ = strip_notion_uuid(f.stem)
                if clean == name:
                    if not dry_run:
                        f.unlink()
                    log(f"[DELETE FILE] {f.name}", dry_run)


# ══════════════════════════════════════════════════════════════════
# Step 2 — Strip UUID suffixes (bottom-up to keep paths valid)
# ══════════════════════════════════════════════════════════════════

def step2_clean_uuids(vault: Path, dry_run: bool):
    print("\n── Step 2: Strip UUID suffixes ──────────────────────────")
    renames = []

    for root, dirs, files in os.walk(vault, topdown=False):
        root_path = Path(root)
        if should_skip(root_path):
            dirs[:] = []
            continue

        for fname in files:
            fpath = root_path / fname
            clean_stem, had = strip_notion_uuid(Path(fname).stem)
            if had:
                new_name = clean_stem + Path(fname).suffix
                renames.append((len(fpath.parts), fpath, new_name))

        if root_path != vault:
            clean_name, had = strip_notion_uuid(root_path.name)
            if had:
                renames.append((len(root_path.parts), root_path, clean_name))

    # Deepest paths first so parent renames don't invalidate children
    renames.sort(key=lambda x: x[0], reverse=True)

    renamed = skipped = 0
    for _, old_path, new_name in renames:
        if not old_path.exists():
            continue
        new_path = old_path.parent / new_name
        if new_path.exists():
            skipped += 1          # name collision — keep original
        else:
            if not dry_run:
                old_path.rename(new_path)
            renamed += 1

    print(f"  Done: {renamed} renamed, {skipped} skipped (name conflicts)")


# ══════════════════════════════════════════════════════════════════
# Step 3 — Merge root-level Notion index files into their folders
# ══════════════════════════════════════════════════════════════════

def step3_merge_index_files(vault: Path, dry_run: bool):
    """
    Notion exports a page that has children as BOTH:
      - a folder   MyPage/          (containing child pages)
      - a .md file MyPage UUID.md   (the page's own content)

    This step moves the .md file into the folder so Obsidian's
    Folder Notes plugin can treat it as the folder's index note.
    """
    print("\n── Step 3: Merge root-level index files into folders ────")
    merged = 0
    for item in sorted(vault.iterdir()):
        if item.is_file() and item.suffix == '.md':
            folder = vault / item.stem
            if folder.exists() and folder.is_dir():
                dest = folder / item.name
                if not dest.exists():
                    if not dry_run:
                        shutil.move(str(item), str(dest))
                    log(f"[MOVE] {item.name}  →  {item.stem}/{item.name}", dry_run)
                    merged += 1
    print(f"  Done: {merged} index files merged")


# ══════════════════════════════════════════════════════════════════
# Step 4 — Reorganize into category folders
# ══════════════════════════════════════════════════════════════════

def step4_reorganize(vault: Path, category_map: list, dry_run: bool):
    print("\n── Step 4: Reorganize into category folders ─────────────")
    for category, items in category_map:
        cat_dir = vault / category
        if not dry_run:
            cat_dir.mkdir(exist_ok=True)

        for item_name in items:
            # Move directory
            src = vault / item_name
            if src.exists() and src.is_dir():
                dest = cat_dir / item_name
                if not dest.exists():
                    if not dry_run:
                        shutil.move(str(src), str(dest))
                    log(f"[MOVE] {item_name}/  →  {category}/{item_name}/", dry_run)

            # Move standalone .md file (no matching folder)
            src_md = vault / (item_name + ".md")
            if src_md.exists() and src_md.is_file():
                dest_md = cat_dir / (item_name + ".md")
                if not dest_md.exists():
                    if not dry_run:
                        shutil.move(str(src_md), str(dest_md))
                    log(f"[MOVE] {item_name}.md  →  {category}/{item_name}.md", dry_run)


# ══════════════════════════════════════════════════════════════════
# Step 5 — Convert internal links to Obsidian [[wiki]] format
# ══════════════════════════════════════════════════════════════════

def _url_to_note_name(url: str) -> str:
    """Decode a Notion URL-encoded path and return the clean note name."""
    decoded = unquote(url)
    clean, _ = strip_notion_uuid(Path(decoded).stem)
    return clean


def update_links_in_file(filepath: Path, dry_run: bool) -> bool:
    try:
        content = filepath.read_text(encoding='utf-8')
    except Exception:
        return False

    def replace_md_link(m):
        display, url = m.group(1), m.group(2)
        if url.startswith(('http://', 'https://', 'mailto:', '#')):
            return m.group(0)                    # keep external links as-is
        note_name = _url_to_note_name(url)
        if not note_name:
            return m.group(0)
        if display.strip() == note_name:
            return f'[[{note_name}]]'
        return f'[[{note_name}|{display}]]'      # aliased wiki link

    def replace_img_link(m):
        url = m.group(2)
        if url.startswith(('http://', 'https://')):
            return m.group(0)
        return f'![[{Path(unquote(url)).name}]]'  # Obsidian embed syntax

    new = IMG_LINK_RE.sub(replace_img_link, content)
    new = MD_LINK_RE.sub(replace_md_link, new)

    if new != content:
        if not dry_run:
            filepath.write_text(new, encoding='utf-8')
        return True
    return False


def step5_update_links(vault: Path, dry_run: bool):
    print("\n── Step 5: Convert links to Obsidian [[wiki]] format ────")
    updated = total = 0
    for md_file in vault.rglob('*.md'):
        if should_skip(md_file):
            continue
        total += 1
        if update_links_in_file(md_file, dry_run):
            updated += 1
    print(f"  Done: updated {updated}/{total} files")


# ══════════════════════════════════════════════════════════════════
# Step 6 — Create category index pages + home dashboard
# ══════════════════════════════════════════════════════════════════

def step6_create_indexes(vault: Path, category_map: list, dry_run: bool):
    print("\n── Step 6: Create index pages and home dashboard ────────")

    for category, items in category_map:
        label    = category.split('-', 1)[1] if '-' in category else category
        idx_path = vault / category / f"_{label}.md"

        if not idx_path.exists():
            links   = "\n".join(f"- [[{i}]]" for i in items)
            content = (
                f"# {label}\n\n"
                f"## Notes\n{links}\n\n---\n\n"
                "## All files (Dataview)\n\n"
                "```dataview\n"
                'TABLE file.mtime AS "Modified"\n'
                f'FROM "{category}"\n'
                "WHERE file.name != this.file.name\n"
                "SORT file.mtime DESC\n"
                "```\n"
            )
            if not dry_run:
                idx_path.parent.mkdir(parents=True, exist_ok=True)
                idx_path.write_text(content, encoding='utf-8')
            log(f"[CREATE] {category}/_{label}.md", dry_run)

    # Home dashboard
    home_path = vault / "00-Home.md"
    if not home_path.exists():
        rows = "\n".join(
            f"| [[_{c.split('-',1)[1] if '-' in c else c}]] "
            f"| {', '.join(items[:3])}{'…' if len(items) > 3 else ''} |"
            for c, items in category_map
        )
        home = (
            "# 📚 Knowledge Base\n\n"
            "## Navigation\n\n"
            "| Category | Contents |\n|----------|----------|\n"
            f"{rows}\n\n---\n\n"
            "## Recently modified (Dataview)\n\n"
            "```dataview\n"
            'TABLE file.mtime AS "Modified", file.folder AS "Category"\n'
            'FROM ""\n'
            "WHERE file.name != this.file.name\n"
            "SORT file.mtime DESC\n"
            "LIMIT 15\n"
            "```\n\n---\n\n"
            "## Notes per folder (Dataview)\n\n"
            "```dataview\n"
            'TABLE length(rows) AS "Count"\n'
            'FROM ""\n'
            "GROUP BY file.folder AS \"Folder\"\n"
            "SORT length(rows) DESC\n"
            "LIMIT 10\n"
            "```\n"
        )
        if not dry_run:
            home_path.write_text(home, encoding='utf-8')
        log("[CREATE] 00-Home.md", dry_run)


# ══════════════════════════════════════════════════════════════════
# Config loader
# ══════════════════════════════════════════════════════════════════

def load_config(config_path: Path) -> dict:
    if not config_path.exists():
        return {}
    if not HAS_YAML:
        print(f"Warning: PyYAML not installed — cannot load {config_path}.")
        print("         Install it with:  pip install pyyaml")
        return {}
    with open(config_path, encoding='utf-8') as f:
        return yaml.safe_load(f) or {}


# ══════════════════════════════════════════════════════════════════
# CLI entry point
# ══════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Migrate a Notion export directory to an Obsidian-friendly vault.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic migration (Steps 1-3 + 5 only)
  python migrate.py ~/Downloads/notion-export

  # Preview what would change without touching files
  python migrate.py ~/Downloads/notion-export --dry-run

  # Full migration including custom category layout
  python migrate.py ~/Downloads/notion-export --config config.yml

  # Skip reorganization (Step 4) and index creation (Step 6)
  python migrate.py ~/Downloads/notion-export --config config.yml --skip-step 4 --skip-step 6
""",
    )
    parser.add_argument("vault",
                        help="Path to your Notion export / Obsidian vault directory")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview all changes without modifying any files")
    parser.add_argument("--config", default="config.yml",
                        help="Path to YAML config file (default: config.yml in CWD)")
    parser.add_argument("--skip-step", action="append", type=int, metavar="N",
                        help="Skip step N (repeatable, e.g. --skip-step 4 --skip-step 6)")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser().resolve()
    if not vault.exists() or not vault.is_dir():
        print(f"Error: '{vault}' is not a valid directory.")
        sys.exit(1)

    config_path  = Path(args.config).expanduser().resolve()
    config       = load_config(config_path)
    templates    = config.get("templates_to_delete", DEFAULT_TEMPLATES)
    raw_cats     = config.get("categories", [])
    category_map = [(c["folder"], c["items"]) for c in raw_cats] if raw_cats else []
    skip_steps   = set(args.skip_step or [])
    dry_run      = args.dry_run

    print(f"Vault   : {vault}")
    print(f"Config  : {config_path}" + (" (not found, using defaults)" if not config_path.exists() else ""))
    print(f"Dry-run : {dry_run}")
    if dry_run:
        print("No files will be modified.\n")

    if 1 not in skip_steps:
        step1_delete_templates(vault, templates, dry_run)
    if 2 not in skip_steps:
        step2_clean_uuids(vault, dry_run)
    if 3 not in skip_steps:
        step3_merge_index_files(vault, dry_run)
    if category_map and 4 not in skip_steps:
        step4_reorganize(vault, category_map, dry_run)
    elif not category_map and 4 not in skip_steps:
        print("\n── Step 4: Skipped (no categories defined in config) ────")
    if 5 not in skip_steps:
        step5_update_links(vault, dry_run)
    if category_map and 6 not in skip_steps:
        step6_create_indexes(vault, category_map, dry_run)
    elif not category_map and 6 not in skip_steps:
        print("\n── Step 6: Skipped (no categories defined in config) ────")

    status = "[DRY RUN] " if dry_run else ""
    print(f"\n{status}✅ Migration complete!")


if __name__ == "__main__":
    main()
