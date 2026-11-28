"""Reference scores from the official openwakeword package (onnx framework)."""
import json, math, sys
import numpy as np
from openwakeword.model import Model

M = sys.argv[1]
def audio(n=16000 * 6):
    # Deterministic test signal shared with the TS test: LCG noise + gliding tones.
    out, s = [], 12345
    for i in range(n):
        s = (1103515245 * s + 12345) % 2147483648
        noise = (s / 2147483648 - 0.5) * 2000
        t = i / 16000
        tone = 6000 * math.sin(2 * math.pi * (300 + 200 * math.sin(t * 1.3)) * t) * (0.5 + 0.5 * math.sin(t * 3))
        out.append(max(-32768, min(32767, int(noise + tone))))
    return np.array(out, dtype=np.int16)

x = audio()
res = {}
for name in ("hey_jarvis_v0.1", "alexa_v0.1"):
    m = Model(wakeword_models=[f"{M}/{name}.onnx"], inference_framework="onnx",
              melspec_model_path=f"{M}/melspectrogram.onnx", embedding_model_path=f"{M}/embedding_model.onnx")
    scores = []
    for i in range(0, len(x) - 1279, 1280):
        p = m.predict(x[i:i + 1280])
        scores.append(float(list(p.values())[0]))
    fb = m.preprocessor.feature_buffer
    mel = m.preprocessor.melspectrogram_buffer
    res[name] = {"scores": scores, "last_embedding": fb[-1].tolist(), "mel_rows": int(mel.shape[0]),
                 "last_mel": mel[-1].tolist(), "n_input": int(m.model_inputs[name])}
print(json.dumps(res))
