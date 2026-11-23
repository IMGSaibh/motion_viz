import argparse
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.smpl_pipeline import (
    anatomical_frame, export_meshes, export_vertex_frames, fit_motion, read_mapping, rigid_alignment,
)
from backend.smpl.prepare_dependencies import replace_checked


class SMPLExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix='smpl-test-', dir=Path.cwd())
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.motion = self.root / 'motion.npy'
        np.save(self.motion, np.zeros((2, 3, 7), dtype=np.float32))
        self.meshes = self.root / 'meshes'
        self.meshes.mkdir()
        for index in range(2):
            (self.meshes / f'{index:06d}_fit.obj').write_text(
                f'v 0 0 {index}\nv 1 0 {index}\nv 0 1 {index}\nf 1 2 3\n', encoding='utf-8'
            )

    def test_export_preserves_frames_topology_units_and_fps(self) -> None:
        path = export_meshes(self.motion, self.meshes, 30, scale=0.001)
        manifest = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(manifest['frame_count'], 2)
        self.assertEqual(manifest['fps'], 30)
        self.assertEqual(manifest['faces'], [0, 1, 2])
        vertices = np.fromfile(self.root / manifest['vertices'], dtype='<f4').reshape(2, 3, 3)
        np.testing.assert_allclose(vertices[1, :, 2], 1000)
        self.assertEqual(vertices.size, 18)

    def test_streamed_model_vertices_preserve_every_frame(self) -> None:
        faces = np.array([[0, 1, 2]], dtype=np.int64)
        frames = (np.full((3, 3), index, dtype=np.float32) for index in range(2))
        path = export_vertex_frames(self.motion, frames, faces, 60)
        manifest = json.loads(path.read_text())
        vertices = np.fromfile(self.root / manifest['vertices'], dtype='<f4').reshape(2, 3, 3)
        np.testing.assert_array_equal(vertices[0], 0)
        np.testing.assert_array_equal(vertices[1], 1)

    def test_streamed_export_rejects_missing_and_extra_frames(self) -> None:
        faces = np.array([[0, 1, 2]], dtype=np.int64)
        for count in (1, 3):
            frames = (np.zeros((3, 3), dtype=np.float32) for _ in range(count))
            with self.assertRaisesRegex(ValueError, 'missing|extra'):
                export_vertex_frames(self.motion, frames, faces, 60)
            self.assertFalse(self.motion.with_suffix('.smpl.json').exists())

    def test_missing_frame_does_not_publish_manifest(self) -> None:
        (self.meshes / '000001_fit.obj').rename(self.meshes / '000002_fit.obj')
        with self.assertRaisesRegex(ValueError, 'missing or extra'):
            export_meshes(self.motion, self.meshes, 60)
        self.assertFalse(self.motion.with_suffix('.smpl.json').exists())

    def test_left_handed_export_restores_coordinates_and_triangle_winding(self) -> None:
        path = export_meshes(self.motion, self.meshes, 30, source_handedness='left')
        manifest = json.loads(path.read_text())
        self.assertEqual(manifest['faces'], [0, 2, 1])
        vertices = np.fromfile(self.root / manifest['vertices'], dtype='<f4').reshape(2, 3, 3)
        np.testing.assert_array_equal(vertices[1, :, 2], -1)
        triangle = vertices[0, manifest['faces']]
        normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
        np.testing.assert_array_equal(normal, [0, 0, -1])

    def test_changed_topology_does_not_publish_manifest(self) -> None:
        path = self.meshes / '000001_fit.obj'
        path.write_text(path.read_text().replace('f 1 2 3', 'f 1 3 2'))
        with self.assertRaisesRegex(ValueError, 'topology changed'):
            export_meshes(self.motion, self.meshes, 60)
        self.assertFalse(self.motion.with_suffix('.smpl.json').exists())

    def test_invalid_fps_and_coordinates_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, 'FPS'):
            export_meshes(self.motion, self.meshes, float('nan'))
        path = self.meshes / '000001_fit.obj'
        path.write_text(path.read_text().replace('v 0 0 1', 'v nan 0 1'))
        with self.assertRaisesRegex(ValueError, 'vertices'):
            export_meshes(self.motion, self.meshes, 60)

    def test_existing_export_is_not_overwritten(self) -> None:
        export_meshes(self.motion, self.meshes, 60)
        with self.assertRaises(FileExistsError):
            export_meshes(self.motion, self.meshes, 60)

    def test_mapping_rejects_duplicate_or_out_of_range_joints(self) -> None:
        path = self.root / 'mapping.json'
        pairs = [{'source_joint': i, 'model_joint': i} for i in range(3)]
        path.write_text(json.dumps(pairs))
        self.assertEqual(read_mapping(path, 3), ([0, 1, 2], [0, 1, 2]))
        pairs[2]['source_joint'] = 3
        path.write_text(json.dumps(pairs))
        with self.assertRaisesRegex(ValueError, 'outside'):
            read_mapping(path, 3)
        pairs[2]['source_joint'] = 0
        path.write_text(json.dumps(pairs))
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            read_mapping(path, 3)

    def test_fitting_bridge_adapts_dataset_and_exports_upstream_frames(self) -> None:
        motion = np.zeros((2, 3, 7), dtype=np.float32)
        motion[:, :, 2] = 2
        np.save(self.motion, motion)
        repo = self.root / 'upstream'
        repo.mkdir()
        (repo / 'data_parser.py').write_text('')
        (repo / 'main.py').write_text(
            'from pathlib import Path\n'
            'import smplx\n'
            'from data_parser import CustomDataset\n'
            'def main(**options):\n'
            '    body = smplx.create()\n'
            '    parameters = dict(body.named_parameters())\n'
            '    assert parameters["global_orient"].requires_grad is True\n'
            '    assert parameters["expression"].requires_grad is False\n'
            '    assert parameters["left_hand_pose"].requires_grad is False\n'
            '    dataset = CustomDataset(**options)\n'
            '    assert len(dataset) == 2\n'
            '    assert dataset.get_model2data().tolist() == [0, 1, 2]\n'
            '    assert next(iter(dataset)).shape == (1, 3, 3)\n'
            '    assert next(iter(dataset))[0, 0, 2] == -2\n'
            '    assert len(dataset.get_joint_weights()) == 3\n'
            '    assert options["use_hands"] is False\n'
            '    assert options["use_vposer"] is True\n'
            '    meshes = Path(options["output_folder"]) / "motion" / "meshes"\n'
            '    meshes.mkdir(parents=True)\n'
            '    for index in range(2):\n'
            '        (meshes / f"{index:06d}_fit.obj").write_text('
            '"v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n")\n'
        )
        mapping = self.root / 'mapping.json'
        mapping.write_text(json.dumps([{'source_joint': i, 'model_joint': i} for i in range(3)]))
        parser = types.ModuleType('cmd_parser')
        parser.__dict__['parse_config'] = lambda: {}
        dataset_module = types.ModuleType('data_parser')
        # The adapter interface can be exercised without installing fitting packages.
        torch_module = types.ModuleType('torch')
        torch_module.__dict__.update(Tensor=np.ndarray, float32=np.float32, ones=np.ones)

        class Parameter:
            def __init__(self) -> None:
                self.requires_grad = True

            def requires_grad_(self, value: bool) -> None:
                self.requires_grad = value

        parameters = {name: Parameter() for name in ('global_orient', 'expression', 'left_hand_pose')}
        body = types.SimpleNamespace(named_parameters=lambda: parameters.items())
        smplx_module = types.ModuleType('smplx')
        smplx_module.__dict__['create'] = lambda **kwargs: body
        args = argparse.Namespace(
            motion=self.motion, repo=repo, config=repo / 'config.yaml',
            mapping=mapping, output=self.root / 'output', scale=1.0, fps=25,
            source_handedness='left',
        )
        with patch.dict('sys.modules', {
            'cmd_parser': parser, 'data_parser': dataset_module,
            'torch': torch_module, 'smplx': smplx_module,
        }):
            result = fit_motion(args)
        manifest = json.loads(result.read_text())
        self.assertEqual(manifest['fps'], 25)
        self.assertEqual(manifest['faces'], [0, 2, 1])

    def test_dependency_patch_is_idempotent_and_rejects_unknown_source(self) -> None:
        path = self.root / 'dependency.py'
        path.write_text('old expression\n')
        replace_checked(path, 'old expression', 'new expression')
        replace_checked(path, 'old expression', 'new expression')
        self.assertEqual(path.read_text(), 'new expression\n')
        with self.assertRaisesRegex(ValueError, 'Unexpected dependency source'):
            replace_checked(path, 'different expression', 'replacement')

    def test_rigid_alignment_initializes_a_backward_facing_translated_torso(self) -> None:
        reference = np.array([[0, 0, 0], [1, 0, 0], [-1, 0, 0], [0, 2, 0]], dtype=np.float64)
        expected_rotation = np.diag([-1.0, 1.0, -1.0])
        target = reference @ expected_rotation.T + [2, 3, 4]
        rotation, translation = rigid_alignment(reference, target)
        np.testing.assert_allclose(rotation, expected_rotation, atol=1e-12)
        np.testing.assert_allclose(translation, [2, 3, 4], atol=1e-12)
        self.assertAlmostEqual(float(np.linalg.det(rotation)), 1)

    def test_anatomical_frame_preserves_facing_and_rejects_ambiguous_input(self) -> None:
        forward = anatomical_frame(np.array([2.0, 0, 0]), np.array([0.2, 1, 0]))
        backward = anatomical_frame(np.array([-2.0, 0, 0]), np.array([0.2, 1, 0]))
        np.testing.assert_allclose(forward[:, 2], [0, 0, 1])
        np.testing.assert_allclose(backward[:, 2], [0, 0, -1])
        self.assertAlmostEqual(float(np.linalg.det(backward)), 1)
        with self.assertRaisesRegex(ValueError, 'degenerate'):
            anatomical_frame(np.array([1.0, 0, 0]), np.array([2.0, 0, 0]))


if __name__ == '__main__':
    unittest.main()
