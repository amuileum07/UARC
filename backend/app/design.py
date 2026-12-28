"""Convert component designs into mass properties and solver inputs."""

from functools import cache
from math import cos, pi, radians, sin

import numpy as np

from app.incidence_drag import incidence_note
from app.schemas import (
    BodyTubeDesign,
    CadPartDesign,
    DesignReport,
    EllipticalFinsConfig,
    LineDesign,
    MassComponentDesign,
    NoseConeConfig,
    ParachuteConfig,
    ParachuteDesign,
    ResolvedPose,
    RocketConfig,
    RocketDesign,
    SimulationConfig,
    SurfaceDesign,
    TrapezoidalFinsConfig,
)


@cache
def _quadrature():
    # Smooth axial shells use 128-point Gauss-Legendre integration. Split the
    # inner-wall cutoff; use adaptive integration if localized features are added.
    return np.polynomial.legendre.leggauss(128)


def _cylinder(mass, radius, length):
    transverse = mass * (3 * radius**2 + length**2) / 12
    return np.array([transverse, transverse, mass * radius**2 / 2, 0, 0, 0])


def _shell(profile, length, thickness, density, position, direction):
    breaks = [0.0, length]
    if min(profile(0), profile(length)) < thickness < max(profile(0), profile(length)):
        low, high = (0.0, length) if profile(0) < profile(length) else (length, 0.0)
        for _ in range(60):
            middle = (low + high) / 2
            if profile(middle) < thickness:
                low = middle
            else:
                high = middle
        breaks.insert(1, (low + high) / 2)
    nodes, weights = _quadrature()
    coordinates, masses, radial_moments = [], [], []
    for left, right in zip(breaks, breaks[1:], strict=False):
        local = (left + right) / 2 + nodes * (right - left) / 2
        integration_weights = weights * (right - left) / 2
        outer = np.array([float(profile(float(x))) for x in local])
        inner = np.maximum(outer - thickness, 0)
        area = pi * (outer**2 - inner**2)
        coordinates.append(position + direction * local)
        masses.append(density * area * integration_weights)
        radial_moments.append(
            density * pi * (outer**4 - inner**4) * integration_weights / 4
        )
    z, dm, radial = map(np.concatenate, (coordinates, masses, radial_moments))
    mass = float(np.sum(dm))
    if not np.isfinite(mass) or mass <= 0:
        raise ValueError("Component mass is outside the supported numerical range.")
    center = float(np.sum(z * dm) / mass)
    transverse = float(np.sum((z - center) ** 2 * dm + radial))
    axial = float(2 * np.sum(radial))
    return mass, center, np.array([transverse, transverse, axial, 0, 0, 0])


def _section_moments(stations):
    """Exact integrals of h, x h, x² h and h³ for a piecewise-linear section."""
    totals = np.zeros(4)
    nodes, weights = np.polynomial.legendre.leggauss(3)
    for (x0, h0), (x1, h1) in zip(stations, stations[1:], strict=False):
        x = (x0 + x1) / 2 + nodes * (x1 - x0) / 2
        h = (h0 + h1) / 2 + nodes * (h1 - h0) / 2
        totals += (x1 - x0) / 2 * np.array([h, x * h, x**2 * h, h**3]) @ weights
    return totals


def _profiled_fin(surface, sweep, thickness, profile):
    """Volume and second moments of one tapered fin; axes: span, chord (-z), normal."""
    area, first, second, cubic = _section_moments(profile.stations)
    nodes, weights = np.polynomial.legendre.leggauss(16)
    f, w = (nodes + 1) / 2, weights * surface.span / 2
    chord = surface.root_chord + (surface.tip_chord - surface.root_chord) * f
    root = 2 * thickness / (1 + profile.tip_ratio)
    t = root * (1 + (profile.tip_ratio - 1) * f)
    r, leading = surface.span * f, -sweep * f
    dv = w * chord * t
    volume = float(area * dv.sum())
    if volume <= 0:
        raise ValueError("Fin profile encloses no volume.")
    mean = [
        area * dv @ r,
        area * dv @ r**2,
        dv @ (area * leading - first * chord),
        dv @ (area * leading**2 - 2 * first * leading * chord + second * chord**2),
        cubic * dv @ t**2 / 12,
    ]
    return volume, *(float(v / volume) for v in mean)


