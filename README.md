# notion-to-obsidian

A Python script that migrates a **Notion export** into a clean, structured **Obsidian vault** — automatically removing UUID junk, reorganizing folders, and converting all internal links to Obsidian's `[[wiki]]` format.

---

## System Architecture

```
Notion Export (messy)                    Obsidian Vault (clean)
─────────────────────                    ──────────────────────
MyPage abc123def456.md   ──Step 2──►    MyPage.md
MyPage/                                  MyPage/
  Child 789xyz.md        ──Step 2──►      Child.md
  ...                                     ...

root/MyPage UUID.md  }
root/MyPage/         }  ──Step 3──►    root/MyPage/
                                              MyPage.md  ← index

root/Work/           }
root/Personal/       }  ──Step 4──►    root/01-Work/
                                        root/02-Personal/

[link](Page%20UUID.md)  ──Step 5──►   [[Page]]
![](img UUID.png)       ──Step 5──►   ![[img UUID.png]]

                         ──Step 6──►   00-Home.md  (Dataview dashboard)
                                       01-Work/_Work.md
                                       02-Personal/_Personal.md
                                       ...
```

### Migration pipeline

```
┌─────────────────────────────────────────────────────┐
│                   migrate.py                        │
│                                                     │
│  Step 1 ──► Delete Notion default templates         │
│  Step 2 ──► Strip UUID suffixes (bottom-up walk)    │
│  Step 3 ──► Merge root index .md into folders       │
│  Step 4 ──► Reorganize into category folders        │
│  Step 5 ──► Convert links → [[wiki]] format         │
│  Step 6 ──► Generate index pages + dashboard        │
└─────────────────────────────────────────────────────┘
         ▲
    config.yml  (optional, defines category structure)
```

---

## Project Structure

```
notion-to-obsidian/
├── migrate.py            # Main migration script (all logic here)
├── config.example.yml    # Annotated example configuration
├── requirements.txt      # Optional: pyyaml (only needed for --config)
└── README.md
```

---

## Installation & Usage

### Requirements

- Python 3.10+
- (Optional) `pyyaml` — only needed if you use a `config.yml`

```bash
pip install pyyaml        # optional
```

### Step-by-step

**1. Export your Notion workspace**

In Notion: `Settings → Export content → Export all workspace content`
- Format: **Markdown & CSV**
- Include subpages: ✅
- Create folders for subpages: ✅

**2. Clone this repo**

```bash
git clone https://github.com/YOUR_USERNAME/notion-to-obsidian.git
cd notion-to-obsidian
```

**3. (Optional) Create your category config**

```bash
cp config.example.yml config.yml
# Edit config.yml to match your own page structure
```

**4. Dry-run first** — preview changes without touching files

```bash
python migrate.py /path/to/your/notion-export --dry-run
```

**5. Run the migration**

```bash
# Steps 1-3 + 5 only (no category reorganization)
python migrate.py /path/to/your/notion-export

# Full migration with custom categories
python migrate.py /path/to/your/notion-export --config config.yml

# Skip specific steps
python migrate.py /path/to/your/notion-export --config config.yml --skip-step 4
```

**6. Open the vault in Obsidian**

Point Obsidian at your vault directory. Install the **Dataview** plugin to render the generated `00-Home.md` dashboard.

---

## What Each Step Does

| Step | Action | Safe to skip? |
|------|--------|--------------|
| 1 | Deletes Notion built-in template pages (Christmas Party Planner, etc.) | Yes — skip with `--skip-step 1` |
| 2 | Strips UUID suffixes (`Page abc123.md` → `Page.md`) | **No** — foundation for everything else |
| 3 | Moves root-level index `.md` files into their corresponding folders | Recommended |
| 4 | Moves folders/files into numbered category folders | Yes — requires `config.yml` |
| 5 | Converts `[text](URL-encoded-path.md)` → `[[Note Name]]` | Recommended |
| 6 | Creates `_CategoryName.md` index files and `00-Home.md` dashboard | Yes |

---

## UUID Patterns Handled

Notion exports append UUIDs to every filename. This script handles both formats:

| Pattern | Example | Result |
|---------|---------|--------|
| Full 32-char hex | `My Note 0bfa792fd3e64ff385928f7b04c96cc9.md` | `My Note.md` |
| Abbreviated 8-char | `My Note d9ed-8f45/` | `My Note/` |
| With `_all` suffix | `Reading a4810d91_all.csv` | `Reading_all.csv` |

---

## Recommended Obsidian Plugins

After migration, install these from Obsidian's Community Plugins:

| Plugin | Purpose |
|--------|---------|
| **Dataview** | Powers the auto-generated index pages and home dashboard |
| **Folder Notes** | Click a folder to open its index note |
| **Excalidraw** | Whiteboard / mind maps embedded in notes |
| **Kanban** | Kanban board for task management |
| **Templater** | Dynamic note templates |
| **Iconize** | Add emoji/icons to folders |
| **Calendar** | Sidebar calendar for daily notes |

---

## Gotchas & Known Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| Some files still have UUIDs after Step 2 | Name collision — a clean version already exists in the same folder | Expected behavior; the duplicate is the Notion "database view" export. Review and delete manually. |
| Internal links point to wrong notes after reorganization | Obsidian wiki links resolve by note title globally — works as long as titles are unique | If two notes share a title, use `[[Title\|display]]` with folder path: `[[folder/Title]]` |
| Images show as broken in Obsidian | Step 5 converts image paths to `![[filename]]`; Obsidian must have "Files & Links → New link format → Shortest path" enabled | Enable **Settings → Files & Links → Use wikilinks** in Obsidian |
| `config.yml` has no effect | `pyyaml` is not installed | Run `pip install pyyaml` |
| Database CSV files cluttering folders | Notion exports each database as a `.csv` alongside the `.md` files | Delete or archive the `.csv` files if not needed |
| Step 4 doesn't move a page | The page name in `config.yml` doesn't exactly match the cleaned filename | Run `--dry-run` first to see what names exist after Step 2 |

---

## License

MIT
