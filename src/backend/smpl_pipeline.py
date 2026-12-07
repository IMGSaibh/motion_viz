"""Offline bridge to smplifyx-skeleton. No fitting dependencies are imported by FastAPI."""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import math
import os
import sys
import uuid
from collections.abc import Iterable, Iterator
from itertools import chain
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from numpy.typing import NDArray


def read_motion(path: Path) -> NDArray[np.float32]:
    motion = np.load(path, allow_pickle=False)
    if motion.ndim != 3 or motion.shape[0] == 0 or motion.shape[2] != 7:
        raise ValueError('Expected nonempty motion with shape (frames, joints, 7)')
    positions = np.asarray(motion[:, :, :3], dtype=np.float32)
    if not np.isfinite(positions).all():
        raise ValueError('Motion contains non-finite positions')
    return positions


def read_obj(path: Path) -> tuple[NDArray[np.float32], NDArray[np.int64]]:
    """Read the triangulated, indexed OBJ files exported by upstream trimesh."""
    vertices: list[list[float]] = []
    faces: list[list[int]] = []
    for line in path.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == 'v':
            if len(parts) != 4:
                raise ValueError(f'Expected XYZ vertex in {path}')
            vertices.append([float(value) for value in parts[1:]])
        elif parts[0] == 'f':
            if len(parts) != 4:
                raise ValueError(f'Expected triangulated mesh in {path}')
            face = [int(value.split('/')[0]) for value in parts[1:]]
            faces.append([index - 1 if index > 0 else len(vertices) + index for index in face])
    vertex_array = np.asarray(vertices, dtype=np.float32)
    face_array = np.asarray(faces, dtype=np.int64)
    if vertex_array.ndim != 2 or vertex_array.shape[1] != 3 or not np.isfinite(vertex_array).all():
        raise ValueError(f'Invalid mesh vertices: {path}')
    if face_array.ndim != 2 or face_array.shape[1] != 3 or np.any(face_array < 0) or np.any(face_array >= len(vertices)):
        raise ValueError(f'Invalid mesh topology: {path}')
    return vertex_array, face_array


def export_meshes(
    motion_path: Path,
    mesh_dir: Path,
    fps: float,
    scale: float = 1.0,
    source_handedness: str = 'right',
) -> Path:
    """Convert upstream OBJ results while verifying a fixed topology across frames."""
    frame_count = len(read_motion(motion_path))
    meshes = sorted(mesh_dir.glob('*_fit.obj'))
    expected = [f'{index:06d}_fit.obj' for index in range(frame_count)]
    if [path.name for path in meshes] != expected:
        raise ValueError('Expected exactly one mesh per source frame; fitting has missing or extra frames')
    _, faces = read_obj(meshes[0])

    def vertex_frames() -> Iterator[NDArray[np.float32]]:
        for path in meshes:
            vertices, frame_faces = read_obj(path)
            if not np.array_equal(faces, frame_faces):
                raise ValueError(f'Mesh topology changed at {path}')
            yield vertices

    return export_vertex_frames(motion_path, vertex_frames(), faces, fps, scale, source_handedness)


