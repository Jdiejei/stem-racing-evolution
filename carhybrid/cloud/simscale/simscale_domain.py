"""Build a whole-car named-face STEP air volume (domain.step) from a carhybrid/make_car.py output folder.

Input folder (e.g. /tmp/car/evo):
  body_full.stl   whole car body + wings + supports + nose + halo (metres, car frame)
  wheelF.stl      +y front wheel (metres, car frame)
  wheelR.stl      +y rear wheel (metres, car frame)
  wheels.json     {"wheelF": [x, y, z], "wheelR": [x, y, z]} in metres

Output:
  domain.step     half wind tunnel x [-771, 2314] mm, y [0, 192] mm, z [z_road, 245] mm
                  with faces tagged via SDL/TYSA_UNAME:
                    inlet, outlet, symmetry, side, top, ground, wheelF, wheelR
                  (all remaining unnamed faces belong to the car).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import repo_paths  # noqa: E402,F401

ROAD_GAP_MM = 0.15
DOMAIN_MM = ((-771.0, 0.0, 0.0), (2314.0, 192.0, 245.0))
DEFAULT_CAR_FACES = 14000


class GeometryError(ValueError):
    """Raised when a car's air-volume STEP cannot be built cleanly."""


def _clean_decimate_half(body_mm: trimesh.Trimesh, target_faces: int) -> tuple[trimesh.Trimesh, dict]:
    """Clip body to y >= -2 mm (clean symmetry overlap) and quadric-decimate to watertight target_faces."""
    import manifold3d as mf
    import pymeshlab as ml
    import cadio as CI

    m_body = CI.to_manifold(body_mm)
    box = mf.Manifold.cube([2000.0, 500.0, 500.0]).translate([-500.0, -2.0, -100.0])
    half = CI.clean(CI.from_manifold(m_body ^ box))
    ms = ml.MeshSet()
    ms.add_mesh(ml.Mesh(half.vertices, half.faces))
    ms.meshing_decimation_quadric_edge_collapse(
        targetfacenum=int(target_faces),
        qualitythr=0.5,
        preservenormal=True,
        planarquadric=True,
        planarweight=0.002,
        optimalplacement=True,
        preservetopology=True,
        autoclean=True,
    )
    mm = ms.current_mesh()
    m = trimesh.Trimesh(mm.vertex_matrix(), mm.face_matrix(), process=True)
    if m.volume < 0:
        m.invert()
    if not m.is_watertight:
        raise GeometryError(f"decimated body ({target_faces} faces) is not watertight")
    _, d, _ = trimesh.proximity.closest_point(m, half.sample(15000, seed=0))
    return m, {"mean": float(d.mean()), "p99": float(np.percentile(d, 99)), "max": float(d.max())}