def _fin_properties(surface, thickness, density, profile=None):
    if isinstance(surface, EllipticalFinsConfig):
        area = pi * surface.span * surface.root_chord / 4
        mean_r = 4 * surface.span / (3 * pi)
        mean_r2 = surface.span**2 / 4
        mean_z = -surface.root_chord / 2
        mean_z2 = 5 * surface.root_chord**2 / 16
        outline = [
            (
                surface.span * sin(theta),
                -surface.root_chord / 2 + surface.root_chord * cos(theta) / 2,
            )
            for theta in np.linspace(0, pi, 65)
        ]
    else:
        sweep = surface.sweep_length
        if sweep is None:
            sweep = (
                surface.span * np.tan(radians(surface.sweep_angle))
                if surface.sweep_angle is not None
                else surface.root_chord - surface.tip_chord
            )
        outline = [
            (0, 0),
            (0, -surface.root_chord),
            (surface.span, -sweep - surface.tip_chord),
            (surface.span, -sweep),
        ]
        points = np.array(outline)
        following = np.roll(points, -1, axis=0)
        cross = points[:, 0] * following[:, 1] - following[:, 0] * points[:, 1]
        area = float(np.sum(cross) / 2)
        means = np.sum((points + following) * cross[:, None], axis=0) / (6 * area)
        second = np.sum(
            (points**2 + points * following + following**2) * cross[:, None], axis=0
        ) / (12 * area)
        mean_r, mean_z = means
        mean_r2, mean_z2 = second
    volume, mean_n2 = area * thickness, thickness**2 / 12
    if profile is not None:
        volume, mean_r, mean_r2, mean_z, mean_z2, mean_n2 = _profiled_fin(
            surface, sweep, thickness, profile
        )
    mass = float(density * volume * surface.n)
    angle = radians(surface.cant_angle)
    c, s = cos(angle), sin(angle)
    radial2 = (
        surface.rocket_radius**2
        + 2 * surface.rocket_radius * mean_r
        + mean_r2
        + mean_z2 * s**2
        + mean_n2 * c**2
    )
    variance_z = max(0, mean_z2 - mean_z**2) * c**2 + mean_n2 * s**2
    transverse = mass * (radial2 / 2 + variance_z)
    # Equally spaced n>=3 fins cancel transverse CG offsets and products of inertia.
    inertia = np.array([transverse, transverse, mass * radial2, 0, 0, 0])
    center = float(surface.position + mean_z * c)
    profile = [
        [float(surface.position + z * c), float(surface.rocket_radius + r)]
        for r, z in outline
    ]
    return mass, center, inertia, profile, [[float(r), float(z)] for r, z in outline]


