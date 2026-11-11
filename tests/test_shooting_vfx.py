"""VFX1 contract tests; no desktop appearance/performance assertions."""
import copy
import json
import math
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from panda3d.core import NodePath, Vec3

from game.asset_loader import AssetLoadError, load_emitter_effect_definition
from game.shooting_vfx import (
    MAX_CATCHUP,
    MAX_ELEMENTS,
    MAX_INSTANCE,
    MAX_SEGMENTS,
    ShootingRenderer,
    ShootingSimulation,
    frame,
    gradient,
    linear,
    validate,
)
from game.vfx import VisualEffectManager

ROOT = Path(__file__).resolve().parents[1]


def authored(name="blaster_pulse"):
    return json.loads((ROOT/f"assets/emitter_effects/{name}/effect.json").read_text())


def definition(name="blaster_pulse"):
    return load_emitter_effect_definition(ROOT,name).visual


def one_emitter(**changes):
    data=authored()["visual"]
    emitter=data["emitters"][1]
    emitter.update(changes)
    data["emitters"]=[emitter]
    return data


class ValidationTests(unittest.TestCase):
    def test_all_bundled_references_frozen_same_metadata(self):
        for path in (ROOT/"assets/emitter_effects").glob("*/effect.json"):
            data=json.loads(path.read_text())
            result=load_emitter_effect_definition(ROOT,path.parent.name)
            self.assertEqual(data["schema_version"],1)
            self.assertEqual(data["asset_type"],"emitter_effect")
            if "header" in result.visual:
                with self.assertRaises(TypeError):
                    result.visual["header"]["duration"]=2
            validate(data["visual"],ROOT,str(path))

    def test_invalid_paths_values_and_obsolete_payload(self):
        invalid=[
            ("old", lambda d: d.update(shape="orb")),
            ("unknown", lambda d: d["emitters"][0].update(typo=True)),
            ("duplicate", lambda d: d["emitters"].append(copy.deepcopy(d["emitters"][0]))),
            ("nan", lambda d: d["emitters"][0].update(size=float("nan"))),
            ("size", lambda d: d["emitters"][0].update(size=0)),
            ("boolean_number", lambda d: d["emitters"][0].update(size=True)),
            ("life", lambda d: d["emitters"][0].update(lifetime=-1)),
            ("attached", lambda d: d["emitters"][0].update(speed_factor=1)),
            ("invalid_binding", lambda d: d["emitters"][0].update(binding="invalid")),
            ("invalid_source_binding", lambda d: d["emitters"][0].update(bind_to_source="yes")),
            ("emission", lambda d: d["emitters"][1]["emission"].update(rate=10)),
            ("immediate", lambda d: d["emitters"][1]["emission"].pop("immediate")),
            ("range", lambda d: d["emitters"][2].update(size=[1,.1])),
            ("palette", lambda d: [c.update(weight=0) for c in d["emitters"][2]["palette"]]),
            ("escape", lambda d: d["emitters"][0].update(texture="assets/../../outside.png")),
            ("absolute", lambda d: d["emitters"][0].update(texture="C:/texture.png")),
            ("missing", lambda d: d["emitters"][0].update(texture="assets/not_here.png")),
            ("limit", lambda d: d["emitters"][0].update(limit=10000)),
        ]
        for name,mutate in invalid:
            with self.subTest(name=name):
                data=authored()["visual"]
                mutate(data)
                with self.assertRaisesRegex(ValueError,"fixture:"):
                    validate(data,ROOT,"fixture")

    def test_gradient_order_opacity_and_trail_validation(self):
        for mutate in (
            lambda e: e["spatial_gradient"]["stops"].reverse(),
            lambda e: e["spatial_gradient"]["stops"][1].update(at=0),
            lambda e: e["spatial_gradient"]["stops"][0].update(opacity=2),
            lambda e: e["trail"].update(segments=0),
            lambda e: e["trail"].update(width=0),
            lambda e: e["trail"]["spatial_gradient"].update(axis="vertical"),
        ):
            data=authored("rainbow_prism")["visual"]
            mutate(data["emitters"][0])
            with self.assertRaises(ValueError):
                validate(data,ROOT,"fixture")

    def test_loader_reports_asset_emitter_field_and_rejects_old_effect_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"assets/emitter_effects/blaster_pulse/effect.json"
            path.parent.mkdir(parents=True)
            data=authored()
            data["visual"]["emitters"][1]["size"]=-1
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(AssetLoadError,r"blaster_pulse.*emitters\[1\]\(rings\).size"):
                load_emitter_effect_definition(root,"blaster_pulse")
            data["asset_type"]="weapon_effect"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(AssetLoadError,"asset_type"):
                load_emitter_effect_definition(root,"blaster_pulse")

    def test_checked_texture_decode_and_path(self):
        from panda3d.core import Filename, PNMImage
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            target=root/"content/textures/test.png"
            target.parent.mkdir(parents=True)
            data=authored()["visual"]
            data["emitters"][0]["texture"]="content/textures/test.png"
            target.write_bytes(b"corrupt image")
            with self.assertRaisesRegex(ValueError,"texture"):
                validate(data,root,"fixture")
            image=PNMImage(2,2,4)
            image.fill(1)
            image.alphaFill(1)
            image.write(Filename.fromOsSpecific(str(target)))
            validate(data,root,"fixture")
            parent=NodePath("resource-check")
            flashes=VisualEffectManager(parent)
            renderer=ShootingRenderer(parent,flashes.texture,root)
            renderer.start(data,1,Vec3(0),Vec3(0,1,0),10)
            renderer.render()
            self.assertEqual(len(renderer.resources),1)
            renderer.cleanup()
            self.assertFalse(renderer.resources)
            flashes.cleanup()
            self.assertEqual(parent.getNumChildren(),0)


