import asyncio
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from fastapi import FastAPI
from pydantic import ValidationError

from backend.api import api_smpl_conversion
from backend.smpl_conversion import (
    JOINT_ALIASES, ConversionOptions, SmplConversionService, has_complete_mesh,
    infer_coordinates, map_skeleton,
)


class SmplConversionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix='smpl-job-test-', dir=Path.cwd())
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / 'data/npy').mkdir(parents=True)
        (self.root / 'data/skeletons').mkdir()
        self.service = SmplConversionService(self.root)
        self.addCleanup(self.service.shutdown)
        self.positions = np.array([
            [0, 1, 0], [.1, 1, 0], [-.1, 1, 0], [0, 1.12, 0],
            [.1, .55, .02], [-.1, .55, .02], [0, 1.3, 0], [.1, .12, 0], [-.1, .12, 0],
            [0, 1.4, 0], [.1, .04, .18], [-.1, .04, .18], [0, 1.6, 0],
            [.1, 1.45, 0], [-.1, 1.45, 0], [0, 1.75, 0], [.22, 1.45, 0], [-.22, 1.45, 0],
            [.35, 1.05, .05], [-.35, 1.05, .05], [.4, .85, .15], [-.4, .85, .15],
        ], dtype=np.float32)

    def motion(self, name: str) -> Path:
        data = np.zeros((2, 22, 7), dtype=np.float32)
        data[:, :, :3] = self.positions
        data[:, :, 6] = 1
        path = self.root / 'data/npy' / f'{name}.npy'
        np.save(path, data)
        skeleton = [{'id': index, 'name': aliases[0]} for index, aliases in enumerate(JOINT_ALIASES)]
        (self.root / 'data/skeletons' / f'{name}.json').write_text(json.dumps(skeleton))
        return path

    @staticmethod
    def publish(path: Path) -> None:
        binary = path.with_suffix('.mesh.bin')
        binary.write_bytes(np.zeros((2, 3, 3), dtype='<f4').tobytes())
        path.with_suffix('.smpl.json').write_text(json.dumps({
            'version': 1, 'frame_count': 2, 'vertex_count': 3, 'fps': 60,
            'vertices': binary.name, 'faces': [0, 1, 2],
        }))

    def test_mapping_and_coordinate_detection_support_reflection_and_units(self) -> None:
        path = self.motion('example')
        mapping = map_skeleton(self.root / 'data/skeletons/example.json', 22)
        self.assertEqual([pair['source_joint'] for pair in mapping], list(range(22)))
        options = ConversionOptions()
        self.assertEqual(infer_coordinates(self.positions[None], options), (1.0, 'right'))
        reflected = self.positions[None] * [100, 100, -100]
        self.assertEqual(infer_coordinates(reflected, options), (0.01, 'left'))
        self.assertTrue(path.exists())

    def test_unknown_skeleton_and_ambiguous_coordinates_are_rejected(self) -> None:
        self.motion('unknown')
        skeleton = self.root / 'data/skeletons/unknown.json'
        skeleton.write_text('[]')
        with self.assertRaisesRegex(ValueError, 'missing joint'):
            map_skeleton(skeleton, 22)
        with self.assertRaisesRegex(ValueError, 'degenerate'):
            infer_coordinates(np.zeros((2, 22, 3), dtype=np.float32), ConversionOptions())

    def test_options_reject_invalid_numeric_values(self) -> None:
        for values in ({'fps': 0}, {'fps': float('nan')}, {'scale': -1}, {'scale': float('inf')}):
            with self.assertRaises(ValidationError):
                ConversionOptions(**values)

    def test_invalid_existing_mesh_is_not_treated_as_complete(self) -> None:
        path = self.motion('broken')
        self.publish(path)
        self.assertTrue(has_complete_mesh(path, 2))
        path.with_suffix('.mesh.bin').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            has_complete_mesh(path, 2)

    def test_job_skips_existing_output_continues_after_failure_and_reports_success(self) -> None:
        existing = self.motion('a_existing')
        self.publish(existing)
        self.motion('b_unsupported')
        (self.root / 'data/skeletons/b_unsupported.json').write_text('[]')
        expected = self.motion('c_convert')
        publish = self.publish
        commands: list[list[str]] = []

        class Process:
            def __init__(self, command: list[str], **kwargs: object) -> None:
                commands.append(command)
                self.stdout = io.StringIO('Fitted 2/2 frames\nBaked 2/2 frames\n')
                self.returncode = None

            def wait(self, timeout: float | None = None) -> int:
                publish(expected)
                self.returncode = 0
                return 0

            def poll(self) -> int | None:
                return self.returncode

        with patch.object(self.service, '_validate_setup'), patch('backend.smpl_conversion.subprocess.Popen', Process):
            started = self.service.start(ConversionOptions())
            self.service._thread.join(timeout=3)
        status = self.service.snapshot()
        self.assertEqual(started.status, 'running')
        self.assertEqual(status.status, 'failed')
        self.assertEqual([file.phase for file in status.files], ['skipped', 'failed', 'completed'])
        self.assertEqual(status.files[2].frames_done, 2)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][commands[0].index('--motion') + 1], str(expected))
        self.assertIn('backend.smpl_sequence', commands[0])
        self.assertTrue(has_complete_mesh(expected, 2))
        status.files[0].detail = 'mutated client copy'
        self.assertNotEqual(self.service.snapshot().files[0].detail, 'mutated client copy')

    def test_repeated_start_reuses_running_job(self) -> None:
        self.motion('one')
        entered, release = threading.Event(), threading.Event()

        def convert(path: Path, index: int, options: ConversionOptions, root: Path) -> None:
            entered.set()
            release.wait(timeout=2)
            self.service._update(index, phase='completed')

        with patch.object(self.service, '_validate_setup'), patch.object(self.service, '_convert', convert):
            first = self.service.start(ConversionOptions())
            self.assertTrue(entered.wait(timeout=1))
            second = self.service.start(ConversionOptions())
            self.assertEqual(first.job_id, second.job_id)
            release.set()
            self.service._thread.join(timeout=3)
        self.assertEqual(self.service.snapshot().status, 'completed')

    def test_failed_subprocess_is_reported(self) -> None:
        self.motion('one')

        class Process:
            stdout = io.StringIO('ValueError: fitting failed\n')

            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def wait(self, timeout: float | None = None) -> int:
                return 1

            def poll(self) -> int:
                return 1

        with patch.object(self.service, '_validate_setup'), patch('backend.smpl_conversion.subprocess.Popen', Process):
            self.service.start(ConversionOptions())
            self.service._thread.join(timeout=3)
        file = self.service.snapshot().files[0]
        self.assertEqual(file.phase, 'failed')
        self.assertIn('fitting failed', file.detail)

    def test_shutdown_stops_owned_process_and_marks_unfinished_files(self) -> None:
        self.motion('one')
        self.motion('two')
        entered, release = threading.Event(), threading.Event()
        process = Mock()
        process.poll.return_value = None

        def convert(path: Path, index: int, options: ConversionOptions, root: Path) -> None:
            with self.service._lock:
                self.service._process = process
            entered.set()
            release.wait(timeout=2)
            with self.service._lock:
                self.service._process = None
            raise RuntimeError('Stopped fitting')

        with (
            patch.object(self.service, '_validate_setup'),
            patch.object(self.service, '_convert', convert),
            patch.object(self.service, '_terminate', side_effect=lambda child: release.set()) as terminate,
        ):
            self.service.start(ConversionOptions())
            self.assertTrue(entered.wait(timeout=1))
            self.service.shutdown()
            terminate.assert_called_once_with(process)
        self.assertFalse(self.service._thread.is_alive())
        self.assertEqual(self.service.snapshot().status, 'failed')
        self.assertTrue(all(file.phase == 'failed' for file in self.service.snapshot().files))

    def test_api_status_start_empty_batch_validation_and_missing_setup(self) -> None:
        app = FastAPI()
        app.include_router(api_smpl_conversion.router, prefix='/api_smpl_conversion')

        async def request(method: str, path: str, body: dict[str, object] | None = None) -> tuple[int, object]:
            messages: list[dict[str, object]] = []

            async def receive() -> dict[str, object]:
                return {'type': 'http.request', 'body': json.dumps(body or {}).encode(), 'more_body': False}

            async def send(message: dict[str, object]) -> None:
                messages.append(message)

            await app({
                'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                'method': method, 'scheme': 'http', 'path': path, 'raw_path': path.encode(),
                'query_string': b'', 'headers': [(b'content-type', b'application/json')],
                'client': ('127.0.0.1', 1), 'server': ('test', 80), 'root_path': '',
            }, receive, send)
            status = int(messages[0]['status'])
            content = b''.join(message.get('body', b'') for message in messages[1:])
            return status, json.loads(content)

        with patch.object(api_smpl_conversion, 'service', self.service):
            status, _ = asyncio.run(request('GET', '/api_smpl_conversion/status'))
            self.assertEqual(status, 200)
            status, _ = asyncio.run(request('POST', '/api_smpl_conversion/start', {'fps': -1}))
            self.assertEqual(status, 422)
            status, _ = asyncio.run(request('POST', '/api_smpl_conversion/start'))
            self.assertEqual(status, 503)
            with patch.object(self.service, '_validate_setup'):
                status, data = asyncio.run(request('POST', '/api_smpl_conversion/start'))
            self.assertEqual(status, 202)
            self.assertEqual(data['status'], 'completed')
            self.assertEqual(data['files'], [])


if __name__ == '__main__':
    unittest.main()
