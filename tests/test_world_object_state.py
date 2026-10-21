import unittest
from datetime import datetime, timedelta, timezone

from game.damage import DamageSystem
from game.world_object_state import (
    InMemoryWorldObjectStateStore,
    apply_world_object_damage,
    create_world_object_state,
    deserialize_world_object_state,
    process_due_respawn,
    register_object_damage_state,
    serialize_world_object_state,
)


class WorldObjectStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 10, 20, 10, 0, tzinfo=timezone.utc)

    def _damage_system(self, state):
        damage = DamageSystem()
        register_object_damage_state(damage, state, state.instance_id)
        return damage

    def test_absent_damage_has_no_health_and_shield_only_never_destroys(self) -> None:
        no_damage = create_world_object_state("sol", "decor_01", None)
        self.assertIsNone(no_damage.shield)
        self.assertIsNone(self._damage_system(no_damage).get("decor_01"))

        shield_only = create_world_object_state(
            "sol", "shield_01", {"maximum_shield": 5.0}
        )
        damage = self._damage_system(shield_only)
        first = apply_world_object_damage(
            shield_only, damage, "shield_01", 5.0, 50.0, self.now, lambda *_: 3600.0
        )
        second = apply_world_object_damage(
            shield_only, damage, "shield_01", 5.0, 50.0, self.now, lambda *_: 3600.0
        )
        self.assertEqual(first.component, "shield")
        self.assertEqual(second.component, "hull")
        self.assertEqual(shield_only.shield, 0.0)
        self.assertEqual(shield_only.hull, None)
        self.assertTrue(shield_only.active)
        self.assertFalse(shield_only.destroyed)
        self.assertIsNone(shield_only.respawn_at)

    def test_hull_destruction_selects_one_delay_and_respawns_at_inclusive_utc_boundary(self) -> None:
        state = create_world_object_state(
            "sol",
            "asteroid_001",
            {"maximum_shield": 2.0, "maximum_hull": 10.0},
        )
        damage = self._damage_system(state)
        selected = []

        def choose_delay(minimum: float, maximum: float) -> float:
            selected.append((minimum, maximum))
            return 42.0

        apply_world_object_damage(
            state, damage, state.instance_id, 2.0, 100.0, self.now,
            lambda *_: 3600.0, 30.0, 60.0,
        )
        destroyed = apply_world_object_damage(
            state, damage, state.instance_id, 2.0, 100.0,
            self.now.astimezone(timezone(timedelta(hours=2))),
            choose_delay, 30.0, 60.0,
        )
        due = self.now + timedelta(seconds=42.0)
        self.assertTrue(destroyed.destroyed)
        self.assertEqual(state.respawn_at, due)
        self.assertEqual(selected, [(30.0, 60.0)])
        self.assertTrue(damage.get(state.instance_id).destroyed)
        self.assertFalse(process_due_respawn(state, damage, state.instance_id, due - timedelta(microseconds=1)))
        self.assertTrue(process_due_respawn(state, damage, state.instance_id, due))
        self.assertEqual((state.map_id, state.instance_id), ("sol", "asteroid_001"))
        self.assertEqual((state.shield, state.hull), (2.0, 10.0))
        self.assertTrue(state.active)
        self.assertFalse(state.destroyed)
        self.assertIsNone(state.respawn_at)
        self.assertFalse(process_due_respawn(state, damage, state.instance_id, due))
        self.assertEqual(selected, [(30.0, 60.0)])
        self.assertEqual(damage.get(state.instance_id).maximum_hull, 10.0)

    def test_repeated_hits_and_respawn_processing_are_idempotent(self) -> None:
        state = create_world_object_state(
            "sol", "asteroid_002", {"maximum_hull": 1.0}
        )
        damage = self._damage_system(state)
        selections = []
        choose = lambda minimum, maximum: selections.append((minimum, maximum)) or minimum
        first = apply_world_object_damage(
            state, damage, state.instance_id, 1.0, 10.0, self.now, choose
        )
        self.assertTrue(first.destroyed)
        self.assertEqual(len(selections), 1)
        self.assertIsNone(
            apply_world_object_damage(
                state, damage, state.instance_id, 1.0, 10.0, self.now, choose
            )
        )
        self.assertEqual(len(selections), 1)

    def test_serialization_and_in_memory_store_preserve_damage_and_timestamp(self) -> None:
        partial = create_world_object_state(
            "sol", "asteroid_active", {"maximum_shield": 4.0, "maximum_hull": 20.0}
        )
        partial_damage = self._damage_system(partial)
        apply_world_object_damage(
            partial, partial_damage, partial.instance_id, 3.0, 20.0, self.now,
            lambda *_: self.fail("an active object does not select a respawn delay"),
        )
        partial_store = InMemoryWorldObjectStateStore()
        partial_store.write(partial)
        partial_restored = partial_store.read("sol", "asteroid_active")
        self.assertTrue(partial_restored.active)
        self.assertEqual((partial_restored.shield, partial_restored.hull), (1.0, 20.0))
        self.assertIsNone(partial_restored.respawn_at)

        state = create_world_object_state(
            "sol", "asteroid_003", {"maximum_shield": 4.0, "maximum_hull": 20.0}
        )
        damage = self._damage_system(state)
        selected = []
        choose_delay = lambda minimum, maximum: selected.append((minimum, maximum)) or 42.0
        apply_world_object_damage(
            state, damage, state.instance_id, 3.0, 20.0, self.now,
            choose_delay, 30.0, 60.0,
        )
        apply_world_object_damage(
            state, damage, state.instance_id, 1.0, 20.0, self.now,
            lambda *_: self.fail("respawn delay must not be selected before hull destruction"),
            30.0, 60.0,
        )
        apply_world_object_damage(
            state, damage, state.instance_id, 1.0, 20.0, self.now,
            choose_delay,
            30.0, 60.0,
        )
        restored = deserialize_world_object_state(serialize_world_object_state(state))
        store = InMemoryWorldObjectStateStore()
        store.write(restored)
        loaded = store.read("sol", "asteroid_003")
        self.assertEqual(loaded, restored)
        self.assertEqual(loaded.shield, 0.0)
        self.assertEqual(loaded.hull, 0.0)
        self.assertEqual(loaded.respawn_at, self.now + timedelta(seconds=42.0))
        self.assertEqual(loaded.respawn_at.tzinfo, timezone.utc)
        self.assertEqual(selected, [(30.0, 60.0)])

    def test_rejects_invalid_utc_state_and_respawn_delay(self) -> None:
        state = create_world_object_state("sol", "asteroid_004", {"maximum_hull": 1.0})
        damage = self._damage_system(state)
        with self.assertRaisesRegex(ValueError, "Zeitzone"):
            apply_world_object_damage(
                state, damage, state.instance_id, 1.0, 1.0,
                datetime(2026, 10, 20), lambda *_: 1.0,
            )
        with self.assertRaisesRegex(ValueError, "Assetgrenzen"):
            apply_world_object_damage(
                state, damage, state.instance_id, 1.0, 1.0, self.now,
                lambda *_: 10.0, 30.0, 60.0,
            )

    def test_generated_slot_changes_fail_closed_when_state_exists(self) -> None:
        store = InMemoryWorldObjectStateStore()
        state = create_world_object_state("sol", "field_belt_slot_0000", None)
        store.write(state)
        store.validate_generated_slots(
            "sol", {"field_belt_slot_0000": "a" * 64}
        )
        self.assertEqual(store.read("sol", state.instance_id), state)

        with self.assertRaisesRegex(ValueError, "Migration erforderlich"):
            store.validate_generated_slots(
                "sol", {"field_belt_slot_0000": "b" * 64}
            )
        with self.assertRaisesRegex(ValueError, "Migration erforderlich"):
            store.validate_generated_slots("sol", {})


if __name__ == "__main__":
    unittest.main()