class SimulationTests(unittest.TestCase):
    def trajectory(self,parts,definition_=None):
        sim=ShootingSimulation()
        shot=sim.start(definition_ or definition(),42,Vec3(0),Vec3(0,1,0),10)
        age=0
        for dt in parts:
            age+=dt
            sim.advance(shot,age,Vec3(0,10*age,0),Vec3(0,1,0),10)
        return sim,shot

    def test_generic_emitter_runs_without_weapon_header_or_event_profiles(self):
        data=one_emitter()
        data.pop("header")
        data.pop("events")
        sim=ShootingSimulation()
        shot=sim.start(data,42,Vec3(0),Vec3(0,1,0),10)
        sim.advance(shot,.2,Vec3(0,2,0),Vec3(0,1,0),10)
        self.assertTrue(shot.elements)

    def test_partition_invariant_id_time_random_and_position(self):
        _,coarse=self.trajectory([.6])
        _,fine=self.trajectory([.01]*60)
        coarse.elements.sort(key=lambda e:e.identity)
        fine.elements.sort(key=lambda e:e.identity)
        self.assertEqual([e.identity for e in coarse.elements],[e.identity for e in fine.elements])
        for a,b in zip(coarse.elements,fine.elements):
            self.assertAlmostEqual(a.birth,b.birth,places=8)
            self.assertAlmostEqual(a.initial_size,b.initial_size,places=8)
            self.assertAlmostEqual(a.lifetime,b.lifetime,places=8)
            self.assertEqual(a.color,b.color)
            self.assertLess((a.position-b.position).length(),1e-5)
        rings=[e for e in coarse.elements if e.emitter["id"]=="rings"]
        self.assertGreater(len({round(e.position.y,4) for e in rings}),1)

    def test_immediate_delay_rate_count_duration(self):
        data=one_emitter(emission={"mode":"rate","rate":10,"immediate":False,"count":2,"delay":.2,"duration":.35})
        _,shot=self.trajectory([.8],data)
        self.assertEqual([round(e.birth,4) for e in shot.elements],[.3,.3,.4,.4,.5,.5])
        data["header"]={"duration":.35}
        _,shot=self.trajectory([.8],data)
        self.assertEqual(len(shot.elements),2)

    def test_growth_exact_and_negative_never_inverts(self):
        _sim,shot=self.trajectory([.01],one_emitter(emission={"mode":"once","count":1}))
        e=shot.elements[0]
        e.age=3
        self.assertAlmostEqual(e.size,4.,places=7)
        data=one_emitter(size=.4,growth=-1,lifetime=3,emission={"mode":"once","count":1})
        _sim,shot=self.trajectory([1],data)
        self.assertEqual(shot.elements,[])

    def test_attached_free_speed_multiplier_and_birth_speed(self):
        data=one_emitter(speed_factor=-.5,emission={"mode":"once","count":1})
        sim,shot=self.trajectory([.2],data)
        e=shot.elements[0]
        self.assertAlmostEqual(e.position.y,-1)
        sim.advance(shot,.4,Vec3(0,20,0),Vec3(0,1,0),200)
        self.assertAlmostEqual(e.position.y,-2)
        attached=authored()["visual"]
        attached["emitters"]=attached["emitters"][:1]
        attached["emitters"][0]["offset"]=[1,2,3]
        _,shot=self.trajectory([.2],attached)
        self.assertLess((shot.elements[0].position-Vec3(1,4,3)).length(),1e-6)

    def test_source_bound_particles_move_within_the_current_emitter_frame(self):
        data = one_emitter(
            binding="free",
            bind_to_source=True,
            speed_factor=1.0,
            emission={"mode": "once", "count": 1},
        )
        validate(data, ROOT, "source-binding")
        sim = ShootingSimulation()
        initial_axes = (Vec3(1, 0, 0), Vec3(0, -1, 0), Vec3(0, 0, -1))
        shot = sim.start(
            data, 42, Vec3(0), Vec3(0, -1, 0), 4.0, axes=initial_axes
        )
        sim.advance(
            shot, 1.0, Vec3(10, 0, 0), Vec3(1, 0, 0), 4.0,
            axes=(Vec3(0, 1, 0), Vec3(1, 0, 0), Vec3(0, 0, -1)),
        )
        self.assertEqual(len(shot.elements), 1)
        self.assertLess((shot.elements[0].position - Vec3(14, 0, 0)).length(), 1e-6)

    def test_uniform_solid_angle_and_palette_dedicated_rng(self):
        data=one_emitter(size=1,lifetime=10,speed_factor=1,cone_half_angle_degrees=10,
                         emission={"mode":"once","count":64})
        # Sample independent seeds, without consuming gameplay random.
        random.seed(123)
        state=random.getstate()
        cosines=[]
        for seed in range(20):
            sim=ShootingSimulation()
            shot=sim.start(data,seed,Vec3(0),Vec3(0,1,0),10)
            for e in shot.elements:
                cosine=e.velocity.normalized().y
                self.assertGreaterEqual(cosine,math.cos(math.radians(10))-1e-6)
                cosines.append(cosine)
        self.assertEqual(state,random.getstate())
        self.assertAlmostEqual(sum(cosines)/len(cosines),(1+math.cos(math.radians(10)))/2,delta=.0005)

    def test_dropped_emitter_does_not_shift_other_rng(self):
        a=authored()["visual"]
        b=copy.deepcopy(a)
        a["emitters"][1]["limit"]=1
        _,s1=self.trajectory([.2]*3,a)
        _,s2=self.trajectory([.2]*3,b)
        sparks=lambda s:[(e.identity,e.color,e.initial_size,tuple(e.velocity)) for e in s.elements if e.emitter["id"]=="sparks"]
        self.assertEqual(sparks(s1),sparks(s2))

    def test_catchup_drops_without_deferred_burst_and_all_limits(self):
        data=one_emitter(lifetime=60,emission={"mode":"rate","rate":1000,"immediate":True,"count":1},limit=256)
        sim,shot=self.trajectory([10],data)
        self.assertLessEqual(len(shot.elements),MAX_CATCHUP+1)
        self.assertGreater(sim.dropped_births,9000)
        before=len(shot.elements)
        sim.advance(shot,10,shot.position,shot.direction,shot.speed)
        self.assertEqual(len(shot.elements),before)
        self.assertGreaterEqual(shot.next_events["rings"],10001)
        for _ in range(100):
            sim.start(data,1,Vec3(0),Vec3(0,1,0),10)
        for s in sim.shots:
            sim.advance(s,1,Vec3(0,10,0),Vec3(0,1,0),10)
        self.assertLessEqual(sim.element_count,MAX_ELEMENTS)
        self.assertTrue(all(len(s.elements)<=MAX_INSTANCE for s in sim.shots))

    def test_transport_frame_vertical_continuous(self):
        old=None
        for i in range(101):
            direction=Vec3(.0001,math.cos(i*math.pi/100),math.sin(i*math.pi/100))
            axes=frame(direction,old)
            for v in axes:
                self.assertAlmostEqual(v.length(),1,places=5)
            self.assertAlmostEqual(axes[0].dot(axes[1]),0,places=5)
            if old:
                self.assertGreater(old[0].dot(axes[0]),.99)
            old=axes

    def test_linear_color_gradient_fade_and_seeded_shimmer(self):
        g={"stops":[{"at":0,"rgb":[0,0,0],"opacity":0},{"at":1,"rgb":[1,1,1],"opacity":1}]}
        self.assertEqual(gradient(None,.5),(1,1,1,1))
        self.assertEqual(gradient(g,.5),(.5,.5,.5,.5))
        self.assertAlmostEqual(linear(.5),.21404114)
        data=one_emitter(lifetime_gradient=g,fade_in=1,brightness=2,
                         shimmer={"frequency":1,"amplitude":.5,"random_phase":True},
                         emission={"mode":"once","count":1})
        _,a=self.trajectory([.5],data)
        _,b=self.trajectory([.5],data)
        self.assertEqual(a.elements[0].tint(),b.elements[0].tint())
        self.assertLess(a.elements[0].tint()[3],1)

    def test_trail_sampling_world_fixed_drain_expiry_and_discontinuity(self):
        sim,shot=self.trajectory([.1,.1],definition("sentinel_burst"))
        e=shot.elements[0]
        points=copy.deepcopy(e.points)
        self.assertGreater(len(points),2)
        self.assertAlmostEqual(points[-1][1].y,2,places=5)
        sim.advance(shot,.3,Vec3(0,3,0),Vec3(0,1,0),10)
        self.assertEqual(tuple(e.points[0][1]),tuple(points[0][1]))
        sim.advance(shot,.4,Vec3(0,100,0),Vec3(0,1,0),10,discontinuity=True)
        self.assertTrue(e.points[-1][2])
        before=len(e.points)
        sim.advance(shot,.45,shot.position,shot.direction,10)
        self.assertEqual(len(e.points),before)
        sim.end(shot)
        self.assertFalse(e.visible)
        sim.advance(shot,.6,shot.position,shot.direction,10)
        self.assertTrue(e.points)
        self.assertTrue(all(.6-p[0]<.5 for p in e.points))
        sim.advance(shot,1.,shot.position,shot.direction,10)
        self.assertEqual(shot.elements,[])
        self.assertLessEqual(sim.segment_count,MAX_SEGMENTS)

    def test_trail_partition_invariance_straight_motion(self):
        _,a=self.trajectory([.2],definition("sentinel_burst"))
        _,b=self.trajectory([.01]*20,definition("sentinel_burst"))
        self.assertEqual(len(a.elements[0].points),len(b.elements[0].points))
        for p,q in zip(a.elements[0].points,b.elements[0].points):
            self.assertAlmostEqual(p[0],q[0],places=7)
            self.assertLess((p[1]-q[1]).length(),1e-5)

    def test_trail_budget_counters_breaks_and_force_discard(self):
        sim=ShootingSimulation()
        for i in range(100):
            shot=sim.start(definition("sentinel_burst"),i,Vec3(0),Vec3(0,1,0),10)
            sim.advance(shot,.5,Vec3(0,5,0),Vec3(0,1,0),10)
        self.assertLessEqual(sim.segment_count,MAX_SEGMENTS)
        self.assertGreater(sim.segment_count,MAX_SEGMENTS-10)
        self.assertGreater(sim.dropped_segments,0)
        for shot in tuple(sim.shots):
            sim.advance(shot,.6,Vec3(0,100,0),Vec3(0,1,0),10,discontinuity=True)
        self.assertLessEqual(sim.segment_count,MAX_SEGMENTS)
        self.assertEqual(sim.segment_count,sum(max(0,len(e.points)-1) for s in sim.shots for e in s.elements))
        self.assertEqual(sim.element_count,sum(len(s.elements) for s in sim.shots))
        sim.cleanup()
        self.assertEqual((sim.element_count,sim.segment_count),(0,0))


