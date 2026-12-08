"""Cada paso del asistente de calibración tiene dibujo (pedido del usuario: «que muestre el knob o
el fader como debe estar»)."""

import json

from rkbx_practice.offset_detect.memscan import FakeProcessMemory
from rkbx_practice.offset_detect.visual import step_visual
from rkbx_practice.offset_detect.wizard import recheck, run
from tests.test_offset_detect import MOD_SIZE, SET, FakeRekordbox, ScriptedConsole, TrackConsole
from tests.test_offset_detect_fx import FxConsole, FxRekordbox


def _recording(console):
    texts = []
    action, ask_float, ask = console.action, console.ask_float, getattr(console, "ask", None)

    def rec_action(t):
        texts.append(t)
        return action(t)

    def rec_ask_float(t):
        texts.append(t)
        return ask_float(t)

    def rec_ask(t):
        texts.append(t)
        return ask(t) if ask else ""
    console.action, console.ask_float, console.ask = rec_action, rec_ask_float, rec_ask
    return texts


def test_every_wizard_step_has_a_picture(tmp_path):
    logs = []
    rb = FakeRekordbox(seed=40)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    c = ScriptedConsole(rb)
    logs.append(_recording(c))
    run(mem, "7.4.0", [1, 2], ["track_path", "bpm", "position", "fader", "eq_low", "is_master", "crossfader"],
        c, tmp_path / "a")
    c = ScriptedConsole(rb)
    logs.append(_recording(c))
    recheck(c, mem, "7.4.0", tmp_path / "a", None, None)
    c = TrackConsole(rb)
    logs.append(_recording(c))
    run(mem, "7.4.1", [1], ["track_path", "bpm", "position"], c, tmp_path / "b", tracks=SET)
    fx = FxRekordbox(seed=41)
    c = FxConsole(fx, more=["Spiral"])
    logs.append(_recording(c))
    run(FakeProcessMemory(fx.m, MOD_SIZE), "7.4.2", [1], ["fx", "eq"], c, tmp_path / "c")
    texts = [t for log in logs for t in log]
    assert len(set(texts)) > 40
    missing = sorted({t for t in texts if step_visual(t) is None})
    assert not missing, missing


def test_step_pictures():
    v = step_visual("Gira el EQ de graves (LOW) del deck 2 al mínimo")
    assert (v.kind, v.deck, v.control, v.target) == ("knob", 2, "LOW", 0.0)
    v = step_visual("Pon el fader de canal del deck 1 más o menos a la mitad")
    assert (v.kind, v.deck, v.target) == ("fader", 1, 0.5)
    assert step_visual("Sube el fader de canal del deck 3 del todo").target == 1.0
    assert step_visual("Lleva el crossfader del todo a la IZQUIERDA (lado A)").target == 0.0
    assert step_visual("Gira el TRIM (ganancia) del deck 1 al máximo (del todo a la derecha)").target == 1.0
    assert step_visual("Gira el knob COLOR del deck 1 del todo a la izquierda").control == "COLOR"
    v = step_visual("Gira el knob LEVEL/DEPTH del Beat FX al máximo (del todo a la derecha)")
    assert (v.kind, v.control, v.deck, v.target) == ("knob", "LEVEL", None, 1.0)
    v = step_visual("Carga «Beta — DJ B» en el deck 2 y mueve un poco su pitch/tempo (no toques el deck 1)")
    assert (v.kind, v.deck, v.label) == ("load", 2, "«Beta — DJ B»")
    assert set(v.also) == {"move_pitch", "hands_off"}
    v = step_visual("Carga «Alpha» en el deck 1 y deja el pitch/tempo en 0 % (tempo original; pulsa en el % "
                    "para resetearlo)")
    assert v.also == ("zero_pitch",)
    assert step_visual("Carga «Gamma» en el deck 1 (no toques el pitch/tempo)").also == ("keep_pitch",)
    assert step_visual("Vuelve a cargar en el deck 1 el PRIMER tema que cargaste en este paso").label == "PRIMER tema"
    v = step_visual("Deck 1: mueve un poco el slider de pitch/tempo (p. ej. a +3 %)")
    assert (v.kind, v.target) == ("pitch", 0.03)
    assert step_visual("Deck 1: deja el pitch/tempo en 0 % (tempo original)").target == 0.0
    v = step_visual("Deck 2: reproduce unos segundos, PAUSA y escribe el tiempo transcurrido que muestra el deck")
    assert (v.kind, v.deck, v.also) == ("play", 2, ("play", "type_time"))
    assert step_visual("Deck 1: con un tema cargado, escribe el BPM que muestra el deck").kind == "type"
    assert step_visual("Pon el deck 2 como MASTER").kind == "master"
    assert step_visual("Apaga el Beat FX (botón BEAT FX ON/OFF)").target == 0.0
    v = step_visual("Elige el beat «1/2» del Beat FX (botones BEAT ◀ / ▶ de la controladora)")
    assert (v.kind, v.control, v.label) == ("select", "BEAT", "1/2")
    assert step_visual("Vuelve a pulsar el botón de SOUND COLOR FX «FILTER»").label == "FILTER"
    assert step_visual("") is None and step_visual("    texto cualquiera") is None
