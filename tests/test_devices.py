from rkbx_practice import devices


def test_controllers_from_device_names():
    names = ["Altavoces (DDJ-FLX4)", "DDJ-FLX4", "USB Root Hub", "Realtek High Definition Audio",
             "Pioneer DJ DDJ-400 (USB Audio)", "Logitech USB Receiver", "DJControl Inpulse 200 MK2"]
    assert devices.controllers_from_names(names) == ["DDJ-FLX4", "Pioneer DJ DDJ-400", "DJControl Inpulse 200 MK2"]


def test_detect_unknown_or_none():
    assert devices.detect_controllers(runner=lambda: ["HD Audio"]) == []
    assert devices.detect_controllers(runner=lambda: (_ for _ in ()).throw(OSError("x"))) is None
