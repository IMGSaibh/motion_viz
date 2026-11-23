# motion_viz

Parsing, conversion and visualization of motion capture files with FastAPI
backend and ThreeJS Engine frontend.

For SMPL-X fitting and synchronized body-mesh playback, see [SMPL.md](SMPL.md).

# Requirements

- Python >=3.12
- Node.js 18+ (npm)
- Poetry (for Python environment management)
- Visual Studio Build Tools 2022

# Installation (using vs code editor is recommended)

## Create data folder

```bash
mkdir data
```

## Frontend

```bash
cd src/frontend
npm install
```

## Backend

```bash
cd src/backend
poetry install
```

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

Die Konvertierung verwendet **SMPL-X** mit einem geschlechtsneutralen Körpermodell
und VPoser als Pose-Prior. Aus den Gelenkpositionen der NPY-Datei werden die
Körperform, die Körperpose sowie die globale Rotation und Verschiebung geschätzt.
Anschließend wird für jeden Frame das vollständige Körpermesh berechnet.
Die Quaternion-Kanäle der NPY-Datei werden für dieses positionsbasierte Fitting
nicht verwendet.

## Voraussetzungen

- Die Bewegung liegt als `data/npy/<name>.npy` mit der Form
  `(Frames, Gelenke, 7)` vor: `[x, y, z, qx, qy, qz, qw]`.
- Die zugehörige Gelenkdefinition liegt unter `data/skeletons/<name>.json`.
  Der Frontend-Auftrag erkennt die vorhandenen XSens- und BVH-Gelenknamen und
  benötigt eine Zuordnung zu allen 22 SMPL-X-Körpergelenken. Unbekannte Skelette
  werden mit einer Fehlermeldung gemeldet und benötigen ein eigenes Mapping.
- Die lizenzierten SMPL-X-Modelle liegen unter
  `src/backend/models_smplx_v1_1/models/smplx/`.
- Die VPoser-v1-Dateien liegen unter `src/backend/vposer_v1_0/`.
- Die separate Python-Umgebung `.venv-smpl` und die externen Quellcodes sind
  eingerichtet. Das Setup-Skript verwendet standardmäßig Python 3.13:

```powershell
# Im Repository-Hauptverzeichnis ausführen; installiert die Fitting-Abhängigkeiten.
& ./src/backend/smpl/setup_environment.ps1
```

Die normale Backend-Umgebung bleibt davon getrennt. Weitere Details zur
Einrichtung stehen in [SMPL.md](SMPL.md).

## Konvertierung über das Frontend

1. Backend und Frontend starten.
2. In der oberen Leiste **Convert NPY to SMPL-X** anklicken.
3. **FPS**, **Position units** und **Coordinate system** einstellen.
4. **Start conversion** drücken. Der Auftrag verarbeitet alle NPY-Dateien in
   `data/npy` nacheinander und zeigt den Fortschritt sowie Fehler pro Datei an.
5. Nach Abschluss die ursprüngliche NPY-Datei erneut über **SELECT FILE** auswählen.
   Das zugehörige Mesh wird automatisch geladen; ein separater SMPL-Dateieintrag
   ist nicht erforderlich.

Vollständige vorhandene Meshes werden übersprungen. Fehlerhafte vorhandene Exporte
werden gemeldet und bleiben erhalten. Die Quell-NPY-Dateien werden nicht verändert.
Das Schließen des Dialogs beendet die Konvertierung nicht; das Backend muss
weiterlaufen. Beim Stoppen des Backends wird der laufende Fitting-Prozess beendet.

## Verwendete Einstellungen für `bhand_pull.npy`

Für die bereits durchgeführte vollständige Konvertierung wurden folgende Werte
verwendet. Die konkreten Eingaben sind in
`data/smpl_fits/bhand_pull_sequence/run.json` protokolliert.

