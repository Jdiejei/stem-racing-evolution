"""SimScale SDK simulation & Simmetrix mesh template for whole-car STEM Racing CFD.

Matches our OpenFOAM production setup:
  - Incompressible steady-state k-omega SST, air (SimScale default)
  - Inlet (20, 0, 0) m/s, outlet 0 Pa, symmetry y = 0, slip side/top
  - Moving road (20, 0, 0) m/s (rolling road)
  - Rotating wheelF & wheelR about +y at exact axle centre and omega = -U / r
  - Forces and moments on car + wheelF + wheelR
  - Simmetrix fluid mesher: automatic sizing (fineness 6) + car refinement box (1.5 mm)
    + AutomaticLayerOn + physics_based_meshing + small_feature_tolerance = 0.8 mm (proven whole-car setting)
"""
from __future__ import annotations

U_MPS = 20.0
SMALL_FEATURE_MM = 0.8  # whole-car proven setting (321c1c59: suppresses Boolean-seam slivers)
BOX_M = ((-0.01, 0.0, -0.001), (0.30, 0.05, 0.06))
NAMES = ("inlet", "outlet", "symmetry", "side", "top", "ground", "wheelF", "wheelR")


def vec(s, x: float, y: float, z: float, unit: str = "m"):
    return s.DimensionalVectorLength(value=s.DecimalVector(x=x, y=y, z=z), unit=unit)


def faces_by_name(s, api, project_id: str, geometry_id: str) -> dict:
    """Resolve SDL/TYSA_UNAME face groups; every unnamed face is part of 'car'."""
    g = s.GeometriesApi(api)
    out, named = {}, set()
    for n in NAMES:
        es = g.get_geometry_mappings(
            project_id, geometry_id, _class="face", attributes=["SDL/TYSA_UNAME"], values=[n], limit=1000, page=1
        ).embedded or []
        out[n] = [e.name for e in es]
        named |= set(out[n])
    allf, page = [], 1
    while True:
        es = g.get_geometry_mappings(project_id, geometry_id, _class="face", limit=1000, page=page).embedded or []
        allf += [e.name for e in es]
        if len(es) < 1000:
            break
        page += 1
    out["car"] = [f for f in allf if f not in named]
    vols = g.get_geometry_mappings(project_id, geometry_id, _class="region", limit=10, page=1).embedded or []
    out["volume"] = [v.name for v in vols]
    return out


def make_box(s, api, project_id: str) -> str:
    """Create one reusable car refinement box primitive per SimScale project."""
    (a, b, c), (d, e, f) = BOX_M
    return s.SimulationsApi(api).create_geometry_primitive(
        project_id,
        s.CartesianBox(name="car box", min=vec(s, a, b, c), max=vec(s, d, e, f)),
    ).geometry_primitive_id


def build_spec(s, f: dict, wheels: dict, iters: int = 1000, speed_mps: float = U_MPS):
    speed = lambda x, y, z: s.DimensionalVectorFunctionSpeed(
        value=s.ComponentVectorFunction(
            x=s.ConstantFunction(value=x), y=s.ConstantFunction(value=y), z=s.ConstantFunction(value=z)
        ),
        unit="m/s",
    )
    tr = lambda names: s.TopologicalReference(entities=list(names))
    bcs = [
        s.VelocityInletBC(name="inlet", velocity=s.FixedValueVBC(value=speed(speed_mps, 0, 0)), topological_reference=tr(f["inlet"])),
        s.PressureOutletBC(
            name="outlet",
            gauge_pressure=s.FixedValuePBC(value=s.DimensionalFunctionPressure(value=s.ConstantFunction(value=0), unit="Pa")),
            topological_reference=tr(f["outlet"]),
        ),
        s.SymmetryBC(name="symmetry", topological_reference=tr(f["symmetry"])),
        s.WallBC(name="side and top", velocity=s.SlipVBC(), topological_reference=tr(f["side"] + f["top"])),
        s.WallBC(
            name="road",
            velocity=s.MovingWallVBC(value=s.DimensionalVectorSpeed(value=s.DecimalVector(x=speed_mps, y=0, z=0), unit="m/s")),
            topological_reference=tr(f["ground"]),
        ),
        s.WallBC(name="car", velocity=s.NoSlipVBC(), topological_reference=tr(f["car"])),
    ]
    for w in ("wheelF", "wheelR"):
        wm = wheels[w]
        cx, cy, cz = wm["center_m"]
        omega = -float(speed_mps) / float(wm["radius_m"])
        bcs.append(
            s.WallBC(
                name=w,
                velocity=s.RotatingWallVBC(
                    rotation=s.AngularRotation(
                        rotation_center=vec(s, cx, cy, cz),
                        rotation_axis=vec(s, 0, 1, 0),
                        angular_velocity=s.DimensionalFunctionRotationSpeed(
                            value=s.ConstantFunction(value=omega), unit="rad/s"
                        ),
                    )
                ),
                topological_reference=tr(f[w]),
            )
        )
    return s.Incompressible(
        turbulence_model="KOMEGASST",
        model=s.FluidModel(),
        initial_conditions=s.FluidInitialConditions(),
        advanced_concepts=s.AdvancedConcepts(),
        materials=s.IncompressibleFluidMaterials(),
        numerics=s.FluidNumerics(
            relaxation_factor=s.RelaxationFactor(),
            pressure_reference_value=s.DimensionalPressure(value=0, unit="Pa"),
            residual_controls=s.ResidualControls(
                velocity=s.Tolerance(),
                pressure=s.Tolerance(),
                turbulent_kinetic_energy=s.Tolerance(),
                omega_dissipation_rate=s.Tolerance(),
            ),
            solvers=s.FluidSolvers(),
            schemes=s.Schemes(
                time_differentiation=s.TimeDifferentiationSchemes(),
                gradient=s.GradientSchemes(),
                divergence=s.DivergenceSchemes(),
                laplacian=s.LaplacianSchemes(),
                interpolation=s.InterpolationSchemes(),
                surface_normal_gradient=s.SurfaceNormalGradientSchemes(),
            ),
        ),
        boundary_conditions=bcs,
        simulation_control=s.FluidSimulationControl(
            end_time=s.DimensionalTime(value=iters, unit="s"),
            delta_t=s.DimensionalTime(value=1, unit="s"),
            write_control=s.TimeStepWriteControl(write_interval=iters),
            max_run_time=s.DimensionalTime(value=20000, unit="s"),
            decompose_algorithm=s.ScotchDecomposeAlgorithm(),
        ),
        result_control=s.FluidResultControls(
            forces_moments=[
                s.ForcesMomentsResultControl(
                    name="Forces and moments",
                    center_of_rotation=vec(s, 0, 0, 0),
                    write_control=s.TimeStepWriteControl(write_interval=1),
                    topological_reference=tr(f["car"] + f["wheelF"] + f["wheelR"]),
                )
            ]
        ),
    )


