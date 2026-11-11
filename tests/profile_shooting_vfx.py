"""Bounded VFX-only offscreen probe, NOT desktop/full-game performance acceptance.

Run from any cwd: python -B <repo>/tests/profile_shooting_vfx.py --repeat
Render+sync is wall time, not an isolated GPU timer measurement.
"""
import argparse
import ctypes
import json
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def working_set():
    if sys.platform != "win32":
        return None
    class Memory(ctypes.Structure):
        _fields_=[("cb",ctypes.c_ulong),("faults",ctypes.c_ulong),
                  *[(n,ctypes.c_size_t) for n in (
                      "peak","working","paged_peak","paged","nonpaged_peak","nonpaged","pagefile","pagefile_peak")]]
    process=ctypes.windll.kernel32.GetCurrentProcess
    process.restype=ctypes.c_void_p
    info=ctypes.windll.psapi.GetProcessMemoryInfo
    info.argtypes=(ctypes.c_void_p,ctypes.POINTER(Memory),ctypes.c_ulong)
    m=Memory()
    m.cb=ctypes.sizeof(m)
    if not info(process(),ctypes.byref(m),m.cb):
        raise ctypes.WinError()
    return round(m.working/1048576,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--burst",type=int,default=2,choices=range(1,65))
    parser.add_argument("--frames",type=int,default=60,choices=range(1,601))
    parser.add_argument("--repeat",action="store_true")
    args=parser.parse_args()
    from panda3d.core import Vec3, loadPrcFileData
    loadPrcFileData("vfx-profile","window-type offscreen\nwin-size 960 540\naudio-library-name null\nsync-video false")
    from direct.showbase.ShowBase import ShowBase

    from game.asset_loader import load_emitter_effect_definition
    from game.shooting_vfx import ShootingRenderer
    from game.vfx import VisualEffectManager
    base=ShowBase(windowType="offscreen")
    vfx=renderer=None
    try:
        base.camera.setPos(8,-18,10)
        base.camera.lookAt(6,10,1)
        vfx=VisualEffectManager(base.render)
        renderer=ShootingRenderer(base.render,vfx.texture,ROOT,base.win.getFbProperties().getSrgbColor())
        definitions=[load_emitter_effect_definition(ROOT,p).visual for p in (
            "blaster_pulse","sentinel_burst","rainbow_prism","form_study")]
        sim_times,draw_times=[],[]
        initial_memory=working_set()
        peaks=[0,0,0]
        seq=0
        for index in range(args.frames):
            start=time.perf_counter()
            if index==0 or args.repeat and index%15==0:
                for i,data in enumerate(definitions):
                    for j in range(args.burst):
                        renderer.start(data,seq,Vec3(i*4,0,j*.03),Vec3(0,1,0),20)
                        seq+=1
            for shot in tuple(renderer.shots):
                age=shot.age+1/60
                if age>=2 and not shot.ended:
                    renderer.end(shot)
                renderer.advance(shot,age,Vec3(shot.position.x,20*min(age,2),shot.position.z),shot.direction,20)
            renderer.render(base.camera)
            sim_times.append((time.perf_counter()-start)*1000)
            start=time.perf_counter()
            base.graphicsEngine.renderFrame()
            base.graphicsEngine.syncFrame()
            draw_times.append((time.perf_counter()-start)*1000)
            peaks=[max(a,b) for a,b in zip(peaks,(len(renderer.shots),renderer.element_count,renderer.segment_count))]
        report={
            "probe":"VFX-only offscreen, not desktop acceptance",
            "cpu":platform.processor(),"gpu":base.win.getGsg().getDriverRenderer(),
            "python":platform.python_version(),"resolution":[960,540],
            "frames":args.frames,"dt":1/60,"burst_per_profile":args.burst,"repeat":args.repeat,
            "peak_shots_elements_segments":peaks,
            "simulation_presentation_wall_ms_median":round(statistics.median(sim_times),2),
            "simulation_presentation_wall_ms_p95":round(sorted(sim_times)[int(.95*(len(sim_times)-1))],2),
            "render_sync_wall_ms_median":round(statistics.median(draw_times),2),
            "working_set_MiB_start_end":[initial_memory,working_set()],
            "dropped_births":renderer.dropped_births,"dropped_segments":renderer.dropped_segments,
            "shader_error":renderer.shader.getErrorFlag(),
        }
        print(json.dumps(report,indent=2))
        return int(report["shader_error"])
    finally:
        if renderer:
            renderer.cleanup()
        if vfx:
            vfx.cleanup()
        base.destroy()


if __name__=="__main__":
    raise SystemExit(main())
