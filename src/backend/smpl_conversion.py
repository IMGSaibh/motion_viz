"""Own the asynchronous NPY-to-SMPL-X workflow, outside HTTP and fitting code."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field, field_validator

from backend.smpl_pipeline import read_motion


class ConversionOptions(BaseModel):
    fps: float = Field(default=60, gt=0, le=1000, allow_inf_nan=False)
    scale: Literal['auto'] | float = 'auto'
    handedness: Literal['auto', 'right', 'left'] = 'auto'

    @field_validator('scale')
    @classmethod
    def validate_scale(cls, value: str | float) -> str | float:
        if value != 'auto' and (not math.isfinite(value) or value <= 0):
            raise ValueError('Scale must be finite and positive')
        return value


class ConversionFile(BaseModel):
    name: str
    phase: Literal['queued', 'preparing', 'fitting', 'baking', 'completed', 'skipped', 'failed'] = 'queued'
    frame_count: int = 0
    frames_done: int = 0
    detail: str = ''


class ConversionStatus(BaseModel):
    job_id: str | None = None
    status: Literal['idle', 'running', 'completed', 'failed'] = 'idle'
    message: str = ''
    files: list[ConversionFile] = Field(default_factory=list)


# Ordered anatomical names, including the existing XSens and BVH skeletons.
JOINT_ALIASES: tuple[tuple[str, ...], ...] = (
    ('pelvis', 'hips'), ('jlefthip', 'lefthip', 'leftupleg'), ('jrighthip', 'righthip', 'rightupleg'),
    ('jl5s1', 'spine1', 'chest'), ('jleftknee', 'leftknee', 'leftleg'), ('jrightknee', 'rightknee', 'rightleg'),
    ('jl1t12', 'spine2', 'chest2'), ('jleftankle', 'leftankle'), ('jrightankle', 'rightankle'),
    ('jt9t8', 'spine3', 'chest4', 'chest3'), ('jleftballfoot', 'leftfoot', 'lefttoe'),
    ('jrightballfoot', 'rightfoot', 'righttoe'), ('jt1c7', 'neck'),
    ('jleftt4shoulder', 'leftcollar'), ('jrightt4shoulder', 'rightcollar'), ('jc1head', 'head'),
    ('jleftshoulder', 'leftshoulder'), ('jrightshoulder', 'rightshoulder'),
    ('jleftelbow', 'leftelbow', 'leftforearm'), ('jrightelbow', 'rightelbow', 'rightforearm'),
    ('jleftwrist', 'leftwrist', 'lefthand'), ('jrightwrist', 'rightwrist', 'righthand'),
)


def map_skeleton(path: Path, joint_count: int) -> list[dict[str, int]]:
    skeleton = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(skeleton, list):
        raise ValueError('Skeleton definition must be a joint list')
    names: dict[str, int] = {}
    for joint in skeleton:
        if not isinstance(joint, dict) or not isinstance(joint.get('name'), str):
            raise ValueError('Invalid skeleton joint')
        index = joint.get('id')
        if type(index) is not int or not 0 <= index < joint_count:
            raise ValueError('Skeleton joint index is outside the NPY data')
        name = re.sub(r'[^a-z0-9]', '', joint['name'].lower())
        if name in names:
            raise ValueError(f'Ambiguous skeleton joint name: {joint["name"]}')
        names[name] = index
    mapping: list[dict[str, int]] = []
    for model_joint, aliases in enumerate(JOINT_ALIASES):
        source = next((names[name] for name in aliases if name in names), None)
        if source is None:
            raise ValueError(f'Unsupported skeleton: missing joint {aliases[0]}')
        mapping.append({'source_joint': source, 'model_joint': model_joint})
    if len({pair['source_joint'] for pair in mapping}) != 22:
        raise ValueError('Skeleton mapping reuses a source joint')
    return mapping


def infer_coordinates(targets: NDArray[np.float32], options: ConversionOptions) -> tuple[float, str]:
    # Bone lengths remain useful even when a subject bends down.
    samples = targets[np.linspace(0, len(targets) - 1, min(64, len(targets)), dtype=int)]
    length = np.linalg.norm(samples[:, 12] - samples[:, 0], axis=1)
    leg = sum(np.linalg.norm(samples[:, a] - samples[:, b], axis=1) for a, b in ((1, 4), (4, 7), (2, 5), (5, 8))) / 2
    height = float(np.median(length + leg + 2 * np.linalg.norm(samples[:, 15] - samples[:, 12], axis=1)))
    if height < 1e-8:
        raise ValueError('Cannot determine units from degenerate body geometry')
    scale = min((1.0, 0.1, 0.01, 0.001), key=lambda candidate: abs(math.log(height * candidate / 1.7))) if options.scale == 'auto' else float(options.scale)
    if not 0.35 <= height * scale <= 3.0:
        raise ValueError('Body dimensions are implausible; select the correct position units')
    handedness = options.handedness
    if handedness == 'auto':
        side = samples[:, 1] - samples[:, 2]
        up = samples[:, 12] - samples[:, 0]
        forward = (samples[:, 10] - samples[:, 7] + samples[:, 11] - samples[:, 8]) / 2
        normal = np.cross(side, up)
        denominator = np.linalg.norm(normal, axis=1) * np.linalg.norm(forward, axis=1)
        scores = np.sum(normal * forward, axis=1) / np.maximum(denominator, 1e-12)
        usable = scores[np.abs(scores) > 0.15]
        if len(usable) < max(1, len(samples) // 2) or max(float(np.mean(usable > 0)), float(np.mean(usable < 0))) < 0.8:
            raise ValueError('Coordinate handedness is ambiguous; choose left or right explicitly')
        handedness = 'right' if float(np.median(usable)) > 0 else 'left'
    return scale, handedness


def has_complete_mesh(path: Path, frame_count: int) -> bool:
    manifest_path = path.with_suffix('.smpl.json')
    if not manifest_path.exists():
        return False
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(manifest, dict):
        raise ValueError('Existing mesh metadata must be an object; existing output was preserved')
    vertices = manifest.get('vertices')
    vertex_count = manifest.get('vertex_count')
    faces = manifest.get('faces')
    fps = manifest.get('fps')
    if (
        manifest.get('version') != 1 or manifest.get('frame_count') != frame_count
        or type(vertex_count) is not int or vertex_count < 3
        or not isinstance(vertices, str) or not re.fullmatch(r'[\w.-]+\.bin', vertices)
        or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0
        or not isinstance(faces, list) or not faces or len(faces) % 3 != 0
        or not all(type(index) is int and 0 <= index < vertex_count for index in faces)
    ):
        raise ValueError('Existing mesh metadata is invalid; existing output was preserved')
    binary = path.parent / vertices
    if not binary.is_file() or binary.stat().st_size != frame_count * vertex_count * 12:
        raise ValueError('Existing mesh is incomplete; existing output was preserved')
    return True


class SmplConversionService:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[str] | None = None
        self._status = ConversionStatus()

    def snapshot(self) -> ConversionStatus:
        with self._lock:
            return self._status.model_copy(deep=True)

    def _validate_setup(self) -> None:
        required = (
            '.venv-smpl/Scripts/python.exe' if os.name == 'nt' else '.venv-smpl/bin/python',
            'data/smpl_tools/smplifyx-skeleton/main.py', 'src/backend/smpl/fit_smplx_cpu.yaml',
            'src/backend/models_smplx_v1_1/models/smplx/SMPLX_NEUTRAL.npz',
            'src/backend/vposer_v1_0/snapshots/TR00_E096.pt',
        )
        for relative in required:
            if not (self.workspace / relative).is_file():
                raise FileNotFoundError(f'SMPL-X setup is missing {relative}; see SMPL.md')

    def start(self, options: ConversionOptions) -> ConversionStatus:
        with self._lock:
            if self._status.status == 'running':
                return self._status.model_copy(deep=True)
        self._validate_setup()
        files = sorted((self.workspace / 'data/npy').glob('*.npy'))
        with self._lock:
            if self._status.status == 'running':
                return self._status.model_copy(deep=True)
            self._stop.clear()
            self._status = ConversionStatus(
                job_id=uuid.uuid4().hex, status='running' if files else 'completed',
                message='Conversion started.' if files else 'No NPY files available.',
                files=[ConversionFile(name=path.name) for path in files],
            )
            if files:
                self._thread = threading.Thread(target=self._run, args=(files, options), daemon=True)
                self._thread.start()
            return self._status.model_copy(deep=True)

    def _update(self, index: int, **changes: object) -> None:
        with self._lock:
            self._status.files[index] = self._status.files[index].model_copy(update=changes)

    def _convert(self, path: Path, index: int, options: ConversionOptions, job_root: Path) -> None:
        self._update(index, phase='preparing')
        if path.resolve().parent != (self.workspace / 'data/npy').resolve():
            raise ValueError('Motion files must reside in the NPY data directory')
        positions = read_motion(path)
        frame_count, joint_count, _ = positions.shape
        self._update(index, frame_count=frame_count)
        if has_complete_mesh(path, frame_count):
            self._update(index, phase='skipped', frames_done=frame_count, detail='SMPL-X mesh already exists.')
            return
        mapping = map_skeleton(self.workspace / 'data/skeletons' / f'{path.stem}.json', joint_count)
        targets = positions[:, [pair['source_joint'] for pair in mapping]]
        scale, handedness = infer_coordinates(targets, options)
        folder = job_root / path.stem
        folder.mkdir(parents=True, exist_ok=True)
        mapping_path = folder / 'mapping.json'
        mapping_path.write_text(json.dumps(mapping), encoding='utf-8')
        python = self.workspace / ('.venv-smpl/Scripts/python.exe' if os.name == 'nt' else '.venv-smpl/bin/python')
        command = [
            str(python), '-u', '-m', 'backend.smpl_sequence', '--motion', str(path),
            '--fps', str(options.fps), '--scale', str(scale), '--source-handedness', handedness,
            '--repo', str(self.workspace / 'data/smpl_tools/smplifyx-skeleton'),
            '--config', str(self.workspace / 'src/backend/smpl/fit_smplx_cpu.yaml'),
            '--mapping', str(mapping_path), '--output', str(folder / 'fit'),
            '--models', str(self.workspace / 'src/backend/models_smplx_v1_1/models'),
            '--vposer', str(self.workspace / 'src/backend/vposer_v1_0'),
        ]
        environment = os.environ.copy()
        environment.update(PYTHONPATH=str(self.workspace / 'src'), PYTHONUTF8='1', OMP_NUM_THREADS='4', MKL_NUM_THREADS='4')
        tail: deque[str] = deque(maxlen=12)
        self._update(index, phase='fitting', detail=f'Scale {scale:g}; {handedness}-handed coordinates.')
        with (folder / 'conversion.log').open('w', encoding='utf-8') as log:
            with self._lock:
                if self._stop.is_set():
                    raise RuntimeError('Conversion stopped with the backend.')
                process = subprocess.Popen(
                    command, cwd=self.workspace, env=environment, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', bufsize=1,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                    start_new_session=os.name != 'nt',
                )
                self._process = process
            try:
                if process.stdout is None:
                    raise RuntimeError('Could not read fitting progress')
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    if line.strip():
                        tail.append(line.strip())
                    progress = re.search(r'(Fitted|Baked) (\d+)/(\d+)', line)
                    resumed = re.search(r'Resumed frames \d+\.\.(\d+)', line)
                    if progress:
                        self._update(index, phase='baking' if progress[1] == 'Baked' else 'fitting', frames_done=int(progress[2]))
                    elif resumed:
                        self._update(index, frames_done=int(resumed[1]) + 1)
                code = process.wait()
                if code != 0:
                    raise RuntimeError(tail[-1] if tail else f'Fitting process exited with code {code}')
            finally:
                if process.stdout is not None:
                    process.stdout.close()
                if process.poll() is None:
                    self._terminate(process)
                with self._lock:
                    if self._process is process:
                        self._process = None
        if not has_complete_mesh(path, frame_count):
            raise RuntimeError('Fitting finished without a complete mesh export')
        self._update(index, phase='completed', frames_done=frame_count, detail='SMPL-X mesh ready. Select the NPY file again to load it.')

    def _run(self, files: list[Path], options: ConversionOptions) -> None:
        job_root = self.workspace / 'data/smpl_fits/frontend' / str(self.snapshot().job_id)
        try:
            for index, path in enumerate(files):
                if self._stop.is_set():
                    break
                try:
                    self._convert(path, index, options, job_root)
                except Exception as error:
                    # Keep the batch running and report every file failure explicitly.
                    self._update(index, phase='failed', detail=str(error))
        finally:
            with self._lock:
                if self._stop.is_set():
                    for file in self._status.files:
                        if file.phase not in ('completed', 'skipped', 'failed'):
                            file.phase = 'failed'
                            file.detail = 'Conversion stopped with the backend.'
                failures = sum(file.phase == 'failed' for file in self._status.files)
                converted = sum(file.phase == 'completed' for file in self._status.files)
                skipped = sum(file.phase == 'skipped' for file in self._status.files)
                self._status.status = 'failed' if failures else 'completed'
                self._status.message = f'{converted} converted, {skipped} already available, {failures} failed.'

    @staticmethod
    def _terminate(process: subprocess.Popen[str]) -> None:
        if os.name == 'nt':
            # Windows venv Python uses a launcher child; stop the complete owned tree.
            subprocess.run(
                ['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True,
                timeout=10, creationflags=subprocess.CREATE_NO_WINDOW, check=False,
            )
        else:
            import signal
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            process = self._process
            thread = self._thread
        if process is not None and process.poll() is None:
            self._terminate(process)
        if thread is not None:
            thread.join(timeout=15)
