# SMPL-X mesh playback

The viewer supports a baked SMPL/SMPL-X mesh next to an existing NPY motion.
Select the original NPY file as usual. If `data/npy/example.smpl.json` exists,
its mesh is displayed together with the skeleton. Playback, seeking and thumbnails
use the same frame index. No new server endpoint or frontend package is required.
An absent sidecar preserves skeleton playback; an invalid sidecar produces a load
error rather than silently showing an incorrect mesh.

## Convert from the frontend

Use **Convert NPY to SMPL-X** in the top bar, then **Start conversion**.
The dialog supplies FPS (default 60), position units and coordinate handedness.
NPY does not contain timing metadata, so set the actual FPS for the recordings.
Auto units estimate an adult body size from bone lengths; select known units
for children, unusual body dimensions or datasets whose units are known.

The backend processes every `data/npy/*.npy` file sequentially in the separate
`.venv-smpl` environment. It matches the names in each file's
`data/skeletons/<name>.json` to the SMPL-X body joints. The existing XSens and
BVH joint names are supported. Missing/ambiguous joints or coordinates produce
a visible per-file error; the remaining files continue. Units and handedness
can be overridden in the dialog. Unsupported skeletons need an explicit mapping
and can still be converted using the CLI below.

The dialog displays preparation, pose fitting, mesh export and the result for
each file. Closing it does not cancel the job. Refreshing the frontend reconnects
to the active job; repeated starts reuse the active job rather than spawning
another worker. A backend shutdown stops the owned fitting process tree and
marks unfinished files as failed. Job status is held by the single local backend
process; completed meshes and logs remain on disk.

Complete existing mesh exports are skipped. Incomplete or invalid existing
outputs are reported and preserved rather than overwritten. Source NPY files
are never changed. Finished meshes load when their existing NPY entry is selected
again; no `_aligned`, `_corrected` or other selectable copies are created.
Worker logs, mappings and checkpoints are stored under
`data/smpl_fits/frontend/<job-id>/`.

The new endpoints are `POST /api_smpl_conversion/start` with
`{"fps":60,"scale":"auto","handedness":"auto"}` and
`GET /api_smpl_conversion/status`. The start endpoint returns immediately with
the job snapshot; the frontend polls while it is running. The regular backend
does not import PyTorch or VPoser for this workflow; the worker uses the configured
separate fitting environment. Set up that environment and licensed models as
described below before starting a conversion.

## Local Windows setup

The standalone CPU environment is `.venv-smpl`; the application environment and
its package/lock files remain separate. The supplied model files are expected at:

- `src/backend/models_smplx_v1_1/models/smplx/`
- `src/backend/vposer_v1_0/`

Both model directories, `.venv-smpl` and the external checkouts under
`data/smpl_tools` are ignored by Git. To reproduce the environment with Python 3.13:

```powershell
& ./src/backend/smpl/setup_environment.ps1
```

This script installs CPU PyTorch from its official index, pins the fitting
packages, and checks the three external repository revisions. It preserves
existing checkouts and refuses a different revision. `prepare_dependencies.py`
applies these explicit compatibility fixes to the isolated dependencies:

- Configer 1.4.1: remove its unused, removed `setuptools.convert_path` import.
- VPoser `cvpr19`: replace the obsolete PyTorch 1.1/training/rendering dependencies
  with the inference dependencies actually used here. This environment is for
  fitting, not VPoser training or its optional renderers.
- Torchgeometry 0.1.2: replace Boolean subtraction with Boolean inversion in
  rotation conversion, as described in the fitting repository's README.

The installed stack passed `pip check`, SMPL-X/VPoser forward and backward
evaluation, and a real three-frame fit. The local file
`data/npy/andy_60_re_smpl_preview.npy` contains original frames 0, 10 and 20 from
`andy_60_re.npy`. Select **andy_60_re_smpl_preview.npy** in the existing file menu
to load its mesh. This is a small local preview; the complete source recording
has not been fitted. Its exported FPS is 6, following the existing viewer's
60-FPS source convention and the stride of 10.

The extra `_aligned`, `_orientation` and `_corrected` NPY test variants and their
skeleton definitions have been archived under `data/smpl_fits/andy_debug/`.
Only `andy_60_re_smpl_preview.npy` remains in the file selection. Mesh binaries
referenced by that preview remain available in `data/npy/`.
An example CPU command for the preview is:

```powershell
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
.venv-smpl/Scripts/python.exe src/backend/smpl_pipeline.py fit `
  --motion data/npy/andy_60_re_smpl_preview.npy `
  --fps 6 `
  --source-handedness left `
  --repo data/smpl_tools/smplifyx-skeleton `
  --config src/backend/smpl/fit_smplx_cpu.yaml `
  --mapping src/backend/smpl/andy_joint_mapping.json `
  --output data/smpl_fits/preview_cpu_corrected