def export_vertex_frames(
    motion_path: Path,
    frames: Iterable[NDArray[np.float32]],
    faces: NDArray[np.int64],
    fps: float,
    scale: float = 1.0,
    source_handedness: str = 'right',
) -> Path:
    """Stream evaluated model frames without retaining a complete mesh sequence in memory."""
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError('FPS must be finite and positive')
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('Scale must be finite and positive')
    if source_handedness not in ('right', 'left'):
        raise ValueError('Source handedness must be right or left')
    frame_count = len(read_motion(motion_path))
    manifest_path = motion_path.with_suffix('.smpl.json')
    if manifest_path.exists():
        raise FileExistsError(f'Refusing to overwrite {manifest_path}')
    iterator = iter(frames)
    first_vertices = next(iterator, None)
    if first_vertices is None:
        raise ValueError('Mesh sequence is empty')
    if first_vertices.ndim != 2 or first_vertices.shape[1] != 3 or len(first_vertices) < 3:
        raise ValueError('Expected mesh vertices with shape (vertices, 3)')
    if faces.ndim != 2 or faces.shape[1] != 3 or len(faces) == 0 or np.any(faces < 0) or np.any(faces >= len(first_vertices)):
        raise ValueError('Invalid mesh topology')
    # A reflection changes triangle winding; reverse it when returning to source space.
    export_faces = faces[:, [0, 2, 1]] if source_handedness == 'left' else faces
    binary_path = motion_path.with_name(f'{motion_path.stem}.smpl.{uuid.uuid4().hex}.bin')
    written_frames = 0
    with binary_path.open('xb') as output:
        for vertices in chain((first_vertices,), iterator):
            if vertices.shape != first_vertices.shape:
                raise ValueError('Mesh topology changed: vertex count differs')
            if written_frames >= frame_count:
                raise ValueError('Mesh sequence contains extra frames')
            scaled = (vertices / scale).astype('<f4')
            if source_handedness == 'left':
                scaled[:, 2] *= -1
            if not np.isfinite(scaled).all():
                raise ValueError(f'Scaled mesh contains invalid coordinates at frame {written_frames}')
            output.write(scaled.tobytes(order='C'))
            written_frames += 1
    if written_frames != frame_count:
        raise ValueError('Mesh sequence has missing frames')
    manifest = {
        'version': 1,
        'fps': fps,
        'frame_count': frame_count,
        'vertex_count': len(first_vertices),
        'vertices': binary_path.name,
        'faces': export_faces.reshape(-1).tolist(),
    }
    with manifest_path.open('x', encoding='utf-8') as output:
        json.dump(manifest, output, allow_nan=False)
    return manifest_path


def read_mapping(path: Path, joint_count: int) -> tuple[list[int], list[int]]:
    mapping = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(mapping, list) or len(mapping) < 3:
        raise ValueError('Joint mapping must contain at least three source/model pairs')
    source: list[int] = []
    model: list[int] = []
    for pair in mapping:
        if not isinstance(pair, dict):
            raise ValueError('Each mapping entry must contain source_joint and model_joint')
        source_index, model_index = pair.get('source_joint'), pair.get('model_joint')
        if type(source_index) is not int or not 0 <= source_index < joint_count:
            raise ValueError('source_joint is outside the input skeleton')
        # Body-only SMPL-X fitting: no inferred finger or facial correspondences.
        if type(model_index) is not int or not 0 <= model_index <= 21:
            raise ValueError('model_joint must be a SMPL-X body joint index (0..21)')
        source.append(source_index)
        model.append(model_index)
    if len(set(source)) != len(source) or len(set(model)) != len(model):
        raise ValueError('Joint mapping contains duplicate joints')
    return source, model