def _stl_solid(mesh_mm: trimesh.Trimesh):
    """Closed triangle mesh (mm) -> OpenCASCADE TopoDS_Solid."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.StlAPI import StlAPI_Reader
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Shape

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "m.stl"
        mesh_mm.export(p)
        shape = TopoDS_Shape()
        StlAPI_Reader().Read(shape, str(p))
    sew = BRepBuilderAPI_Sewing(1e-4)
    sew.Add(shape)
    sew.Perform()
    ex = TopExp_Explorer(sew.SewedShape(), TopAbs_SHELL)
    if not ex.More():
        raise GeometryError("OpenCASCADE sewing produced no shell")
    shell = TopoDS.Shell(ex.Current())
    solid = BRepBuilderAPI_MakeSolid(shell).Solid()
    fix = ShapeFix_Solid(solid)
    fix.Perform()
    return fix.Solid()


def _volume(shape) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    return float(g.Mass())


def _label_faces(fluid, cut, wheel_s: dict, domain) -> dict:
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    (x0, y0, z0), (x1, y1, z1) = domain
    tol = 1e-3
    labels = {}
    wheel_faces = []
    for name, ws in wheel_s.items():
        ex = TopExp_Explorer(ws, TopAbs_FACE)
        while ex.More():
            f = ex.Current()
            mod = cut.Modified(f)
            if mod.Size() if hasattr(mod, "Size") else len(mod):
                for g in mod:
                    wheel_faces.append((g, name))
            elif not cut.IsDeleted(f):
                wheel_faces.append((f, name))
            ex.Next()
    ex = TopExp_Explorer(fluid, TopAbs_FACE)
    while ex.More():
        f = TopoDS.Face(ex.Current())
        name = None
        s = BRepAdaptor_Surface(f)
        if s.GetType() == GeomAbs_Plane:
            pl = s.Plane()
            n = pl.Axis().Direction()
            o = pl.Location()
            nv = np.array([n.X(), n.Y(), n.Z()])
            ov = np.array([o.X(), o.Y(), o.Z()])
            for nm, ax, val in (
                ("inlet", 0, x0),
                ("outlet", 0, x1),
                ("symmetry", 1, y0),
                ("side", 1, y1),
                ("ground", 2, z0),
                ("top", 2, z1),
            ):
                if abs(abs(nv[ax]) - 1.0) < 1e-9 and abs(ov[ax] - val) < tol:
                    name = nm
                    break
        if name is None:
            for g, wn in wheel_faces:
                if f.IsSame(g):
                    name = wn
                    break
        if name is not None:
            labels[f] = name
        ex.Next()
    return labels


def _write_step(fluid, labels: dict, out: Path) -> None:
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Controller, STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    lab = st.AddShape(fluid, False)
    TDataStd_Name.Set_s(lab, TCollection_ExtendedString("fluid"))
    for f, name in labels.items():
        sub = st.AddSubShape(lab, f)
        if not sub.IsNull():
            TDataStd_Name.Set_s(sub, TCollection_ExtendedString(name))
    STEPCAFControl_Controller.Init_s()
    assert Interface_Static.SetIVal_s("write.stepcaf.subshapes.name", 1), "subshape-name option missing"
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    assert w.Transfer(doc, STEPControl_AsIs), "STEP transfer failed"
    assert w.Write(str(out)) == IFSelect_RetDone, "STEP write failed"


def build_air_volume(folder: Path, out: Path, faces: int = DEFAULT_CAR_FACES, domain=DOMAIN_MM) -> dict:
    """Build domain.step + wheel spin metadata from a carhybrid/make_car.py evo folder."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.OCP.collections import List_TopoDS_Shape
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt

    t0 = time.time()
    folder = Path(folder)
    body = trimesh.load(folder / "body_full.stl", force="mesh")
    body.apply_scale(1e3)  # m -> mm
    body_half, dev = _clean_decimate_half(body, faces)
    car_s = _stl_solid(body_half)

    wheels_mm, wheel_s, wheel_meta = {}, {}, {}
    wjson = json.loads((folder / "wheels.json").read_text()) if (folder / "wheels.json").exists() else {}
    for wname in ("wheelF", "wheelR"):
        m = trimesh.load(folder / f"{wname}.stl", force="mesh")
        m.apply_scale(1e3)
        wheels_mm[wname] = m
        wheel_s[wname] = _stl_solid(m)
        c_m = wjson.get(wname) or (0.5 * (m.bounds[0] + m.bounds[1]) * 1e-3).tolist()
        r_m = 0.5 * float(m.bounds[1][2] - m.bounds[0][2]) * 1e-3
        wheel_meta[wname] = {"center_m": list(map(float, c_m)), "radius_m": float(r_m)}

    (x0, y0, _), (x1, y1, z1) = domain
    z0 = min(float(m.bounds[0, 2]) for m in wheels_mm.values()) - ROAD_GAP_MM
    dom = ((x0, y0, z0), (x1, y1, z1))
    box = BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    cut = BRepAlgoAPI_Cut()
    args, tools = List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(box)
    for sh in [car_s, *wheel_s.values()]:
        tools.Append(sh)
    cut.SetArguments(args)
    cut.SetTools(tools)
    cut.SetFuzzyValue(1e-5)
    cut.Build()
    if not cut.IsDone():
        raise GeometryError("OpenCASCADE air-volume Boolean cut failed")

    fluid = cut.Shape()
    sols = []
    ex = TopExp_Explorer(fluid, TopAbs_SOLID)
    while ex.More():
        sols.append(TopoDS.Solid(ex.Current()))
        ex.Next()
    dropped = 0.0
    if len(sols) > 1:
        vols = [_volume(x) for x in sols]
        k = int(np.argmax(vols))
        dropped = float(sum(vols) - vols[k])
        fluid = sols[k]

    v_box = (x1 - x0) * (y1 - y0) * (z1 - z0)
    removed = v_box - _volume(fluid) - dropped
    expect = 0.5 * abs(body.volume) + sum(abs(m.volume) for m in wheels_mm.values())
    labels = _label_faces(fluid, cut, wheel_s, dom)
    counts: dict[str, int] = {}
    for n in labels.values():
        counts[n] = counts.get(n, 0) + 1
    nf = 0
    ex = TopExp_Explorer(fluid, TopAbs_FACE)
    while ex.More():
        nf += 1
        ex.Next()

    required = ("inlet", "outlet", "symmetry", "side", "top", "ground", "wheelF", "wheelR")
    ok = bool(abs(removed / max(expect, 1e-9) - 1.0) < 0.01 and dev["max"] < 0.5 and all(counts.get(n) for n in required))
    rep = {
        "step": str(out),
        "ok": ok,
        "removed_share": removed / max(expect, 1e-9),
        "faces_total": nf,
        "car_triangles": len(body_half.faces),
        "deviation_mm": dev,
        "named": counts,
        "ground_mm": z0,
        "wheels": wheel_meta,
        "secs": round(time.time() - t0, 2),
    }
    if ok:
        out.parent.mkdir(parents=True, exist_ok=True)
        _write_step(fluid, labels, out)
    return rep


def main():
    ap = argparse.ArgumentParser(description="Build named-face SimScale STEP air volume from make_car evo folder")
    ap.add_argument("folder", help="Path to make_car evo folder (body_full.stl, wheelF.stl, wheelR.stl, wheels.json)")
    ap.add_argument("--out", default=None, help="Output STEP path (default: <folder>/domain.step)")
    ap.add_argument("--faces", type=int, default=DEFAULT_CAR_FACES, help="Target car body triangle count")
    a = ap.parse_args()
    out = Path(a.out) if a.out else Path(a.folder) / "domain.step"
    rep = build_air_volume(Path(a.folder), out, faces=a.faces)
    print(json.dumps(rep, indent=2, default=float))
    sys.exit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