def _component_properties(component, design):
    # Runtime assembly stays in the engine; no native object leaves this function.
    from app.simulation.engine import build_surface

    radius = 0.0
    profile = []
    fin_outline = None
    effective_length = None
    cad_center = cad_volume = None
    lateral = getattr(component, "offset_m", (0, 0))
    if isinstance(component, MassComponentDesign):
        mass, center = component.mass, component.position
        inertia = (
            _cylinder(mass, component.radius, component.length)
            if component.inertia is None
            else np.array((*component.inertia, 0, 0, 0)[:6])
        )
        profile = [
            [center - component.length / 2, component.radius],
            [center + component.length / 2, component.radius],
        ]
    else:
        material = design.materials[component.material]
        density = material.density
        if isinstance(component, BodyTubeDesign):
            radius = component.outer_radius
            mass, center, inertia = _shell(
                lambda _: radius,
                component.length,
                component.thickness,
                density,
                component.position,
                1,
            )
            profile = [
                [component.position, radius],
                [component.position + component.length, radius],
            ]
        elif isinstance(component, CadPartDesign):
            from app.cad import solid_properties

            mass, center, inertia, profile, cad_center, cad_volume = solid_properties(
                component,
                [
                    design.materials[solid.material or component.material].density
                    for solid in (component.solid, *component.other_solids)
                ],
            )
            *lateral, center = center
        elif isinstance(component, ParachuteDesign):
            line_mass = component.line_mass
            if component.line_material is not None:
                line_mass = (
                    design.materials[component.line_material].density
                    * component.line_length
                )
            mass = (
                density
                * component.canopy_area
                * (component.thickness if material.density_type == "bulk" else 1)
                + line_mass
            )
            center = component.position
            # Packed canopy/lines are a uniform cylinder; supply measured mass
            # or a measured assembly inertia when packing geometry matters.
            inertia = _cylinder(mass, component.packed_radius, component.packed_length)
            profile = [
                [center - component.packed_length / 2, component.packed_radius],
                [center + component.packed_length / 2, component.packed_radius],
            ]
        elif isinstance(component, LineDesign):
            mass = density * component.line_length
            center = component.position
            inertia = _cylinder(mass, component.packed_radius, component.packed_length)
            profile = [
                [center - component.packed_length / 2, component.packed_radius],
                [center + component.packed_length / 2, component.packed_radius],
            ]
        else:
            surface = component.surface
            if isinstance(surface, (TrapezoidalFinsConfig, EllipticalFinsConfig)):
                radius = surface.rocket_radius
                mass, center, inertia, profile, fin_outline = _fin_properties(
                    surface, component.thickness, density, component.fin_profile
                )
            elif isinstance(surface, NoseConeConfig):
                native = build_surface(surface)
                radius = native.base_radius
                effective_length = native.length
                if surface.bluffness in (None, 0):

                    def outer(x):
                        return float(native.y_nosecone(x))
                else:
                    # Blunted tips use RocketPy's sampled outline; refine the
                    # native outline if tighter geometric mass accuracy is needed.
                    def outer(x):
                        return float(np.interp(x, *native.shape_vec))

                mass, center, inertia = _shell(
                    outer,
                    native.length,
                    component.thickness,
                    density,
                    surface.position,
                    -1,
                )
                profile = [
                    [float(surface.position - x), outer(x)]
                    for x in native.length * np.linspace(0, 1, 129) ** 2
                ]
            else:
                radius = max(surface.top_radius, surface.bottom_radius)

                def outer(x):
                    return (
                        surface.top_radius
                        + (surface.bottom_radius - surface.top_radius)
                        * x
                        / surface.length
                    )

                mass, center, inertia = _shell(
                    outer,
                    surface.length,
                    component.thickness,
                    density,
                    surface.position,
                    -1,
                )
                profile = [
                    [surface.position, surface.top_radius],
                    [surface.position - surface.length, surface.bottom_radius],
                ]
        if component.mass_override is not None:
            inertia *= component.mass_override / mass
            mass = component.mass_override
    if not np.isfinite([mass, center, *lateral, *inertia]).all() or mass <= 0:
        raise ValueError(f"Invalid mass properties for component {component.id}.")
    return {
        "id": component.id,
        "name": component.name,
        "mass_kg": float(mass),
        "mass_source": (
            "provided"
            if isinstance(component, MassComponentDesign)
            else "measured"
            if component.mass_override is not None
            else "computed"
        ),
        "center_of_mass_m": float(center),
        "center_of_mass_lateral_m": _lateral(lateral),
        "inertia_kg_m2": inertia.tolist(),
        "outline_z_radius_m": profile,
        "effective_length_m": effective_length,
        "fin_outline_m": fin_outline,
        "cad_centroid_m": cad_center,
        "cad_volume_m3": cad_volume,
    }, radius


def _lateral(value):
    # Symmetric groups leave round-off far below any manufacturing tolerance.
    return tuple(float(v) if abs(v) > 1e-12 else 0.0 for v in value)


def _with_position(component, position, **changes):
    if isinstance(component, SurfaceDesign):
        surface = component.surface.model_copy(update={"position": position})
        return component.model_copy(update={"surface": surface})
    return component.model_copy(update={"position": position, **changes})


def _position(component):
    return (
        component.surface.position
        if isinstance(component, SurfaceDesign)
        else component.position
    )


def _station(properties, anchor):
    zs = [z for z, _ in properties["outline_z_radius_m"]]
    if anchor == "center" or not zs:
        return properties["center_of_mass_m"]
    return min(zs) if anchor == "aft" else max(zs)


