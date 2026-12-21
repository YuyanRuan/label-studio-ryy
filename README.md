# label-studio-ryy

Customized toolkit for **Label Studio 1.23.0** (no Label Studio source code modifications required): local image serving launcher, Tampermonkey review/navigation userscripts, labeling interface XML templates, and task generation / DB export utilities for multiplex pathology / DAPI tile QC.

## Repository Layout

```text
label-studio-ryy/
├── README.md                    # Quick start & new-machine initialization
├── SETUP.md                     # Detailed Windows setup & troubleshooting guide
├── start_label_studio.bat       # Windows launcher with local file serving enabled
├── configs/
│   ├── label_config_usable.xml  # 9-class multi-label + unsure / usable / un-usable
│   ├── label_config_simple.xml  # 9-class multi-label + unsure
│   ├── label_config_review.xml  # Review template showing previous round labels
│   └── label_config.xml         # Full template with BrushLabels
├── userscripts/
│   ├── ls_next_task.user.js     # v1.8.1: Prev/Next/Back/Jump buttons, hotkeys, auto-save
│   └── ls_auto_usable.user.js   # v1.0: Auto-toggle usable / un-usable when category changes
└── scripts/
    ├── make_tasks.py            # Scan image folder -> tasks.json
    ├── make_round2_tasks.py     # Build pre-annotated tasks from manifest.csv
    ├── make_review_tasks.py     # Build review tasks from exported JSON
    ├── add_choice.py            # Add new choice values/keys to an existing project
    ├── export_from_db.py        # Read-only export directly from SQLite (no token needed)
    ├── export_to_tile_labels.py # Convert Label Studio JSON export -> tile label format
    └── review_pipeline.py       # Distribution stats & thumbnail overview for exported CSV
```

---

## New Machine Initialization

### 1. Install Python & Label Studio
Use Python **3.10 – 3.12** (Anaconda / Miniconda recommended; avoid <=3.9 and >=3.13):

```powershell
pip install label-studio==1.23.0
pip install pillow pandas numpy
```

### 2. Configure Local Image Serving
Edit the `SETTINGS` block at the top of `start_label_studio.bat`:
- `DATA_ROOT`: set to the parent directory that contains your image folders (e.g. `E:\codex_data`, the folder containing `00_artifacts\`).
- `CONDA_ACTIVATE` / `CONDA_ENV`: leave `CONDA_ACTIVATE` empty if Anaconda/Miniconda is installed in a standard location; set `CONDA_ENV` if you installed Label Studio in a non-`base` conda env.

Double-click `start_label_studio.bat` to start at `http://localhost:8080`.

> **Note**: Label Studio 1.23 evaluates `LABEL_STUDIO_LOCAL_FILES_*` before loading `.env`, so always launch via `start_label_studio.bat` (or export those two env vars manually on Linux/macOS):
> ```bash
> export LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED=true
> export LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT=/path/to/data_root
> label-studio start
> ```

### 3. Install Tampermonkey Userscripts
1. Install the **Tampermonkey** browser extension (Chrome or Edge).
2. Open the extension's **Details** page:
   - Enable **Allow User Scripts** (or Developer Mode on older browsers).
   - Set **Site access** to **On all sites**.
3. Create a new userscript and paste `userscripts/ls_next_task.user.js`, then save (`Ctrl+S`).
   - Shortcuts: `Alt+↓` next, `Alt+↑` prev, `Alt+←` back, `Alt+→` forward, `Alt+G` jump to N.
   - Auto-saves modified annotations before moving to the next task.
4. *(Optional)* Create a second userscript for `userscripts/ls_auto_usable.user.js` if you want `usable` / `un-usable` auto-synced when editing `category`.
5. Refresh `http://localhost:8080` (`Ctrl+F5`) and confirm the bottom-right toast appears.

### 4. Account & Project Setup
1. Sign up for a local account at `http://localhost:8080`.
2. *(Optional)* Set Enter to submit: **Avatar → Account & Settings → Hotkeys → Annotation Actions → Submit Annotation → `enter`**.
3. Create a project:
   - **Labeling Setup → Custom template → Code**: paste `configs/label_config_usable.xml` (or `configs/label_config_simple.xml`) and save.
   - **Settings → Cloud Storage → Add Source Storage → Local files**: enter the absolute image directory path (**uppercase drive letter on Windows**, must be a subdirectory of `DATA_ROOT`), click **Check Connection → Add Storage** (**do NOT click Sync Storage**).
   - **Import**: upload your generated `tasks.json`.

### 5. Migrating Existing Annotations (Optional)
Stop Label Studio on both machines and copy:
- `%LOCALAPPDATA%\label-studio\label-studio\label_studio.sqlite3`
- `%LOCALAPPDATA%\label-studio\label-studio\media\`

If `DATA_ROOT` changed on the new machine, update the Local Files storage path inside each project's **Settings → Cloud Storage**.

---

## Common CLI Commands

```powershell
# 1. Generate tasks from an image folder
python scripts/make_tasks.py <image_dir> --root <DATA_ROOT> --pattern "*__comb.png" -o tasks.json

# 2. Export annotations directly from local SQLite (read-only, no API token needed)
python scripts/export_from_db.py --project 16 -o ./exports
python scripts/export_from_db.py --project 16 --limit 2000 -o ./exports

# 3. Add a new choice to an existing project
$env:LS_TOKEN = "<personal-access-token>"
python scripts/add_choice.py --project 16 --key category --value new_label
```

For full Windows troubleshooting (Python version issues, Edge Tampermonkey, local file 404s), see [SETUP.md](SETUP.md).