| Einstellung | Verwendeter Wert | Bedeutung / Frontend-Auswahl |
| --- | --- | --- |
| FPS | `60` | Wiedergaberate; im Frontend ebenfalls Standardwert. NPY enthält keine FPS-Metadaten. Für andere Aufnahmen die tatsächliche Rate eintragen. |
| Positionseinheit | Meter, `scale = 1.0` | Im Frontend **Meters** wählen, um diesen Wert explizit zu verwenden. |
| Koordinatensystem | `left` | Im Frontend **Left-handed (reflected axes)** wählen. Die vorhandenen XSens-Daten wurden durch einen Y/Z-Achsentausch gespiegelt. |
| Modell | `smplx`, `gender = neutral` | Geschlechtsneutrales SMPL-X-Modell. |
| Frames | Alle `8.225` | Keine Ausdünnung und keine Beschränkung auf einen Ausschnitt. |
| Körperform | Einmal im ersten Frame geschätzt | Dieselben Formparameter werden für die gesamte Aufnahme verwendet. |
| Pose-Prior | VPoser v1, aktiviert | Regularisiert die geschätzten Körperposen. |
| Rechenmodus | CPU, `float32`, 4 Threads | CUDA und Kollisionsprüfung sind deaktiviert. |
| Finger und Gesicht | Kein separates Fitting | Hand-, Gesichts-, Kiefer- und Augenparameter bleiben fixiert. Die Mesh-Geometrie ist trotzdem vorhanden. |

**Auto** ist im Frontend die Voreinstellung für Einheiten und Koordinatensystem.
Bei `bhand_pull.npy` erkennt sie ebenfalls `scale = 1.0` und `left`.
Die Einheitenerkennung verwendet Knochenlängen und eine angenommene erwachsene
Körpergröße. Bekannte Einheiten daher direkt auswählen, besonders bei Kindern
oder ungewöhnlichen Körpermaßen. Verfügbare Skalierungen nach Metern sind
`1` für Meter, `0.1` für Dezimeter, `0.01` für Zentimeter und `0.001` für Millimeter.
Beim Export werden die Mesh-Koordinaten wieder in die ursprüngliche Einheit
zurückgerechnet, damit Mesh und Skelett übereinanderliegen.

Die linkshändigen Daten werden vor dem Fitting in ein rechtshändiges
Koordinatensystem überführt. Beim Export wird diese Transformation rückgängig
gemacht und die Dreiecksreihenfolge korrigiert. Die anfängliche Körperausrichtung
wird aus Becken, Hüften und Oberkörper bestimmt. Die Kopfausrichtung wird aus
Schulterlinie und Hals-Kopf-Achse geschätzt; eine unabhängig davon gedrehte
Blickrichtung lässt sich ohne zusätzliche Messdaten nicht rekonstruieren.

### Optimierungseinstellungen

Die Konvertierung besteht aus einer Kalibrierung der Körperform und einer
anschließenden Batch-Verarbeitung der gesamten Aufnahme. Deshalb unterscheiden
sich die Batch-Größen in der YAML-Konfiguration und im Sequenz-Aufruf.

| Phase | Einstellungen |
| --- | --- |
| Kalibrierung des ersten Frames | [fit_smplx_cpu.yaml](src/backend/smpl/fit_smplx_cpu.yaml): Batch-Größe `1`, L-BFGS, Lernrate `1.0`, `maxiters = 15`, `ftol = gtol = 1e-7`. |
| Sequenz-Fitting | [smpl_sequence.py](src/backend/smpl_sequence.py): Batch-Größe `128`, `200` Adam-Schritte pro Batch; Lernrate `0.03` für Pose-Latents und Rotation, `0.01` für Verschiebung. |
| Verfeinerung | Anschließend L-BFGS mit maximal `120` Iterationen pro Batch und `strong_wolfe`-Liniensuche. |
| Zeitliche Regularisierung | Eine zusätzliche Strafe für Pose-Unterschiede benachbarter Frames reduziert Sprünge. |
| Mesh-Berechnung | Vollständiges SMPL-X-Mesh für jeden Frame, intern in Gruppen von `16` Frames. |