def resolve_joints(design: RocketDesign) -> tuple[RocketDesign, list[ResolvedPose]]:
    """Place joint-driven components, parents first. The result has no joints left."""
    if not design.joints:
        return design, []
    components = {c.id: c for c in design.components}
    pending = {j.component_id: j for j in design.joints}
    poses = []

    def place(joint):
        if joint.target_id in pending:
            place(pending[joint.target_id])
        if pending.pop(joint.component_id, None) is None:
            return
        part, target = components[joint.component_id], components[joint.target_id]
        changes, rotation = {}, None
        if hasattr(part, "offset_m"):
            angle = radians(joint.angle_deg)
            x, y = joint.offset_m
            base = getattr(target, "offset_m", (0, 0))
            changes["offset_m"] = _lateral(
                (
                    base[0] + x * cos(angle) - y * sin(angle),
                    base[1] + x * sin(angle) + y * cos(angle),
                )
            )
        if isinstance(part, CadPartDesign):
            # Z is the last fixed-axis rotation, so clocking simply adds to it.
            rx, ry, rz = part.rotation_deg
            rotation = changes["rotation_deg"] = (rx, ry, rz + joint.angle_deg)
        part = _with_position(part, _position(part), **changes)
        own, _ = _component_properties(part, design)
        base, _ = _component_properties(target, design)
        position = (
            _position(part)
            + _station(base, joint.target_anchor)
            + joint.gap_m
            - _station(own, joint.anchor)
        )
        components[part.id] = _with_position(part, float(position))
        poses.append(
            ResolvedPose(
                component_id=part.id,
                position_m=float(position),
                offset_m=changes.get("offset_m", (0, 0)),
                rotation_deg=rotation,
            )
        )

    for joint in design.joints:
        place(joint)
    resolved = design.model_copy(
        update={
            "components": [components[c.id] for c in design.components],
            "joints": [],
        }
    )
    return resolved, poses


def _calibration_notes(config: SimulationConfig) -> list[str]:
    fitted = config.calibration
    if fitted is None:
        return []
    drag, thrust = config.fitted_factors
    notes = [
        f"Flights multiply drag by {drag:.3f} and thrust by {thrust:.3f}, "
        f"fitted to {fitted.filename}. The tables here are not multiplied."
    ]
    if fitted.drag_method != config.drag_method:
        notes.append("The drag method changed after the fit: its factor is not used.")
    if fitted.thrust_key != config.thrust_key:
        notes.append("The motor thrust changed after the fit: its factor is not used.")
    return notes


