import argparse
import json
import math
import os
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / 'assets' / 'yunet.onnx'


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def annotate(source, output):
    if output.suffix.lower() != '.png':
        raise ValueError('output must be a new PNG')
    if os.path.lexists(output):
        raise FileExistsError(f'output exists: {output}')
    data = source.read_bytes()
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise ValueError(f'cannot decode image: {source}')
    height, width = image.shape[:2]
    detector = cv2.FaceDetectorYN.create('onnx', np.frombuffer(MODEL.read_bytes(), np.uint8),
                                         np.empty(0, np.uint8), (width, height), 0.8, 0.3)
    _, rows = detector.detect(image)
    faces = []
    for row in sorted(rows if rows is not None else [], key=lambda r: (r[0], r[1])):
        x, y, w, h = map(float, row[:4])
        left, top = max(0, math.floor(x)), max(0, math.floor(y))
        right, bottom = min(width, math.ceil(x+w)), min(height, math.ceil(y+h))
        if right <= left or bottom <= top:
            continue
        idx = len(faces) + 1
        faces.append({'id': idx, 'bbox': [left, top, right-left, bottom-top], 'score': round(float(row[-1]), 6)})
        center = ((left+right-1)//2, (top+bottom-1)//2)
        radius = max(1, math.ceil(max(right-left, bottom-top)/2))
        red = (0, 0, 255)
        cv2.circle(image, center, radius, red, 2, cv2.LINE_AA)
        label = str(idx)
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.65, 2)
        pos = (max(0, min(left, width-tw-2)), max(th, min(height-baseline-1, top-4 if top > th+4 else top+th)))
        for stroke, color in ((4, (255, 255, 255)), (2, red)):
            cv2.putText(image, label, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, stroke, cv2.LINE_AA)
    ok, encoded = cv2.imencode('.png', image)
    if not ok:
        raise ValueError('cannot encode PNG')
    with output.open('xb') as stream:
        stream.write(encoded)
    return {'ok': True, 'count': len(faces), 'faces': faces, 'output': str(output.absolute())}


def main():
    try:
        parser = Parser()
        parser.add_argument('--input', required=True, type=Path)
        parser.add_argument('--output', required=True, type=Path)
        args = parser.parse_args()
        result = annotate(args.input, args.output)
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        return 1
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
