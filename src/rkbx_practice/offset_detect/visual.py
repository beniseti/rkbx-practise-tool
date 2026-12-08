"""Qué dibujar en cada paso del asistente de calibración.

Pedido del usuario (diciembre 2026): «que el asistente sea más visual, que no sea texto, sino que
muestre el knob o el fader como debe estar». La ventana (``ui/step_picture.py``) dibuja el control
en la posición pedida a partir de lo que devuelve :func:`step_visual` para el texto de cada paso.

Sin Qt, para poder comprobar en los tests que todos los pasos del asistente tienen dibujo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

KNOBS = {"eq de agudos": "HI", "eq de medios": "MID", "eq de graves": "LOW", "trim": "TRIM",
         "knob color": "COLOR", "level/depth": "LEVEL"}


@dataclass(frozen=True)
class StepVisual:
    """Un paso dibujable.

    kind: ``fader``, ``knob``, ``crossfader``, ``pitch``, ``load``, ``play``, ``master``, ``button``,
    ``select`` o ``type``.
    target: posición pedida (0..1 en faders, knobs y crossfader; en el pitch, la fracción: 0.03 = +3 %).
    label: tema que hay que cargar, opción que hay que elegir…
    also: lo que se hace además en el mismo paso: ``zero_pitch``, ``move_pitch``, ``keep_pitch``,
    ``play``, ``type_bpm``, ``type_time``, ``hands_off`` (no tocar el otro deck).
    """

    kind: str
    deck: int | None = None
    control: str = ""
    target: float | None = None
    label: str = ""
    also: tuple[str, ...] = ()
    # Dos decks en el mismo paso («primero el del deck A … y DESPUÉS el del deck B …»): (deck, posición)
    # en el orden en que se mueven.
    pairs: tuple[tuple[int, float | None], ...] = ()


def _deck(t: str) -> int | None:
    m = re.search(r"\bdeck (\d)", t)
    return int(m.group(1)) if m else None


def _quoted(text: str) -> str:
    m = re.search(r"«(.+?)»", text)
    return m.group(1) if m else ""


def _level(t: str) -> float | None:
    if "centro" in t or "mitad" in t:
        return 0.5
    if any(w in t for w in ("mínimo", "izquierda", "baja ")) or t.startswith("baja"):
        return 0.0
    if any(w in t for w in ("máximo", "derecha", "sube ")) or t.startswith("sube"):
        return 1.0
    return None


def _also(t: str) -> tuple[str, ...]:
    out = []
    if "0 %" in t and "pitch" in t and "no toques el pitch" not in t:
        out.append("zero_pitch")
    if "mueve" in t and "pitch" in t:
        out.append("move_pitch")
    if "no toques el pitch" in t:
        out.append("keep_pitch")
    if "play" in t or "reprodúcelo" in t or "reproduce" in t:
        out.append("play")
    if "escribe el bpm" in t or "escribe el nuevo bpm" in t:
        out.append("type_bpm")
    if "escribe el tiempo" in t:
        out.append("type_time")
    if "no toques el deck" in t or "no se toca" in t:
        out.append("hands_off")
    return tuple(out)


def step_visual(text: str) -> StepVisual | None:
    """Dibujo para el texto de un paso (None = sin dibujo)."""
    if not text:
        return None
    t = text.lower()
    deck = _deck(t)
    if "crossfader" in t:
        return StepVisual("crossfader", None, "", _level(t))
    if "fader de canal" in t:
        return StepVisual("fader", deck, "FADER", _level(t))
    for words, control in KNOBS.items():
        if words in t and ("gira" in t or "pon " in t or t.startswith("pon")):
            found = re.findall(r"deck (\d)([^,]*?)(?= y después| y despues|$)", t)
            if control != "LEVEL" and len(found) >= 2:
                pairs = tuple((int(d), _level(rest)) for d, rest in found[:2])
                return StepVisual("knob", pairs[0][0], control, pairs[0][1], pairs=pairs)
            return StepVisual("knob", deck if control != "LEVEL" else None, control, _level(t))
    if "beat fx" in t and ("enciende" in t or "apaga" in t):
        return StepVisual("button", None, "BEAT FX", 1.0 if "enciende" in t else 0.0)
    if "como master" in t:
        return StepVisual("master", deck, "MASTER", 1.0)
    if "sound color fx" in t:
        return StepVisual("select", None, "COLOR FX", None, _quoted(text) or "?")
    if "elige el beat fx" in t or "elige otro efecto" in t:
        return StepVisual("select", None, "BEAT FX", None, _quoted(text) or "?")
    if "elige el beat" in t or "elige otro beat" in t:
        return StepVisual("select", None, "BEAT", None, _quoted(text) or "?")
    if "elige el canal" in t or "elige otro canal" in t:
        return StepVisual("select", None, "CH", None, _quoted(text) or "?")
    if re.search(r"\bcarga\b", t) or "vuelve a cargar" in t:
        if "«" in text and re.search(r"carga «", t):
            label = "«" + _quoted(text) + "»"
        elif "primer tema" in t:
            label = "PRIMER tema"
        elif "otro tema" in t:
            label = "OTRO tema"
        else:
            label = "un tema"
        return StepVisual("load", deck, "", None, label, _also(t))
    if "pitch" in t:
        zero = "0 %" in t and "deja" in t
        return StepVisual("pitch", deck, "TEMPO", 0.0 if zero else 0.03, "", _also(t))
    if "reproduce" in t or "dale al play" in t:
        return StepVisual("play", deck, "", None, "", _also(t))
    if "bpm" in t and "escribe" in t:
        return StepVisual("type", deck, "BPM")
    if "tiempo" in t and "escribe" in t:
        return StepVisual("type", deck, "TIME")
    return None