```

The command intentionally refuses to overwrite the completed preview. Use a
fresh motion/output name for another experiment. The committed mapping matches
the joint IDs/names of `data/skeletons/andy_60_re.json`, including approximate
spine correspondences; it is not a universal mapping for other skeletons.

The corrected preview completed with no failed frames in about 40 seconds on
this CPU. Across its 22 mapped joints per frame, mean position error was 3.65 cm
and maximum error was 9.20 cm. These measurements establish a working integration,
not a guarantee of fitting accuracy for other recordings. Local diagnostics are
in `data/smpl_fits/preview_cpu_corrected/validation.json` and `preview.png`.

## Complete recordings: bhand_pull

For full recordings, use the batch fitter from the repository root:

```powershell
$env:PYTHONPATH = 'src'
.venv-smpl/Scripts/python.exe -u -m backend.smpl_sequence `
  --motion data/npy/bhand_pull.npy `
  --fps 60 `
  --source-handedness left `
  --repo data/smpl_tools/smplifyx-skeleton `
  --config src/backend/smpl/fit_smplx_cpu.yaml `
  --mapping src/backend/smpl/andy_joint_mapping.json `
  --models src/backend/models_smplx_v1_1/models `
  --vposer src/backend/vposer_v1_0 `
  --output data/smpl_fits/bhand_pull_sequence `
  --batch-size 128 --steps 200 --threads 4
```

`bhand_pull` has 8,225 frames and the same 23 named joints as the Andy mapping.
All frames are fitted without subsampling. FPS is configured to match the
existing 60-FPS viewer convention; NPY itself does not store timing metadata.
Select the existing **bhand_pull.npy** entry to display the completed mesh.
The generated manifest and binary are siblings of the original NPY file; all
bootstrap data, parameter checkpoints and quality measurements stay under
`data/smpl_fits/bhand_pull_sequence/`, outside the file selection.

The completed recording has mean joint error 4.50 cm, 95th percentile 8.16 cm
and maximum 10.89 cm across the mapped joints. Export checks verify the unchanged
source file, all 8,225 frames, finite coordinates, correct triangle winding and
head-frame orientation. Six sampled mesh frames, including the last frame, are
also reconstructed from the saved SMPL-X parameters for comparison.

The batch fitter first calibrates one shared body shape with the upstream fitter.
It then optimizes VPoser latents, global rotation and translation in batches,
using Adam followed by L-BFGS and a neighboring-frame pose penalty. During
optimization it uses SMPL-X's exact body-joint transforms instead of evaluating
all mesh vertices. It checks these joint positions against the full SMPL-X model
before starting. The final mesh is evaluated with the full model for every frame,
with the same handedness and head-orientation corrections as the preview.

The fitter saves parameter checkpoints and can resume a matching unfinished run.
Source, mapping and configuration hashes prevent accidental reuse with different
inputs. A completed sidecar is never overwritten. The complete uncompressed
`bhand_pull` mesh uses about 1.03 GB. The browser retains one vertex buffer rather
than duplicating it, but still loads the complete recording into memory.

## Coordinate handedness and facing direction

Motionstack's `change_updir` converts Z-up positions to Y-up by swapping Y and Z
without a sign change. This has determinant -1: the result is a reflection,
not a rotation. The supplied Andy NPY recording uses that reflected coordinate
system. Use `--source-handedness left` for its fitting; the default `right`
preserves the behavior for recordings already in a right-handed coordinate system.
The adapter reflects Z before fitting in SMPL-X space, then reflects it back on
export and reverses triangle winding so surface normals remain outward.

The adapter also initializes each frame's root orientation/translation from its
mapped pelvis, hips and available shoulder/neck joints. This initialization runs
after upstream's parameter reset, which otherwise discards the initial direction.
When head, neck and both shoulders are mapped, the final head orientation is
estimated from the shoulder line and neck-to-head direction. Head-joint positions
alone cannot constrain the head's own rotation; this avoids an arbitrary VPoser
head twist but cannot recover an independent gaze without additional measurements.

## Fit a motion with smplifyx-skeleton

Use a separate Python environment with the dependencies described by
[smplifyx-skeleton](https://github.com/cseeyangchen/smplifyx-skeleton).
Download the licensed SMPL-X and VPoser files yourself. This project does not
download, bundle or redistribute model files. Package installation is a separate
setup step; nothing is installed by the pipeline.

1. Have a local checkout of that repository and a working fitting configuration.
   Start with its `cfg_files/fit_smplx.yaml`. Set `model_folder` and `vposer_ckpt`
   to your downloaded files. Other relative paths resolve against the external
   checkout. Set `use_cuda: false` and `interpenetration: false` for CPU execution;
   the optional collision term requires the additional CUDA extension.
2. Create a JSON joint mapping using the IDs in `data/skeletons/example.json`.
   Each entry is `{"source_joint": 0, "model_joint": 0}`. Include the available
   body correspondences, especially pelvis, both hips, knees, ankles, shoulders,
   elbows and wrists. Do not copy source indices from another skeleton.
3. Run from this repository root, using the fitting environment's Python:

```powershell
python src/backend/smpl_pipeline.py fit `
  --motion data/npy/example.npy `
  --fps 60 `
  --repo C:/path/to/smplifyx-skeleton `
  --config C:/path/to/smplifyx-skeleton/cfg_files/fit_smplx.yaml `
  --mapping C:/path/to/joint_mapping.json `
  --output C:/path/to/fresh-fitting-output