def compile_design(design: RocketDesign) -> tuple[SimulationConfig, dict]:
    """Compute airframe properties; motor and propellant are added by RocketPy."""
    design, poses = resolve_joints(design)
    components, radii = [], []
    drag_geometry = drag_report = None
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            for component in design.components:
                properties, radius = _component_properties(component, design)
                components.append(properties)
                radii.append(radius)
            mass = sum(component["mass_kg"] for component in components)
            center = (
                sum(c["mass_kg"] * c["center_of_mass_m"] for c in components) / mass
            )
            lateral = _lateral(
                sum(c["mass_kg"] * c["center_of_mass_lateral_m"][i] for c in components)
                / mass
                for i in (0, 1)
            )
            inertia = np.zeros(6)
            for component in components:
                x, y = (
                    a - b
                    for a, b in zip(
                        component["center_of_mass_lateral_m"], lateral, strict=True
                    )
                )
                z = component["center_of_mass_m"] - center
                inertia += component["inertia_kg_m2"]
                inertia += component["mass_kg"] * np.array(
                    [
                        y * y + z * z,
                        x * x + z * z,
                        x * x + y * y,
                        -x * y,
                        -x * z,
                        -y * z,
                    ]
                )
            if not np.isfinite([mass, center, *lateral, *inertia]).all():
                raise ValueError(
                    "Assembly mass properties exceed the supported numerical range."
                )
            automatic = {
                "mass_kg": mass,
                "center_of_mass_m": center,
                "center_of_mass_lateral_m": lateral,
                "inertia_kg_m2": inertia.tolist(),
            }
            if design.overrides.mass is not None:
                inertia *= design.overrides.mass / mass
                mass = design.overrides.mass
            if design.overrides.center_of_mass is not None:
                center = design.overrides.center_of_mass
            if design.overrides.inertia is not None:
                inertia = np.array((*design.overrides.inertia, 0, 0, 0)[:6])
            if design.automatic_drag is not None:
                from app.aerodynamics import compile_drag

                drag_geometry, drag_report = compile_drag(
                    design, components, max(radii)
                )
            if design.su2_drag is not None:
                from app.su2_drag import su2_report

                drag_report = su2_report(design)
            config = SimulationConfig(
                environment=design.environment,
                flight=design.flight,
                motor=design.motor,
                tanks=design.tanks,
                calibration=design.calibration,
                surfaces=[
                    c.surface for c in design.components if isinstance(c, SurfaceDesign)
                ],
                rocket=RocketConfig(
                    radius=max(radii),
                    mass=mass,
                    center_of_mass_without_motor=center,
                    center_of_mass_lateral_m=lateral,
                    inertia=tuple(float(x) for x in inertia),
                    power_off_drag=design.power_off_drag,
                    power_on_drag=design.power_on_drag,
                    automatic_drag=drag_geometry,
                    su2_drag=design.su2_drag,
                    angle_of_attack_drag=design.incidence_model,
                    component_drag=design.component_drag,
                    motor_position=design.motor_position,
                    rail_buttons=design.rail_buttons,
                    parachutes=[
                        ParachuteConfig(
                            **c.deployment.model_dump(exclude={"cd_s"}),
                            cd_s=(
                                c.deployment.cd_s
                                if c.deployment.cd_s is not None
                                else c.deployment.drag_coefficient
                                * pi
                                * c.deployment.radius**2
                            ),
                        )
                        for c in design.components
                        if isinstance(c, ParachuteDesign)
                    ],
                ),
            )
    except ArithmeticError as error:
        raise ValueError(
            "Design dimensions exceed the supported numerical range."
        ) from error
    if drag_report is not None and design.step_airframe is not None:
        # Use precisely the same positioned RocketPy surfaces as the flight.
        # A CP preview does not require a motor, weather or a trajectory.
        from app.simulation.engine import build_rocket, build_surface

        rocket = build_rocket(
            None,
            config.rocket,
            surfaces=[(build_surface(s), s.position) for s in config.surfaces],
        )
        for sample in drag_report.samples:
            sample.cp_m = float(rocket.cp_position(sample.mach))
            sample.lift_slope_per_rad = float(rocket.total_lift_coeff_der(sample.mach))
    report = {
        "schema_version": 1,
        "scope": "airframe_without_motor",
        "coordinate_system": "tail_to_nose",
        "automatic": automatic,
        "effective": {
            "mass_kg": config.rocket.mass,
            "center_of_mass_m": config.rocket.center_of_mass_without_motor,
            "center_of_mass_lateral_m": config.rocket.center_of_mass_lateral_m,
            "inertia_kg_m2": list(config.rocket.inertia),
        },
        "sources": {
            key: "measured"
            if getattr(design.overrides, key) is not None
            else "computed"
            for key in ("mass", "center_of_mass", "inertia")
        },
        "components": components,
        "joints": poses,
        "fitted_factors": list(config.fitted_factors),
        "aerodynamics": drag_report,
        "notes": [
            *(
                [incidence_note(design.incidence_model)]
                if drag_report is None and design.incidence_model != "off"
                else []
            ),
            *(
                [
                    "Component drag increments are area-scaled and added to the selected base drag."
                ]
                if design.component_drag
                else []
            ),
            *_calibration_notes(config),
            *(
                [
                    "CAD solids contribute mass and inertia. Their enclosing profiles do not define aerodynamic surfaces or change the reference radius."
                ]
                if any(isinstance(c, CadPartDesign) for c in design.components)
                else []
            ),
            *(
                [
                    "Lateral CG offset adds thrust and aerodynamic moments. Propellant stays on the axis; its effect on the lateral CG during burn is not modeled."
                ]
                if any(lateral)
                else []
            ),
            "SU2 absolute Cd replaces other drag models for both thrust phases."
            if design.su2_drag is not None
            else f"Automatic Cd0 ({drag_geometry.model}) uses geometry and local Reynolds number."
            if drag_geometry is not None
            else "Drag curves are user inputs; geometry/material changes do not estimate drag.",
            "Parachute attachment_position is design metadata; attachment torque is not modeled.",
            "A CG override shifts the effective CG without reconstructing component masses.",
        ],
    }
    return config, DesignReport.model_validate(report).model_dump(mode="json")