def rigid_alignment(
    reference: NDArray[np.floating], target: NDArray[np.floating],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Estimate a proper rotation and translation; reflections cannot be body poses."""
    reference_center = reference.mean(axis=0)
    target_center = target.mean(axis=0)
    covariance = (reference - reference_center).T @ (target - target_center)
    left, _, right = np.linalg.svd(covariance)
    correction = np.eye(3)
    correction[2, 2] = -1 if np.linalg.det(right.T @ left.T) < 0 else 1
    rotation = right.T @ correction @ left.T
    return rotation, target_center - rotation @ reference_center


def anatomical_frame(
    side: NDArray[np.floating], up: NDArray[np.floating],
) -> NDArray[np.float64]:
    """Build a right-handed anatomical frame from a lateral and upward direction."""
    side = np.asarray(side, dtype=np.float64)
    up = np.asarray(up, dtype=np.float64)
    side_length = np.linalg.norm(side)
    if side_length < 1e-8:
        raise ValueError('Cannot infer orientation from coincident shoulders')
    side = side / side_length
    up = up - side * np.dot(side, up)
    up_length = np.linalg.norm(up)
    if up_length < 1e-8:
        raise ValueError('Cannot infer orientation from a degenerate neck/head direction')
    up = up / up_length
    return np.column_stack((side, up, np.cross(side, up)))


def fit_motion(args: argparse.Namespace) -> Path:
    """Adapt upstream's dataset interface without modifying the external repository."""
    motion_path = args.motion.resolve()
    repo = args.repo.resolve()
    config = args.config.resolve()
    output_dir = args.output.resolve()
    positions = read_motion(motion_path)
    if not math.isfinite(args.scale) or args.scale <= 0:
        raise ValueError('Scale must be finite and positive')
    positions = positions * args.scale
    source_handedness = getattr(args, 'source_handedness', 'right')
    if source_handedness not in ('right', 'left'):
        raise ValueError('Source handedness must be right or left')
    if source_handedness == 'left':
        # Motionstack's Y/Z swap has determinant -1. Fit in right-handed SMPL space,
        # then undo this reflection for both vertices and triangle winding at export.
        positions[:, :, 2] *= -1
    if not np.isfinite(positions).all():
        raise ValueError('Scaled motion contains invalid coordinates')
    source, model = read_mapping(args.mapping, positions.shape[1])
    if not (repo / 'main.py').is_file() or not (repo / 'data_parser.py').is_file():
        raise ValueError('Expected a local checkout of cseeyangchen/smplifyx-skeleton')
    mesh_dir = output_dir / motion_path.stem / 'meshes'
    if (output_dir / motion_path.stem).exists() or motion_path.with_suffix('.smpl.json').exists():
        raise FileExistsError('Fitting output or mesh sidecar already exists; choose a fresh output directory')
    # Optional heavy packages belong to the separate fitting environment, not the server.
    import torch

    class MotionDataset:
        def __init__(self, **kwargs: object) -> None:
            pass

        def __len__(self) -> int:
            return len(positions)

        def __iter__(self) -> Iterator[NDArray[np.float32]]:
            for frame in positions:
                yield frame[np.newaxis, source, :]

        def get_model2data(self) -> NDArray[np.int32]:
            return np.asarray(model, dtype=np.int32)

        def get_joint_weights(self) -> torch.Tensor:
            return torch.ones(len(model), dtype=torch.float32)

    original_cwd, original_argv = Path.cwd(), sys.argv
    sys.path.insert(0, str(repo))
    try:
        os.chdir(repo)
        sys.argv = [str(repo / 'main.py'), '--config', str(config)]
        parser = importlib.import_module('cmd_parser')
        options = parser.parse_config()
        if not options.get('use_cuda', True):
            # Upstream otherwise announces a GPU and changes CUDA_VISIBLE_DEVICES even on CPU.
            options['gpu_id'] = None
        options.update(
            dataset='custom', data_folder=str(motion_path.with_suffix('')),
            output_folder=str(output_dir), model_type='smplx', use_hands=False, use_face=False,
            use_vposer=True,
        )
        dataset_module = importlib.import_module('data_parser')
        dataset_module.CustomDataset = MotionDataset
        # Load upstream main under a unique name, avoiding the application's backend.main.
        spec = importlib.util.spec_from_file_location('motion_viz_smplifyx', repo / 'main.py')
        if spec is None or spec.loader is None:
            raise ImportError('Could not load fitting entry point')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if hasattr(module, 'smplx'):
            body_creator = module.smplx.create

            def create_body_model(**model_options: object) -> torch.nn.Module:
                body_model = body_creator(**model_options)
                # Upstream creates these parameters even with hand/face losses disabled.
                # Leaving expression unconstrained can severely distort the exported mesh.
                fixed_parameters = {
                    'expression', 'jaw_pose', 'leye_pose', 'reye_pose',
                    'left_hand_pose', 'right_hand_pose',
                }
                for name, parameter in body_model.named_parameters():
                    if name in fixed_parameters:
                        parameter.requires_grad_(False)
                return body_model

            # Limit the adapter to this entry point rather than mutating the shared smplx module.
            module.smplx = SimpleNamespace(create=create_body_model)
        torso_ids = [joint for joint in (0, 1, 2, 12, 16, 17) if joint in model]
        if hasattr(module, 'fit_single_frame') and {0, 1, 2}.issubset(torso_ids) and len(torso_ids) > 3:
            from scipy.spatial.transform import Rotation

            original_fit = module.fit_single_frame
            torso_slots = [model.index(joint) for joint in torso_ids]
            pelvis_slot = model.index(0)

            def fit_oriented_frame(
                keypoints: NDArray[np.float32], **frame_options: object,
            ) -> tuple[torch.Tensor, dict[str, list[float]], object]:
                body_model = frame_options['body_model']
                original_reset = body_model.reset_params
                neutral_joints: NDArray[np.float32] | None = None

                def reset_with_alignment(**parameters: object) -> None:
                    nonlocal neutral_joints
                    original_reset(**parameters)
                    with torch.no_grad():
                        neutral = body_model(
                            body_pose=torch.zeros(
                                (1, 63), dtype=body_model.global_orient.dtype,
                                device=body_model.global_orient.device,
                            ), return_verts=False,
                        ).joints[0].detach().cpu().numpy()
                        neutral_joints = neutral
                        rotation, translation = rigid_alignment(
                            neutral[torso_slots], keypoints[0, torso_slots],
                        )
                        # SMPL rotates around its pelvis rather than the world origin.
                        pelvis = neutral[pelvis_slot]
                        translation += rotation @ pelvis - pelvis
                        body_model.global_orient.copy_(torch.as_tensor(
                            Rotation.from_matrix(rotation).as_rotvec().reshape(1, 3),
                            dtype=body_model.global_orient.dtype, device=body_model.global_orient.device,
                        ))
                        body_model.transl.copy_(torch.as_tensor(
                            translation.reshape(1, 3), dtype=body_model.transl.dtype,
                            device=body_model.transl.device,
                        ))

                # Upstream resets orientation to zero for every frame. Initialize after
                # that reset so the optimizer starts facing the observed torso.
                body_model.reset_params = reset_with_alignment
                try:
                    betas, body_parameters, body_mesh = original_fit(keypoints, **frame_options)
                    if neutral_joints is not None and {12, 15, 16, 17}.issubset(model):
                        # Head-joint positions do not constrain the head's own rotation.
                        # Estimate a stable head frame from shoulder side and neck-to-head up
                        # instead of inheriting an arbitrary VPoser head twist.
                        def head_frame(joints: NDArray[np.floating]) -> NDArray[np.float64]:
                            side = joints[model.index(16)] - joints[model.index(17)]
                            up = joints[model.index(15)] - joints[model.index(12)]
                            return anatomical_frame(side, up)

                        desired_head = head_frame(keypoints[0]) @ head_frame(neutral_joints).T
                        pose = np.asarray(body_parameters['body_pose'], dtype=np.float64).reshape(-1, 3)
                        parent_rotation = Rotation.from_rotvec(body_parameters['global_orient']).as_matrix()
                        chain: list[int] = []
                        parent = int(body_model.parents[15])
                        while parent > 0:
                            chain.append(parent)
                            parent = int(body_model.parents[parent])
                        for joint in reversed(chain):
                            parent_rotation = parent_rotation @ Rotation.from_rotvec(pose[joint - 1]).as_matrix()
                        pose[14] = Rotation.from_matrix(parent_rotation.T @ desired_head).as_rotvec()
                        body_parameters['body_pose'] = pose.reshape(-1).tolist()
                        with torch.no_grad():
                            output = body_model(body_pose=torch.as_tensor(
                                pose.reshape(1, -1), dtype=body_model.global_orient.dtype,
                                device=body_model.global_orient.device,
                            ), return_verts=True)
                        body_mesh.vertices = output.vertices[0].detach().cpu().numpy()
                    return betas, body_parameters, body_mesh
                finally:
                    body_model.reset_params = original_reset

            module.fit_single_frame = fit_oriented_frame
        module.main(**options)
    finally:
        os.chdir(original_cwd)
        sys.argv = original_argv
        sys.path.pop(0)
    return export_meshes(motion_path, mesh_dir, args.fps, args.scale, source_handedness)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('export', help='Convert existing upstream OBJ results to a viewer sidecar')
    fit = commands.add_parser('fit', help='Fit an existing NPY motion using an external SMPLify-X checkout')
    for command in (export, fit):
        command.add_argument('--motion', type=Path, required=True)
        command.add_argument('--fps', type=float, required=True)
        command.add_argument(
            '--source-handedness', choices=('right', 'left'), default='right',
            help='Original NPY coordinate handedness; left for Motionstack Y/Z-swapped data',
        )
    export.add_argument('--meshes', type=Path, required=True)
    fit.add_argument('--repo', type=Path, required=True)
    fit.add_argument('--config', type=Path, required=True)
    fit.add_argument('--mapping', type=Path, required=True)
    fit.add_argument('--output', type=Path, required=True)
    fit.add_argument('--scale', type=float, default=1.0, help='Input position units to meters (0.001 for mm)')
    args = parser.parse_args()
    try:
        result = (
            export_meshes(args.motion, args.meshes, args.fps, source_handedness=args.source_handedness)
            if args.command == 'export' else fit_motion(args)
        )
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f'SMPL pipeline failed: {error}\n')
    print(result)


if __name__ == '__main__':
    main()
