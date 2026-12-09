"""Añade un audio sintético (bombo + hi-hat, sin derechos) y su forma de onda a la sesión de demo.

Solo para el dossier: la ventana de demo no captura audio. Uso: python add_audio.py <sesión.json>
"""
import json, math, sys, wave
from pathlib import Path
import numpy as np

path = Path(sys.argv[1]); data = json.loads(path.read_text())
from datetime import datetime
t0 = datetime.fromisoformat(data["started_at"]); t1 = datetime.fromisoformat(data["ended_at"])
dur = (t1 - t0).total_seconds(); sr = 22050; n = int(dur * sr)
t = np.arange(n) / sr; bpm = 124.0; beat = 60 / bpm
ph = (t % beat) / beat
kick = np.sin(2 * np.pi * (50 + 120 * np.exp(-ph * 30)) * ph * beat) * np.exp(-ph * 9)
rng = np.random.default_rng(1)
hat_ph = ((t + beat / 2) % beat) / beat
hat = rng.standard_normal(n) * np.exp(-hat_ph * 60) * .25
bass = np.sin(2 * np.pi * 55 * t) * (ph > .5) * .25
env = .55 + .35 * np.sin(2 * np.pi * t / 37) ** 2
y = (kick * .8 + hat + bass) * env
y = np.clip(y, -1, 1)
audio = path.with_suffix(".wav")
with wave.open(str(audio), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((y * 30000).astype("<i2").tobytes())
pps = 20; per = sr // pps
peaks = bytes(min(255, int(abs(y[i:i + per]).max() * 255)) for i in range(0, n - per, per))
path.with_suffix(".peaks").write_bytes(peaks)
data["audio"] = {"file": audio.name, "started_at": data["started_at"], "duration_s": round(dur, 3),
                 "sample_rate": sr, "channels": 1, "format": "wav", "device": "demo", "loopback": True,
                 "padded_s": 0, "peaks_file": path.with_suffix(".peaks").name, "peaks_per_s": pps, "error": None}
path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
print("ok", audio, round(dur), "s")
