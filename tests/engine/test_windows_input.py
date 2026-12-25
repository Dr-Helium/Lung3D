import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import inference
from windows_input import _lines


class InputTests(TestCase):
    def test_idle_build_does_not_read_and_handles_fragmented_utf8(self):
        encoded = '翻层\r\n保存\n'.encode()
        chunks = [encoded[:2], encoded[2:]]
        available = Mock(side_effect=[0, 0, 2, len(chunks[1]), -1])

        def read(n):
            data = chunks.pop(0)
            self.assertEqual(len(data), n)
            return data

        with patch('windows_input.time.sleep') as wait:
            self.assertEqual(list(_lines(lambda: True, available, read)), ['翻层', '保存'])
        self.assertEqual(wait.call_count, 2)

    def test_buffered_commands_survive_build_transition(self):
        active = False
        read = Mock(return_value=b'build\r\nslice\n')
        available = Mock(return_value=-1)
        lines = _lines(lambda: active, available, read)
        self.assertEqual(next(lines), 'build')
        active = True
        self.assertEqual(next(lines), 'slice')
        self.assertEqual(list(lines), [])
        read.assert_called_once_with(65536)

    def test_both_configs_ready_before_background_job(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for task in (117, 291):
                folder = root / 'weights' / f'Dataset{task}'
                folder.mkdir(parents=True)
                (folder / 'inference.json').write_text(json.dumps(dict(id=task)))
            inference.prepare_windows(root, Mock())
            with patch.object(Path, 'read_text', side_effect=AssertionError('worker read')):
                for task in (117, 291):
                    config = inference._configuration(root / 'weights' / f'Dataset{task}')
                    self.assertEqual(config['id'], task)
