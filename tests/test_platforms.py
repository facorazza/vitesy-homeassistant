"""Platform setup tests for entities that depend on the firmware version.

Home Assistant and the coordinator are replaced with small fakes so the
late-entity listener and the unload path can be exercised without an adapter.
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "custom_components/vitesy_local"


def _module(name: str, **attrs: object) -> types.ModuleType:
    module = sys.modules.get(name) or types.ModuleType(name)
    for key, value in attrs.items():
        if not hasattr(module, key):
            setattr(module, key, value)
    sys.modules[name] = module
    return module


def _install_fakes() -> None:
    homeassistant = _module("homeassistant")
    components = _module("homeassistant.components")
    helpers = _module("homeassistant.helpers")
    homeassistant.components = components  # type: ignore[attr-defined]
    homeassistant.helpers = helpers  # type: ignore[attr-defined]

    _module(
        "homeassistant.components.fan",
        FanEntity=type("FanEntity", (), {}),
        FanEntityFeature=type("FanEntityFeature", (), {"SET_SPEED": 1}),
    )
    _module(
        "homeassistant.components.number",
        NumberEntity=type("NumberEntity", (), {}),
        NumberMode=type("NumberMode", (), {"SLIDER": "slider"}),
    )
    _module("homeassistant.config_entries", ConfigEntry=type("ConfigEntry", (), {}))
    _module("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
    _module(
        "homeassistant.const",
        EntityCategory=type("EntityCategory", (), {"CONFIG": "config"}),
        PERCENTAGE="%",
    )
    _module("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)


_install_fakes()

_PACKAGE = "vitesy_platform_test"
_package = types.ModuleType(_PACKAGE)
_package.__path__ = [str(PACKAGE_DIR)]
sys.modules[_PACKAGE] = _package


class FakeCoordinator:
    """Mirrors the coordinator bits used by the fan and number platforms.

    The unsubscribe returned by ``async_add_listener`` pops by key, like
    Home Assistant's, so calling it twice raises KeyError.
    """

    def __init__(self, *, is_natede_r0: bool = True, firmware: str | None = None):
        self.is_natede_r0 = is_natede_r0
        self.firmware = firmware
        self.listeners: dict[int, object] = {}
        self._next_id = 0

    @property
    def supports_writes(self) -> bool:
        return self.is_natede_r0 and self.firmware == "1.9.04"

    def async_add_listener(self, update_callback):
        self._next_id += 1
        listener_id = self._next_id
        self.listeners[listener_id] = update_callback

        def remove_listener() -> None:
            self.listeners.pop(listener_id)

        return remove_listener

    def async_update_listeners(self) -> None:
        for update_callback in list(self.listeners.values()):
            update_callback()  # type: ignore[operator]


class FakeEntry:
    def __init__(self, entry_id: str = "entry") -> None:
        self.entry_id = entry_id
        self.unload_callbacks: list[object] = []

    def async_on_unload(self, callback) -> None:
        self.unload_callbacks.append(callback)

    def async_unload(self) -> None:
        callbacks, self.unload_callbacks = self.unload_callbacks, []
        for callback in callbacks:
            callback()  # type: ignore[operator]


class FakeHass:
    def __init__(self, coordinator: FakeCoordinator, entry: FakeEntry) -> None:
        self.data = {"vitesy_local": {entry.entry_id: coordinator}}


class VitesyEntity:
    def __init__(self, coordinator: FakeCoordinator, key: str) -> None:
        self.coordinator = coordinator
        self.key = key


_const_spec = importlib.util.spec_from_file_location(
    f"{_PACKAGE}.const", PACKAGE_DIR / "const.py"
)
assert _const_spec is not None and _const_spec.loader is not None
const = importlib.util.module_from_spec(_const_spec)
sys.modules[f"{_PACKAGE}.const"] = const
_const_spec.loader.exec_module(const)

_module(f"{_PACKAGE}.coordinator", VitesyCoordinator=FakeCoordinator)
_module(f"{_PACKAGE}.entity", VitesyEntity=VitesyEntity)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        f"{_PACKAGE}.{name}", PACKAGE_DIR / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fan = _load("fan")
number = _load("number")


class LateEntityTests(unittest.IsolatedAsyncioTestCase):
    async def _setup(self, module, coordinator):
        entry = FakeEntry()
        hass = FakeHass(coordinator, entry)
        added: list[object] = []
        await module.async_setup_entry(hass, entry, added.extend)
        return entry, added

    async def test_fan_added_once_when_firmware_arrives_later(self) -> None:
        coordinator = FakeCoordinator(firmware=None)
        entry, added = await self._setup(fan, coordinator)

        self.assertEqual(added, [])
        self.assertEqual(len(coordinator.listeners), 1)

        coordinator.firmware = "1.9.04"
        coordinator.async_update_listeners()
        self.assertEqual(len(added), 1)
        self.assertIsInstance(added[0], fan.VitesyFan)

        coordinator.async_update_listeners()
        self.assertEqual(len(added), 1)

        entry.async_unload()
        self.assertEqual(coordinator.listeners, {})

    async def test_number_added_once_when_firmware_arrives_later(self) -> None:
        coordinator = FakeCoordinator(firmware=None)
        entry, added = await self._setup(number, coordinator)

        self.assertEqual(added, [])
        coordinator.firmware = "1.9.04"
        coordinator.async_update_listeners()
        coordinator.async_update_listeners()
        self.assertEqual(len(added), 1)
        self.assertIsInstance(added[0], number.VitesyInternalLeds)

        entry.async_unload()
        self.assertEqual(coordinator.listeners, {})

    async def test_entities_added_immediately_for_verified_firmware(self) -> None:
        for module in (fan, number):
            coordinator = FakeCoordinator(firmware="1.9.04")
            entry, added = await self._setup(module, coordinator)

            self.assertEqual(len(added), 1)
            self.assertEqual(coordinator.listeners, {})
            entry.async_unload()

    async def test_other_firmware_stays_read_only_and_unloads(self) -> None:
        for module in (fan, number):
            coordinator = FakeCoordinator(firmware="1.9.03")
            entry, added = await self._setup(module, coordinator)

            coordinator.async_update_listeners()
            self.assertEqual(added, [])
            self.assertEqual(len(coordinator.listeners), 1)

            entry.async_unload()
            self.assertEqual(coordinator.listeners, {})

    async def test_other_models_get_no_listener(self) -> None:
        for module in (fan, number):
            coordinator = FakeCoordinator(is_natede_r0=False, firmware=None)
            entry, added = await self._setup(module, coordinator)

            self.assertEqual(added, [])
            self.assertEqual(coordinator.listeners, {})
            entry.async_unload()


if __name__ == "__main__":
    unittest.main()