class RendererTests(unittest.TestCase):
    def test_shared_geometry_distinct_nodes_all_shapes_orientations_and_cleanup(self):
        root=NodePath("test")
        flashes=VisualEffectManager(root)
        renderer=ShootingRenderer(root,flashes.texture,ROOT)
        shots=[]
        for name in ("blaster_pulse","sentinel_burst","rainbow_prism","form_study"):
            s=renderer.start(definition(name),1,Vec3(0),Vec3(0,1,0),10)
            renderer.advance(s,.3,Vec3(0,3,0),Vec3(0,1,0),10)
            shots.append(s)
        renderer.render()
        nodes=[e.node for s in shots for e in s.elements]
        self.assertEqual(len({n.getKey() for n in nodes}),len(nodes))
        self.assertEqual({e.emitter["shape"] for s in shots for e in s.elements},
                         {"sphere","ring","smoke","horizontal_line","vertical_line"})
        self.assertTrue(root.findAllMatches("**/shooting-trail"))
        for s in shots:
            renderer.end(s)
            renderer.advance(s,61,s.position,s.direction,s.speed)
        renderer.render()
        self.assertEqual(renderer.shots,[])
        self.assertTrue(renderer.pool)
        renderer.cleanup()
        renderer.cleanup()
        flashes.cleanup()
        self.assertEqual(root.getNumChildren(),0)

    def test_constant_ring_width_and_rotation_repeatable(self):
        data=one_emitter(constant_width=True,rotation=12,angular_velocity=20,
                         emission={"mode":"once","count":1})
        root=NodePath("test")
        flashes=VisualEffectManager(root)
        renderer=ShootingRenderer(root,flashes.texture,ROOT)
        shot=renderer.start(data,1,Vec3(0),Vec3(0,1,0),10)
        renderer.advance(shot,.5,Vec3(0,5,0),Vec3(0,1,0),10)
        renderer.render()
        quat=shot.elements[0].node.getQuat()
        renderer.render()
        self.assertTrue(quat.almostEqual(shot.elements[0].node.getQuat(),1e-5))
        renderer.cleanup()
        flashes.cleanup()


