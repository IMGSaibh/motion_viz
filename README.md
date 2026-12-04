# motion_viz

Parsing, conversion and visualization of motion capture files with FastAPI
backend and ThreeJS Engine frontend.

For SMPL-X fitting and synchronized body-mesh playback, see [SMPL.md](SMPL.md).

# Installation

Alle Befehle gelten ab dem Repository-Hauptverzeichnis, sofern nicht anders angegeben.

## Voraussetzungen

- Git, Node.js 18+ mit npm und Poetry.
- Python >= 3.12 für das Backend; **Python 3.13 für das SMPL-X-Setup**.
- Unter Windows: Visual Studio Build Tools 2022.
- Für `bash setup.sh`: Bash (Linux/macOS, WSL oder Git Bash unter Windows).
- Zugriff auf das [Motionstack-Repository](https://gitlab.hrz.tu-chemnitz.de/edscher--tu-dresden.de/motionstack).

Motionstack wird per SSH installiert. Falls noch kein SSH-Schlüssel vorhanden ist,
mit `ssh-keygen -t ed25519` einen erstellen (vorhandene Schlüssel nicht überschreiben)
und den **öffentlichen** Schlüssel (`~/.ssh/id_ed25519.pub`) im GitLab-Profil unter
**SSH Keys** hinterlegen. Der Account benötigt außerdem Zugriff auf das Repository.
Vor der Installation prüfen:

```bash
ssh -T git@gitlab.hrz.tu-chemnitz.de
git ls-remote git@gitlab.hrz.tu-chemnitz.de:edscher--tu-dresden.de/motionstack.git HEAD
```

## Backend und SMPL-X

```bash
bash setup.sh
```

Installiert das Backend mit Poetry und das CPU-Fitting separat in `.venv-smpl`,
einschließlich externer Werkzeuge und Kompatibilitätskorrekturen. Das Skript legt
auch die Datenordner an; abweichende vorhandene Checkout-Revisionen führen zum
Abbruch. Optional Python wählen:
`SMPL_PYTHON=/path/to/python3.13 bash setup.sh`.

**Zusätzlich erforderlich:** lizenzierte SMPL-X- und VPoser-Dateien gemäß
[SMPL.md – Modelle einrichten](SMPL.md#modelle-einrichten) herunterladen und entpacken.
Diese werden nicht automatisch installiert.

Für die reine Wiedergabe vorhandener Exporte genügt stattdessen `poetry install`;
den Ordner `data` bei Bedarf vorher anlegen.

## Frontend

```bash
cd src/frontend
npm install
```

## Starten

In zwei Terminals, jeweils zunächst im Repository-Hauptverzeichnis:

```bash
poetry run uvicorn backend.main:app --reload --app-dir src
```

```bash
cd src/frontend
npm run dev
```

Die von Vite angezeigte Adresse öffnen (standardmäßig `http://localhost:5173`).
Alternativ die folgende VS-Code-Konfiguration verwenden und den Poetry-Interpreter
für das Backend auswählen.

## create launch.json

```json
{
  "version": "0.2.0",
  "compounds": [
    {
      "name": "Run Backend + Frontend",
      "configurations": ["Run FastAPI (uvicorn)", "Vite Frontend"]
    }
  ],
  "configurations": [
    {
      "name": "Run FastAPI (uvicorn)",
      "type": "debugpy",
      "request": "launch",
      "module": "uvicorn",
      "args": ["backend.main:app", "--reload", "--app-dir", "src"],
      "cwd": "${workspaceFolder}",
      "env": {
        "PYTHONPATH": "${workspaceFolder}/src"
      },
      "console": "integratedTerminal"
    },
    {
      "name": "Vite Frontend",
      "type": "node",
      "request": "launch",
      "cwd": "${workspaceFolder}/src/frontend",
      "runtimeExecutable": "npm",
      "runtimeArgs": ["run", "dev"],
      "console": "integratedTerminal"
    }
  ]
}
```

## Optional

- Install packages:
  - ESlint
  - Prettier - Code Formatter
  - Even Better TOML

### create workspace settings.json for prettier plugin (autoformat code)

```json
{
  "editor.formatOnSave": true,
  "[typescript]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "[typescriptreact]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "[javascript]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "[javascriptreact]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "[html]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  }
}
```

### create .prettierrc file in root of worksapce for prettier plugin (autoformat code)

```json
{
  "tabWidth": 2,
  "semi": true,
  "singleQuote": true,
  "trailingComma": "es5",
  "jsxSingleQuote": false,
  "printWidth": 100
}
```

# NPY in SMPL-X konvertieren

1. [SMPL-X einrichten](SMPL.md#local-setup) und lizenzierte Modelle hinterlegen.
2. Bewegungen als `data/npy/<name>.npy` und zugehörige Gelenkdefinitionen als
   `data/skeletons/<name>.json` ablegen. Erwartetes NPY-Format:
   `(Frames, Gelenke, 7)` mit `[x, y, z, qx, qy, qz, qw]`.
3. Backend und Frontend starten, **Convert NPY to SMPL-X** öffnen, tatsächliche
   **FPS**, **Position units** und **Coordinate system** wählen und
   **Start conversion** drücken.
4. Nach Abschluss die ursprüngliche NPY-Datei über **SELECT FILE** erneut auswählen;
   das Mesh wird automatisch mitgeladen.

Alle NPY-Dateien werden nacheinander verarbeitet. XSens- und BVH-Gelenknamen werden
automatisch zugeordnet; andere Skelette benötigen ein eigenes CLI-Mapping.
Vollständige Exporte werden übersprungen, fehlerhafte Exporte gemeldet und erhalten.
Das Schließen des Dialogs beendet den Auftrag nicht; das Backend muss weiterlaufen.

Für `bhand_pull.npy`: **60 FPS**, **Meters**, **Left-handed (reflected axes)**.
Auto erkennt bei dieser Aufnahme dieselben Werte. Bei bekannten Einheiten diese
explizit wählen; Auto schätzt sie anhand erwachsener Körpermaße.

[SMPL.md](SMPL.md) enthält Modell-Downloads, CLI-Aufrufe, Mapping, Exportpfade und
technische Grenzen. Das Fitting nutzt Gelenkpositionen; die NPY-Quaternionen werden
nicht verwendet. Lange Mesh-Aufnahmen benötigen viel Arbeitsspeicher, da der Viewer
den vollständigen Export lädt (`bhand_pull`: etwa 1,03 GB).

# Hotkeys

The active profile is shown in the top bar. The application starts with the RULA
profile active. Press `Tab` to cycle through Play, RULA, and OWAS profiles.

## Available in all profiles

| Key                          | Action                                                       |
| ---------------------------- | ------------------------------------------------------------ |
| `Tab`                        | Cycle between the Play, RULA, and OWAS profiles               |
| `Space`                      | Play or pause the motion                                     |
| `Left Arrow` / `Right Arrow` | Move one frame backward or forward                           |
| `S`                          | Stop playback and return to frame 0                          |
| `R`                          | Reset the engine, current motion, labels and selections      |
| `P`                          | Toggle the frame-preview rendering                           |
| `D`                          | Print the Three.js scene components to the developer console |

## RULA profile

The number keys use a two-step workflow: first select a RULA category, then
select a feature in that category.

| Key      | Action at category selection                                |
| -------- | ----------------------------------------------------------- |
| `1`      | Upper arm                                                   |
| `2`      | Lower arm                                                   |
| `3`      | Wrist                                                       |
| `4`      | Neck                                                        |
| `5`      | Trunk                                                       |
| `6`      | Legs                                                        |
| `Escape` | Cancel the active category and return to category selection |
| `Enter`  | Save the current RULA label                                 |

Available feature keys after selecting a category:

| Category  | Primary feature | Optional feature toggle |
| --------- | --------------- | ----------------------- |
| Upper arm | `1`-`5`         | `6`-`8`                 |
| Lower arm | `1`-`3`         | -                       |
| Wrist     | `1`-`3`         | `4`                     |
| Neck      | `1`-`4`         | `5`-`6`                 |
| Trunk     | `1`-`4`         | `5`-`6`                 |
| Legs      | `1`             | -                       |

## OWAS profile

The number keys use the same two-step workflow: first select a category, then
select a feature in that category. OWAS has no optional category features.

| Key      | Action at category selection                                |
| -------- | ----------------------------------------------------------- |
| `1`      | Back                                                        |
| `2`      | Arms                                                        |
| `3`      | Legs                                                        |
| `4`      | Load                                                        |
| `Escape` | Cancel the active category and return to category selection |
| `Enter`  | Save the current OWAS label                                 |

Available feature keys after selecting a category:

| Category | Feature keys |
| -------- | ------------ |
| Back     | `1`-`4`      |
| Arms     | `1`-`3`      |
| Legs     | `1`-`7`      |
| Load     | `1`-`3`      |

Dragging on the frame slider in either labeling profile creates a label range.
Unmodified `Left Arrow` and `Right Arrow` move the playhead by one frame without
changing the range; after holding either key for one second, each repeat moves
the playhead by 10 frames.
Hold `Ctrl` with `Right Arrow` or `Left Arrow` to extend the range by 10 frames
at the corresponding edge and move the playhead there. With no range selected,
the current playhead is the starting edge, matching a slider drag.
Use `Shift` with an arrow key to move the range end by 10 frames, or `Ctrl+Shift`
with an arrow key to move the range start. Use `Alt` with an arrow key to jump
to the next or previous labeled frame.

# Architecture - React Container-Presenter Pattern

The FastAPI backend exposes feature-oriented routers and serves the data files
used by the frontend. The React frontend separates HTTP transport,
orchestration, presentation and the React-independent Three.js engine.

### backend

```text
src/backend/
|-- api/                 # FastAPI routers for files, conversion, labels and training
|-- json_schema/         # label schema and schema helpers
`-- main.py              # FastAPI setup, static mounts and router registration
```

### frontend

```text
src/frontend/src/
|-- api/
|   |-- api_motion_files.ts   # motion-file and conversion requests
|   |-- api_motion_labels.ts  # label requests
|   `-- api_response.ts       # shared response validation
|-- hooks/                    # feature-specific React Query hooks
|-- container/                # state, event handling and feature orchestration
|-- components/
|   |-- presenter/            # layout and composition of UI widgets
|   |-- widgets/              # slider and label-list UI
|   |-- widgets_topbar/       # top-bar UI
|   `-- widgets_ergo_methods/ # ergonomic-method controls
|-- context/                  # state shared by distant components
|-- domain/                   # UI-independent types and label/hotkey rules
|-- threeJS/
|   |-- components/           # cameras and scene objects
|   |-- system/               # renderer, resize handling and engine loop
|   |-- motion_loader/        # BVH, FBX and NPY loading
|   |-- motion_player/        # BVH, FBX and NPY playback
|   `-- three_js_manager.ts   # interface between React and the Three.js engine
|-- utils/                    # shared frontend utilities
|-- app.tsx                   # providers, scene and application containers
`-- main.tsx                  # React entry point
```

Containers connect contexts, hooks and the Three.js manager to presenters.
Presenters compose UI-only widgets. API calls stay in `api/` and are exposed to
containers through hooks; Three.js lifecycle and playback logic remain in
`threeJS/`.