Im Sequenz-Fitting hat der quadratische Gelenkpositionsfehler den Faktor `2500`.
Der VPoser-Prior wird während Adam von `40.4` über `5.74` auf `0.478` abgesenkt;
sein quadratischer Koeffizient gewichtet die Pose-Latents. Hinzu kommen ein
Winkel-Prior mit Faktor `0.317 * prior` und die zeitliche Regularisierung mit
Faktor `1`. Die Einstellungen für die anfängliche Formkalibrierung stehen
vollständig in der verlinkten YAML-Datei. Diese technischen Parameter werden
aktuell im Code beziehungsweise über den CLI-Aufruf eingestellt, nicht im
Frontend-Dialog.

## Dieselbe Konvertierung per Python starten

Dieser PowerShell-Aufruf zeigt die für `bhand_pull.npy` gewählten Einstellungen.
Alle Pfade gelten relativ zum Repository-Hauptverzeichnis:

```powershell
$env:PYTHONPATH = 'src'
.venv-smpl/Scripts/python.exe -u -m backend.smpl_sequence `
  --motion data/npy/bhand_pull.npy `
  --fps 60 `
  --scale 1.0 `
  --source-handedness left `
  --repo data/smpl_tools/smplifyx-skeleton `
  --config src/backend/smpl/fit_smplx_cpu.yaml `
  --mapping src/backend/smpl/andy_joint_mapping.json `
  --models src/backend/models_smplx_v1_1/models `
  --vposer src/backend/vposer_v1_0 `
  --output data/smpl_fits/bhand_pull_sequence `
  --batch-size 128 --steps 200 --threads 4
```

Das hier verwendete Andy-Mapping passt auch zu `bhand_pull.npy`, weil beide
dieselben 23 Gelenknamen und Indizes besitzen. Es ist kein universelles Mapping
für beliebige NPY-Dateien. Der Frontend-Auftrag erstellt stattdessen für jede
Datei ein Mapping anhand ihrer eigenen Skelettdefinition.

Da `bhand_pull.npy` bereits konvertiert ist, verweigert dieser Aufruf einen
erneuten Export unter demselben Namen. Für eine weitere Aufnahme `--motion`,
`--mapping` und `--output` entsprechend anpassen. Ein passender unvollständiger
Sequenz-Lauf kann anhand seiner Parameter-Checkpoints fortgesetzt werden;
Datei-, Mapping- und Konfigurations-Hashes verhindern die Wiederverwendung mit
anderen Eingaben.

## Ergebnisse und Kontrolle

- `data/npy/<name>.smpl.json`: FPS, Framezahl, Mesh-Topologie und Verweis auf die
  Vertexdatei.
- `data/npy/<name>.smpl.<id>.bin`: Vertexpositionen aller Frames als
  Little-Endian-Float32.
- CLI-Aufruf für `bhand_pull`: Einstellungen und Qualitätswerte unter
  `data/smpl_fits/bhand_pull_sequence/run.json` und `validation.json`.
- Frontend-Aufträge: Logs und Checkpoints unter
  `data/smpl_fits/frontend/<job-id>/<name>/`, Qualitätswerte unter
  `fit/validation.json` und Einstellungen unter `fit/run.json`.

Für `bhand_pull.npy` enthält der Export alle 8.225 Frames mit jeweils 10.475
Vertices. Die mittlere Abweichung der zugeordneten Gelenke beträgt etwa
**4,50 cm**, das 95. Perzentil **8,16 cm** und die maximale Abweichung **10,89 cm**.
Diese Werte beschreiben den Fit dieser Aufnahme und sind keine garantierte
Genauigkeit für andere Daten oder die rekonstruierte Körperoberfläche.

Die unkomprimierte Mesh-Datei ist etwa **1,03 GB** groß. Der Viewer lädt derzeit
die vollständige Vertexdatei in den Arbeitsspeicher; entsprechend benötigen lange
Aufnahmen mehr Ladezeit und Speicher. Nach einer Konvertierung eine bereits
geöffnete Bewegung erneut auswählen, damit der Viewer den neuen Export lädt.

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
