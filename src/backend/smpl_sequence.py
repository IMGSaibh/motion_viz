"""Fit complete recordings in CPU batches using SMPL-X joint kinematics and VPoser.

The expensive full mesh is evaluated only when baking the final frames. During
optimization the same SMPL-X joint transform functions operate on the 22 body
joints, so no mesh approximation is introduced into the joint-position loss.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import smplx
import torch
from human_body_prior.tools.model_loader import load_vposer
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation
from smplx.lbs import batch_rigid_transform, batch_rodrigues
from smplx.utils import SMPLXOutput

from backend.smpl_pipeline import (
    anatomical_frame, export_vertex_frames, fit_motion, read_mapping, read_motion, rigid_alignment,
)


def body_joints(
    rest_joints: torch.Tensor, parents: torch.Tensor, pose: torch.Tensor,
    orientation: torch.Tensor, translation: torch.Tensor,
) -> torch.Tensor:
    count = len(pose)
    matrices = batch_rodrigues(torch.cat((orientation, pose), dim=1).reshape(-1, 3))
    joints, _ = batch_rigid_transform(
        matrices.reshape(count, 22, 3, 3), rest_joints.expand(count, -1, -1), parents[:22],
    )
    return joints + translation[:, None, :]


def evaluate_model(
    model: smplx.SMPLX, betas: torch.Tensor, pose: torch.Tensor,
    orientation: torch.Tensor, translation: torch.Tensor,
) -> SMPLXOutput:
    count = len(pose)
    return model(
        betas=betas.expand(count, -1), body_pose=pose,
        global_orient=orientation, transl=translation,
        expression=torch.zeros(count, model.num_expression_coeffs),
        left_hand_pose=torch.zeros(count, model.num_pca_comps),
        right_hand_pose=torch.zeros(count, model.num_pca_comps),
        jaw_pose=torch.zeros(count, 3), leye_pose=torch.zeros(count, 3), reye_pose=torch.zeros(count, 3),
        return_verts=True,
    )


def fit_sequence(args: argparse.Namespace) -> Path:
    started = time.monotonic()
    torch.set_num_threads(args.threads)
    torch.manual_seed(0)
    motion_path = args.motion.resolve()
    output = args.output.resolve()
    if motion_path.with_suffix('.smpl.json').exists():
        raise FileExistsError('A mesh sidecar already exists for this motion')
    positions = read_motion(motion_path) * args.scale
    if args.source_handedness == 'left':
        positions[:, :, 2] *= -1
    source_ids, model_ids = read_mapping(args.mapping, positions.shape[1])
    if set(model_ids) != set(range(22)):
        raise ValueError('Sequence fitting requires the 22 mapped SMPL-X body joints')
    # Reorder targets to the model's canonical joint order, independent of mapping-file order.
    source_order = [source_ids[model_ids.index(index)] for index in range(22)]
    targets = positions[:, source_order]
    output.mkdir(parents=True, exist_ok=True)
    run = {
        'source_sha256': hashlib.sha256(motion_path.read_bytes()).hexdigest(),
        'mapping_sha256': hashlib.sha256(args.mapping.read_bytes()).hexdigest(),
        'config_sha256': hashlib.sha256(args.config.read_bytes()).hexdigest(),
        'fps': args.fps, 'scale': args.scale, 'source_handedness': args.source_handedness,
        'batch_size': args.batch_size, 'steps': args.steps,
    }
    run_path = output / 'run.json'
    if run_path.exists():
        if json.loads(run_path.read_text()) != run:
            raise ValueError('Existing sequence output belongs to different input/settings')
    else:
        with run_path.open('x') as file:
            json.dump(run, file, indent=2)

    # Calibrate one shared body shape with the existing full upstream fitter.
    bootstrap = output / 'bootstrap'
    bootstrap.mkdir(exist_ok=True)
    seed_motion = bootstrap / motion_path.name
    seed_parameters = bootstrap / 'fit' / motion_path.stem / 'body_smplx.json'
    if not seed_parameters.exists():
        if not seed_motion.exists():
            with seed_motion.open('xb') as file:
                np.save(file, np.load(motion_path, allow_pickle=False)[:1])
        seed_args = argparse.Namespace(**vars(args))
        seed_args.motion = seed_motion
        seed_args.output = bootstrap / 'fit'
        fit_motion(seed_args)
    seed = json.loads(seed_parameters.read_text().splitlines()[0])
    betas = torch.tensor([seed['betas']], dtype=torch.float32)
    model = smplx.create(
        str(args.models.resolve()), model_type='smplx', gender='neutral', ext='npz',
        use_pca=True, num_pca_comps=12, flat_hand_mean=True,
    ).eval().requires_grad_(False)
    vposer, _ = load_vposer(str(args.vposer.resolve()), vp_model='snapshot')
    vposer.eval().requires_grad_(False)
    zeros = torch.zeros(1, 3)
    with torch.no_grad():
        neutral = evaluate_model(model, betas, torch.zeros(1, 63), zeros, zeros)
        rest_joints = neutral.joints[:, :22].detach()
        seed_pose = torch.tensor([seed['body_pose']], dtype=torch.float32)
        initial_latent = vposer.encode(seed_pose).mean.detach()
        # Verify the fast loss against the actual model before fitting any sequence batches.
        seed_orientation = torch.tensor([seed['global_orient']], dtype=torch.float32)
        seed_translation = torch.tensor([seed['transl']], dtype=torch.float32)
        full = evaluate_model(model, betas, seed_pose, seed_orientation, seed_translation)
        fast = body_joints(rest_joints, model.parents, seed_pose, seed_orientation, seed_translation)
        torch.testing.assert_close(fast, full.joints[:, :22], atol=1e-6, rtol=1e-5)

    reference = rest_joints[0].numpy()
    torso_ids = [0, 1, 2, 12, 16, 17]
    orientations = np.empty((len(targets), 3), dtype=np.float32)
    translations = np.empty_like(orientations)
    desired_heads = np.empty((len(targets), 3, 3), dtype=np.float64)
    neutral_head = anatomical_frame(reference[16] - reference[17], reference[15] - reference[12])
    for index, target in enumerate(targets):
        rotation, translation = rigid_alignment(reference[torso_ids], target[torso_ids])
        orientations[index] = Rotation.from_matrix(rotation).as_rotvec()
        translations[index] = translation + rotation @ reference[0] - reference[0]
        desired_heads[index] = anatomical_frame(target[16] - target[17], target[15] - target[12]) @ neutral_head.T

    checkpoints = output / 'parameters'
    checkpoints.mkdir(exist_ok=True)
    all_errors: list[NDArray[np.float32]] = []
    previous_pose = seed_pose[0]
    for start in range(0, len(targets), args.batch_size):
        stop = min(start + args.batch_size, len(targets))
        checkpoint = checkpoints / f'{start:06d}.refined.npz'
        if checkpoint.exists():
            with np.load(checkpoint, allow_pickle=False) as saved:
                initial_latent = torch.from_numpy(saved['latent'][-1:]).clone()
                previous_pose = torch.from_numpy(saved['pose'][-1]).clone()
                all_errors.append(saved['errors'].copy())
            print(f'Resumed frames {start}..{stop - 1}', flush=True)
            continue
        count = stop - start
        warm_checkpoint = checkpoints / f'{start:06d}.npz'
        if warm_checkpoint.exists():
            with np.load(warm_checkpoint, allow_pickle=False) as saved:
                latent = torch.nn.Parameter(torch.from_numpy(saved['latent']).clone())
                orientation = torch.nn.Parameter(torch.from_numpy(saved['orientation']).clone())
                translation = torch.nn.Parameter(torch.from_numpy(saved['translation']).clone())
        else:
            latent = torch.nn.Parameter(initial_latent.expand(count, -1).clone())
            orientation = torch.nn.Parameter(torch.from_numpy(orientations[start:stop]).clone())
            translation = torch.nn.Parameter(torch.from_numpy(translations[start:stop]).clone())
        optimizer = torch.optim.Adam([
            {'params': [latent, orientation], 'lr': 0.03},
            {'params': [translation], 'lr': 0.01},
        ])
        target_tensor = torch.from_numpy(targets[start:stop])
        for step in range(0 if warm_checkpoint.exists() else args.steps):
            optimizer.zero_grad()
            pose = vposer.decode(latent, output_type='aa').reshape(count, 63)
            predicted = body_joints(rest_joints, model.parents, pose, orientation, translation)
            joint_loss = (predicted - target_tensor).square().sum(dim=(1, 2)).mean()
            fraction = step / args.steps
            prior = 40.4 if fraction < 0.15 else (5.74 if fraction < 0.35 else 0.478)
            angle_values = pose[:, [52, 55, 9, 12]] * torch.tensor([1, -1, -1, -1])
            angle_loss = torch.exp(2 * angle_values).sum(dim=1).mean()
            neighboring = torch.cat((previous_pose[None], pose), dim=0)
            temporal_loss = neighboring.diff(dim=0).square().sum(dim=1).mean()
            loss = (
                2500 * joint_loss + prior ** 2 * latent.square().sum(dim=1).mean()
                + 0.317 * prior * angle_loss + temporal_loss
            )
            if not torch.isfinite(loss):
                raise ValueError(f'Non-finite fitting loss at frame batch {start}')
            loss.backward()
            optimizer.step()

        # Finish with the same line-search family as the upstream fitter. Adam gives
        # a robust initialization; L-BFGS removes its remaining position residuals.
        refinement = torch.optim.LBFGS(
            [latent, orientation, translation], max_iter=120, line_search_fn='strong_wolfe',
        )

        def closure() -> torch.Tensor:
            refinement.zero_grad()
            pose = vposer.decode(latent, output_type='aa').reshape(count, 63)
            predicted = body_joints(rest_joints, model.parents, pose, orientation, translation)
            angle_values = pose[:, [52, 55, 9, 12]] * torch.tensor([1, -1, -1, -1])
            neighboring = torch.cat((previous_pose[None], pose), dim=0)
            loss = (
                2500 * (predicted - target_tensor).square().sum(dim=(1, 2)).mean()
                + 0.478 ** 2 * latent.square().sum(dim=1).mean()
                + 0.317 * 0.478 * torch.exp(2 * angle_values).sum(dim=1).mean()
                + neighboring.diff(dim=0).square().sum(dim=1).mean()
            )
            if not torch.isfinite(loss):
                raise ValueError(f'Non-finite refinement loss at frame batch {start}')
            loss.backward()
            return loss

        refinement.step(closure)
        with torch.no_grad():
            pose = vposer.decode(latent, output_type='aa').reshape(count, 63)
            predicted = body_joints(rest_joints, model.parents, pose, orientation, translation)
            errors = (predicted - target_tensor).norm(dim=2).numpy()
            pose_array = pose.numpy().copy().reshape(count, 21, 3)
            rotation_matrices = Rotation.from_rotvec(pose_array.reshape(-1, 3)).as_matrix().reshape(count, 21, 3, 3)
            parent_rotation = Rotation.from_rotvec(orientation.numpy()).as_matrix()
            for joint in (3, 6, 9, 12):
                parent_rotation = parent_rotation @ rotation_matrices[:, joint - 1]
            pose_array[:, 14] = Rotation.from_matrix(
                parent_rotation.transpose(0, 2, 1) @ desired_heads[start:stop],
            ).as_rotvec()
            pose_array = pose_array.reshape(count, 63)
            with checkpoint.open('xb') as file:
                np.savez(
                    file, pose=pose_array, orientation=orientation.numpy(), translation=translation.numpy(),
                    latent=latent.numpy(), errors=errors,
                )
            previous_pose = torch.from_numpy(pose_array[-1]).clone()
            initial_latent = latent[-1:].detach().clone()
            all_errors.append(errors)
        print(
            f'Fitted {stop}/{len(targets)} frames; mean joint error {errors.mean() * 100:.2f} cm; '
            f'elapsed {time.monotonic() - started:.0f}s', flush=True,
        )

    np.save(output / 'betas.npy', betas.numpy())

    def vertex_frames() -> Iterator[NDArray[np.float32]]:
        for start in range(0, len(targets), args.batch_size):
            with np.load(checkpoints / f'{start:06d}.refined.npz', allow_pickle=False) as parameters:
                for offset in range(0, len(parameters['pose']), 16):
                    frame_slice = slice(offset, offset + 16)
                    with torch.no_grad():
                        result = evaluate_model(
                            model, betas, torch.from_numpy(parameters['pose'][frame_slice]),
                            torch.from_numpy(parameters['orientation'][frame_slice]),
                            torch.from_numpy(parameters['translation'][frame_slice]),
                        )
                    yield from result.vertices.numpy()
            print(f'Baked {min(start + args.batch_size, len(targets))}/{len(targets)} frames', flush=True)

    manifest = export_vertex_frames(
        motion_path, vertex_frames(), model.faces, args.fps, args.scale, args.source_handedness,
    )
    errors = np.concatenate(all_errors)
    report = {
        'frame_count': len(targets), 'vertex_count': int(model.v_template.shape[0]),
        'fps': args.fps, 'mean_joint_error_m': float(errors.mean()),
        'max_joint_error_m': float(errors.max()), 'p95_joint_error_m': float(np.percentile(errors, 95)),
        'elapsed_seconds': time.monotonic() - started, 'source_handedness': args.source_handedness,
        'manifest': str(manifest), 'method': 'VPoser batch fitting with exact SMPL-X body-joint kinematics',
    }
    with (output / 'validation.json').open('w') as file:
        json.dump(report, file, indent=2)
    print(json.dumps(report, indent=2), flush=True)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ('motion', 'repo', 'config', 'mapping', 'output', 'models', 'vposer'):
        parser.add_argument(f'--{argument}', type=Path, required=True)
    parser.add_argument('--fps', type=float, required=True)
    parser.add_argument('--scale', type=float, default=1.0)
    parser.add_argument('--source-handedness', choices=('right', 'left'), default='right')
    parser.add_argument('--batch-size', type=int, default=128)
    parser.add_argument('--steps', type=int, default=200)
    parser.add_argument('--threads', type=int, default=4)
    args = parser.parse_args()
    if args.batch_size < 1 or args.steps < 1 or args.threads < 1:
        parser.error('Batch size, optimization steps and threads must be positive')
    if not np.isfinite(args.fps) or args.fps <= 0 or not np.isfinite(args.scale) or args.scale <= 0:
        parser.error('FPS and scale must be finite and positive')
    fit_sequence(args)


if __name__ == '__main__':
    main()