class RuntimeBoundaryTests(unittest.TestCase):
    def test_preview_time_controls_isolation_events_and_repeatable_cleanup(self):
        from game.runtime import GameRuntime
        runtime=GameRuntime(headless=True)
        original_camera=runtime.camera
        try:
            runtime.camera=NodePath("preview-camera")
            expected_ring_templates = sum(
                any(emitter["id"] == "rings" for emitter in json.loads(path.read_text())["visual"]["emitters"])
                for path in (ROOT / "assets" / "emitter_effects").glob("*/effect.json")
            )
            self.assertEqual(
                runtime.create_vfx_showcase(speed=20,seed=123,stress=2,isolate="rings"),
                expected_ring_templates,
            )
            initial=runtime._vfx_demo_projectiles
            self.assertEqual(len(initial),expected_ring_templates*2)
            self.assertTrue(all(e.emitter["id"]=="rings" for p in initial for e in p.shot.elements))
            identities=[(p.shot.seed,tuple(e.identity for e in p.shot.elements)) for p in initial]
            task=SimpleNamespace(cont="continue")
            clock=SimpleNamespace(getGlobalClock=lambda:SimpleNamespace(getDt=lambda:.25))
            with patch("game.runtime.ClockObject",clock):
                runtime._vfx_demo_control("pause")
                runtime._update_vfx_showcase(task)
                self.assertTrue(all(p.shot.age==0 for p in initial))
                runtime._vfx_demo_control("step")
                runtime._update_vfx_showcase(task)
                self.assertTrue(all(abs(p.shot.age-1/60)<1e-9 for p in initial))
                runtime._vfx_demo_control("slow")
                runtime._vfx_demo_control("pause")
                runtime._update_vfx_showcase(task)
                self.assertTrue(all(abs(p.shot.age-(1/60+.025))<1e-9 for p in initial))
                runtime._vfx_demo_control("slow")
                runtime._update_vfx_showcase(task)
                self.assertEqual(
                    len(runtime._vfx_demo_projectiles), expected_ring_templates * 4
                )
                runtime._vfx_demo_control("repeat")
                runtime._vfx_demo_control("expiry")
                self.assertTrue(all(p.shot.ended for p in runtime._vfx_demo_projectiles))
            drain_clock=SimpleNamespace(getGlobalClock=lambda:SimpleNamespace(getDt=lambda:61.))
            with patch("game.runtime.ClockObject",drain_clock):
                runtime._update_vfx_showcase(task)
            self.assertTrue(
                all(
                    effect.shot in runtime.shooting_vfx.shots
                    for effect in runtime.engine_effects.values()
                )
            )
            self.assertFalse(runtime._vfx_demo_projectiles)
            self.assertEqual(runtime.vfx.active_count,0)
            expected_hit_profiles = sum(
                definition.get("events", {}).get("impacts", {}).get("shield") is not None
                for definition in runtime._vfx_demo_templates
            )
            runtime._vfx_demo_control("hit")
            self.assertEqual(runtime.vfx.active_count, expected_hit_profiles)
            self.assertFalse(runtime.weapon_system.projectiles)
            runtime._vfx_demo_control("camera")
            self.assertTrue(runtime._vfx_demo_side)
            runtime.create_vfx_showcase(speed=20,seed=123,stress=2,isolate="rings")
            self.assertEqual(
                [(p.shot.seed,tuple(e.identity for e in p.shot.elements)) for p in runtime._vfx_demo_projectiles],
                identities,
            )
            runtime._clear_vfx_showcase()
            self.assertEqual(
                set(runtime.shooting_vfx.shots),
                {effect.shot for effect in runtime.engine_effects.values()},
            )
            self.assertEqual(
                runtime.shooting_vfx.element_count,
                sum(len(effect.shot.elements) for effect in runtime.engine_effects.values()),
            )
            self.assertEqual(
                runtime.shooting_vfx.segment_count,
                sum(
                    max(0, len(element.points) - 1)
                    for effect in runtime.engine_effects.values()
                    for element in effect.shot.elements
                ),
            )
            self.assertEqual(runtime.vfx.active_count,0)
        finally:
            runtime.camera=original_camera
            runtime.close_runtime()

    def test_short_lived_successful_shot_starts_ends_drains_and_rebuild_cleans(self):
        from dataclasses import replace

        from panda3d.core import Point2

        from game.runtime import GameRuntime
        from game.weapons import WeaponConfig, WeaponMount
        runtime=GameRuntime(headless=True)
        camera=runtime.camera
        try:
            module=next(m for m in runtime.ship_assembly.modules if m.weapon_config)
            config=replace(WeaponConfig.from_asset_config(module.weapon_config),
                           range=.1,projectile_speed=20,firing_cone_angle=180)
            mount=WeaponMount("test",Vec3(10000,0,0),Vec3(0,1,0),config,owner_id="player_ship_01")
            runtime._mounted_weapons=lambda:(mount,)
            runtime._own_ship_path_blocked=lambda *_:False
            runtime._current_screen_point=lambda:Point2(0,0)
            runtime.camera=NodePath("test-camera")
            runtime._fire_held=True
            with patch("game.runtime.camera_world_ray",return_value=(Vec3(10000,0,0),Vec3(0,1,0))):
                runtime._update_weapons(.1)
            self.assertFalse(runtime.weapon_system.projectiles)
            self.assertFalse(runtime.projectile_visuals)
            renderer=runtime.shooting_vfx
            weapon_shots = [shot for shot in renderer.shots if shot.key is not None]
            self.assertEqual(len(weapon_shots),1)
            weapon_shot = weapon_shots[0]
            self.assertTrue(weapon_shot.ended)
            self.assertTrue(all(not e.visible for e in weapon_shot.elements if e.emitter["binding"]=="attached"))
            self.assertTrue(any(e.visible for e in weapon_shot.elements if e.emitter["binding"]=="free"))
            runtime._update_projectile_visuals(4)
            self.assertFalse(any(shot.key is not None for shot in renderer.shots))
            self.assertEqual(len(renderer.shots), len(runtime.engine_effects))
            runtime.camera=camera
            runtime.rebuild_scene()
            self.assertFalse(renderer.shots)
            self.assertFalse(renderer.pool)
            self.assertEqual(
                len(runtime.shooting_vfx.shots), len(runtime.engine_effects)
            )
        finally:
            runtime.camera=camera
            runtime.close_runtime()


if __name__ == "__main__":
    unittest.main()
