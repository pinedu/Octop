import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'annotate.py'


class AnnotateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / '原图.png'
        self.output = Path(temp.name) / '圈注.png'
        self.blank = np.full((189, 251, 3), 255, np.uint8)
        self.source.write_bytes(cv2.imencode('.png', self.blank)[1].tobytes())

    def invoke(self):
        run = subprocess.run([sys.executable, str(SCRIPT), '--input', str(self.source),
                              '--output', str(self.output)], capture_output=True)
        return run.returncode, json.loads(run.stdout)

    def test_blank(self):
        code, data = self.invoke()
        self.assertEqual(code, 0, data)
        self.assertEqual(data, {'ok': True, 'count': 0, 'faces': [], 'output': str(self.output)})
        self.assertEqual(self.output.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
        decoded = cv2.imdecode(np.frombuffer(self.output.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        np.testing.assert_array_equal(decoded, self.blank)

    def test_missing_input(self):
        self.source.unlink()
        code, data = self.invoke()
        self.assertNotEqual(code, 0)
        self.assertFalse(data['ok'])
        self.assertFalse(self.output.exists())

    def test_no_overwrite(self):
        self.output.write_bytes(b'keep')
        code, data = self.invoke()
        self.assertNotEqual(code, 0)
        self.assertFalse(data['ok'])
        self.assertEqual(self.output.read_bytes(), b'keep')

    def test_non_png(self):
        self.output = self.output.with_suffix('.jpg')
        code, data = self.invoke()
        self.assertNotEqual(code, 0)
        self.assertFalse(data['ok'])
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