```

SMPL-X body joint indices:

| ID | Joint | ID | Joint |
| --- | --- | --- | --- |
| 0 | pelvis | 11 | right foot |
| 1 | left hip | 12 | neck |
| 2 | right hip | 13 | left collar |
| 3 | spine 1 | 14 | right collar |
| 4 | left knee | 15 | head |
| 5 | right knee | 16 | left shoulder |
| 6 | spine 2 | 17 | right shoulder |
| 7 | left ankle | 18 | left elbow |
| 8 | right ankle | 19 | right elbow |
| 9 | spine 3 | 20 | left wrist |
| 10 | left foot | 21 | right wrist |

The adapter replaces only the external dataset input at runtime, leaving the
checkout unchanged. It uses position channels from `(frames, joints, 7)` NPY
files, fits SMPL-X bodies with VPoser, and disables hand/face fitting because
the mapping describes body joints. It also freezes expression, jaw, eye and hand
parameters: upstream otherwise optimizes them without the disabled priors,
which can severely distort the mesh. Existing source quaternion channels are
not used by this position-based fitting algorithm.

Input coordinates must use a consistent Cartesian coordinate system. Specify
`--source-handedness left` for reflected source coordinates; the fitting itself
always uses right-handed coordinates. For millimeter data,
add `--scale 0.001`: fitting receives meters and the export is converted back
to the source units to align with the existing skeleton. Supply the actual
source FPS explicitly; NPY does not contain it.

## Export existing fitting results

If you already ran the external repository, only NumPy is required:

```powershell
python src/backend/smpl_pipeline.py export `
  --motion data/npy/example.npy `
  --meshes C:/path/to/output/example/meshes `
  --fps 60
```

Meshes must use source coordinates/units and be named `000000_fit.obj`,
`000001_fit.obj`, etc. Every source frame must be present with identical vertex
ordering and triangle topology. Failed frames are rejected, never compressed
out of the timeline. Existing manifests and fitting outputs are not overwritten.
If the OBJ meshes were fitted in right-handed space for a reflected NPY source,
add `--source-handedness left` to the export command to undo that transformation.
Leave the default for meshes already expressed in the NPY source coordinate system.
For a new export, use a fresh motion/output name or manage the old sidecar yourself.

## Data format and limits

The version 1 sidecar contains `fps`, `frame_count`, `vertex_count`, flattened
triangle indices in `faces`, and a sibling binary filename in `vertices`.
The binary contains little-endian float32 XYZ coordinates in frame/vertex order.
Model evaluation happens offline; the browser updates a single indexed geometry,
recomputes normals and bounding spheres, and uses the existing render loop.
The loader owns and disposes the mesh and cancels pending requests on cleanup.

The initial implementation loads the complete binary into browser memory. A
sequence requires approximately `frames * vertices * 12` bytes on disk, plus
browser loading overhead. Start with a short clip; long recordings will need
chunked loading. A failed export can leave an unreferenced binary for inspection;
it never publishes a manifest referencing incomplete frame data.

Validation without licensed models:

```powershell
$env:PYTHONPATH = 'src'
.venv/Scripts/python.exe -m unittest discover -s src/backend/tests -p test_smpl_pipeline.py
src/frontend/node_modules/.bin/tsc.cmd --noEmit -p src/frontend/tsconfig.json
```

These checks cover the bridge/export contract and TypeScript compatibility.
The local preview additionally validates the real installed model stack and
Three.js mesh loading. Other recordings still require their own mapping and
quality/alignment checks; no browser end-to-end test has been run.
