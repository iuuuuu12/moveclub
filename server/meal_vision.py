"""Offline food suggestions. Only the user chooses which items to log."""
import io
import os
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL = Path(os.environ.get('FIT_MEAL_MODEL', ROOT / 'data' / 'meal-model'))
FOODS = json.loads((ROOT / 'meal_foods.json').read_text())
LABELS = [food[1] for food in FOODS] + ['an empty plate', 'a non food object', 'a person', 'a landscape']
LOCK = threading.Lock()
_session = None

def session(kind):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return ort.InferenceSession(str(MODEL / (kind + '_model_quantized.onnx')),
                                sess_options=opts, providers=['CPUExecutionProvider'])

def prepare():
    from tokenizers import Tokenizer
    import numpy as np
    encoder = session('text')
    tokenizer = Tokenizer.from_file(str(MODEL / 'tokenizer.json'))
    features = []
    for label in LABELS:
        tokens = tokenizer.encode('a photo of ' + label).ids
        vector = encoder.run(None, {'input_ids': np.array([tokens], dtype=np.int64)})[0][0]
        features.append(vector / np.linalg.norm(vector))
    np.savez(MODEL / 'labels.npz', labels=LABELS, features=features)

def suggest(raw):
    global _session
    with LOCK:
        import numpy as np
        from PIL import Image, ImageOps
        if _session is None:
            with np.load(MODEL / 'labels.npz') as data:
                if data['labels'].tolist() != LABELS:
                    raise RuntimeError('Food label index needs rebuilding')
                _session = session('vision'), data['features']
        encoder, features = _session
        with Image.open(io.BytesIO(raw), formats=['JPEG','PNG']) as source:
            if source.width * source.height > 4000000:
                raise ValueError()
            image = ImageOps.fit(source.convert('RGB'), (224,224), method=Image.Resampling.BICUBIC)
        pixels = (np.asarray(image)/255 - [0.48145466,0.4578275,0.40821073]) / [0.26862954,0.26130258,0.27577711]
        vector = encoder.run(None, {'pixel_values':pixels.transpose(2,0,1)[None].astype('float32')})[0][0]
        scores = features @ vector / np.linalg.norm(vector)
        ranked = scores.argsort()[::-1]
        if ranked[0] >= len(FOODS):
            return []
        return [int(i) for i in ranked[:5] if i < len(FOODS) and scores[i] >= scores.max() - .05]

if (MODEL / 'runtime').is_dir():
    sys.path.append(str(MODEL / 'runtime'))
if __name__ == '__main__':
    prepare()