def set_air(s, api, project_id: str, sim_id: str, volume_entities: list[str]) -> None:
    m = s.MaterialsApi(api)
    groups = m.get_material_groups().embedded
    grp = next(g for g in groups if g.group_type == s.MaterialGroupType.SIMSCALE_DEFAULT)
    mats = m.get_materials(material_group_id=grp.material_group_id).embedded
    air = next(x for x in mats if x.name == "Air")
    data = m.get_material_data(material_group_id=grp.material_group_id, material_id=air.id)
    s.SimulationsApi(api).update_simulation_materials(
        project_id,
        sim_id,
        s.MaterialUpdateRequest(
            operations=[
                s.MaterialUpdateOperation(
                    path="/materials/fluids",
                    material_data=data,
                    reference=s.MaterialUpdateOperationReference(
                        material_group_id=grp.material_group_id, material_id=air.id
                    ),
                )
            ]
        ),
    )
    spec = s.SimulationsApi(api).get_simulation(project_id, sim_id)
    spec.model.materials.fluids[0].topological_reference = s.TopologicalReference(entities=volume_entities)
    s.SimulationsApi(api).update_simulation(project_id, sim_id, spec)


def create_case(
    s,
    api,
    project_id: str,
    geometry_id: str,
    name: str,
    box_id: str,
    wheels: dict,
    fineness: float = 6.0,
    box_mm: float = 1.5,
    iters: int = 1000,
    small_feature_mm: float = SMALL_FEATURE_MM,
) -> tuple[str, str]:
    """Create Simulation + Simmetrix MeshOperation for one imported whole-car air volume."""
    from simscale_domain import GeometryError

    f = faces_by_name(s, api, project_id, geometry_id)
    missing = [n for n in NAMES if not f[n]] + ([] if f["car"] else ["car"]) + ([] if f["volume"] else ["volume"])
    if missing:
        raise GeometryError(f"named faces missing after import: {missing}")

    s_api = s.SimulationsApi(api)
    spec = s.SimulationSpec(name=name, geometry_id=geometry_id, model=build_spec(s, f, wheels, iters=iters))
    sim_id = s_api.create_simulation(project_id, spec).simulation_id
    set_air(s, api, project_id, sim_id, f["volume"])

    mo = s.MeshOperationsApi(api).create_mesh_operation(
        project_id,
        s.MeshOperation(
            name=f"{name} mesh",
            geometry_id=geometry_id,
            model=s.SimmetrixMeshingFluid(
                sizing=s.AutomaticMeshSizingSimmetrix(fineness=fineness, curvature=s.AutomaticCurvature()),
                refinements=[
                    s.RegionRefinementWithLength(
                        name="car box",
                        refinement=s.InsideRegionRefinementWithLength(
                            length=s.DimensionalLength(value=box_mm, unit="mm")
                        ),
                        topological_reference=s.TopologicalReference(entities=[]),
                        geometry_primitive_uuids=[box_id],
                    )
                ],
                automatic_layer_settings=s.AutomaticLayerOn(),
                physics_based_meshing=True,
                advanced_simmetrix_settings=s.AdvancedSimmetrixFluidSettings(
                    small_feature_tolerance=s.DimensionalLength(value=small_feature_mm, unit="mm")
                ),
            ),
        ),
    )
    return sim_id, mo.mesh_operation_id
