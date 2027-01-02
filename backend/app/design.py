"""Convert component designs into mass properties and solver inputs."""

from functools import cache
from math import cos, pi, radians, sin

import numpy as np

from app.incidence_drag import incidence_note
from app.schemas import (
    BodyTubeDesign,
    CadPartDesign,
    CompiledStackConfig,
    CompiledStageConfig,
    DesignReport,
    EllipticalFinsConfig,
    LineDesign,
    MassComponentDesign,
    MaterialConfig,
    NoseConeConfig,
    ParachuteConfig,
    ParachuteDesign,
    ResolvedPose,
    RocketConfig,
    RocketDesign,
    SimulationConfig,
    SurfaceDesign,
    TailConfig,
    TrapezoidalFinsConfig,
)
from app.schemas.common import _inertia

NO_AIRFRAME = "외형 부품이 없는 설계는 계산할 수 없습니다. 동체나 노즈를 추가하세요."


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


def _combine_mass_properties(components: list[dict]) -> dict:
    mass = sum(component["mass_kg"] for component in components)
    center = sum(c["mass_kg"] * c["center_of_mass_m"] for c in components) / mass
    lateral = _lateral(
        sum(c["mass_kg"] * c["center_of_mass_lateral_m"][i] for c in components) / mass
        for i in (0, 1)
    )
    inertia = np.zeros(6)
    for component in components:
        x, y = (
            a - b
            for a, b in zip(component["center_of_mass_lateral_m"], lateral, strict=True)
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
    return {
        "mass_kg": float(mass),
        "center_of_mass_m": float(center),
        "center_of_mass_lateral_m": lateral,
        "inertia_kg_m2": inertia.tolist(),
    }


def _match_measured_assembly(
    components: list[dict],
    stages: list[list[int]],
    *,
    mass: float,
    center: float,
    inertia: np.ndarray,
) -> tuple[list[dict], bool]:
    """Share measured whole-rocket values among stages so separation keeps the total.

    Every component gains the same mass fraction and moves by the same distance along
    the axis. The rest of a measured inertia scales each stage about its own center.
    Returns one property set per stage and whether the measured inertia fits them.
    """
    whole = _combine_mass_properties(components)
    scale = mass / whole["mass_kg"]
    shift = center - whole["center_of_mass_m"]
    shared = []
    for indices in stages:
        part = _combine_mass_properties([components[i] for i in indices])
        shared.append(
            {
                "mass_kg": part["mass_kg"] * scale,
                "center_of_mass_m": part["center_of_mass_m"] + shift,
                "center_of_mass_lateral_m": part["center_of_mass_lateral_m"],
                "inertia_kg_m2": [value * scale for value in part["inertia_kg_m2"]],
            }
        )
    own = np.sum([part["inertia_kg_m2"] for part in shared], axis=0)
    missing = inertia - _combine_mass_properties(shared)["inertia_kg_m2"]
    if np.allclose(missing, 0, atol=1e-12 + 1e-9 * float(np.max(inertia[:3]))):
        return shared, True
    diagonal = (own[:3] + missing[:3]) / own[:3]
    fitted = []
    for part in shared:
        old = np.array(part["inertia_kg_m2"])
        tensor = np.concatenate(
            [old[:3] * diagonal, old[3:] + missing[3:] * part["mass_kg"] / mass]
        )
        try:
            fitted.append({**part, "inertia_kg_m2": list(_inertia(tuple(tensor)))})
        except ValueError:
            return shared, False
    return fitted, True


def _parachutes_for(parts: list) -> list[ParachuteConfig]:
    return [
        ParachuteConfig(
            **c.deployment.model_dump(exclude={"cd_s"}),
            cd_s=(
                c.deployment.cd_s
                if c.deployment.cd_s is not None
                else c.deployment.drag_coefficient * pi * c.deployment.radius**2
            ),
        )
        for c in parts
        if isinstance(c, ParachuteDesign)
    ]


def _separated_fallback_drag(
    parts: list,
    part_reports: list[dict],
    reference_radius: float,
    motor,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Estimate axial Cd0 for a separated stage outside the full-rocket moldline domain.

    Used when automatic_drag is enabled on the full stack, the separated stage
    has no explicit drag override, and the separated geometry has an open
    interstage forebody (no nose cone) or length/diameter below 5.
    """
    from app.aerodynamics import outer_tubes, skin_friction

    ref_area = pi * reference_radius**2
    reports = {c["id"]: c for c in part_reports}
    tubes = outer_tubes(parts)
    noses = [
        c
        for c in parts
        if isinstance(c, SurfaceDesign) and isinstance(c.surface, NoseConeConfig)
    ]
    tails = [
        c
        for c in parts
        if isinstance(c, SurfaceDesign) and isinstance(c.surface, TailConfig)
    ]
    fins = [
        c
        for c in parts
        if isinstance(c, SurfaceDesign)
        and isinstance(c.surface, (TrapezoidalFinsConfig, EllipticalFinsConfig))
    ]
    z_points = [z for p in part_reports for z, r in p["outline_z_radius_m"] if r > 0]
    body_len = max(0.05, (max(z_points) - min(z_points)) if len(z_points) >= 2 else 0.2)
    wetted_body = 0.0
    fore_radius = reference_radius
    base_radius = reference_radius
    body_pieces = sorted(
        [
            *(
                (c.position, c.position + c.length, c.outer_radius, c.outer_radius)
                for c in tubes
            ),
            *(
                (
                    c.surface.position - c.surface.length,
                    c.surface.position,
                    c.surface.bottom_radius,
                    c.surface.top_radius,
                )
                for c in tails
            ),
        ],
        key=lambda item: item[0],
    )
    if body_pieces:
        base_radius = body_pieces[0][2]
        fore_radius = body_pieces[-1][3]
    for start, end, low, high in body_pieces:
        wetted_body += pi * (low + high) * np.hypot(end - start, high - low)
    for nose in noses:
        outline = reports[nose.id]["outline_z_radius_m"]
        wetted_body += sum(
            pi * (r0 + r1) * np.hypot(z1 - z0, r1 - r0)
            for (z0, r0), (z1, r1) in zip(outline, outline[1:], strict=False)
        )
    wetted_fins = 0.0
    fin_frontal = 0.0
    for fin in fins:
        s = fin.surface
        if isinstance(s, EllipticalFinsConfig):
            plan = pi * s.root_chord * s.span / 4
        else:
            plan = (s.root_chord + s.tip_chord) * s.span / 2
        wetted_fins += 2 * s.n * plan
        fin_frontal += s.n * fin.thickness * s.span
    nozzle_r = min(base_radius, motor.nozzle_radius) if motor is not None else 0.0
    base_ratio = (base_radius / reference_radius) ** 2
    exposed = max(0.0, base_ratio - (nozzle_r / reference_radius) ** 2)
    off_curve: list[tuple[float, float]] = []
    on_curve: list[tuple[float, float]] = []
    for mach in (0.0, 0.3, 0.6, 0.85, 1.0, 1.2, 1.6, 2.2, 3.0):
        # Representative sea-level flight Reynolds scale for fallback table.
        re_body = max(1e4, max(mach, 0.1) * 340.0 * body_len / 1.5e-5)
        cf = skin_friction(re_body, body_len, 20e-6)
        skin_body = max(1e-3, cf * max(wetted_body, 0.1 * ref_area) / ref_area)
        skin_fin = cf * 1.15 * wetted_fins / ref_area
        stagnation = 1 + min(mach, 1.2) ** 2 / 4
        edge = 0.75 * (fin_frontal / ref_area) * stagnation
        if not noses:
            # Hoerner blunt axial cylinder forebody pressure drag.
            fore = 0.82 * (fore_radius / reference_radius) ** 2 * stagnation
        else:
            n_surf = noses[0].surface
            n_r = n_surf.base_radius or n_surf.rocket_radius
            fore = (
                0.82
                * (n_r**2 / (n_r**2 + n_surf.length**2))
                * (n_r / reference_radius) ** 2
            )
        base_off = (0.029 / np.sqrt(skin_body)) * base_ratio**1.5
        base_on = (0.029 / np.sqrt(skin_body)) * exposed**1.5
        fixed = skin_body * 1.05 + skin_fin + edge + fore
        off_curve.append((mach, float(round(fixed + base_off, 6))))
        on_curve.append((mach, float(round(fixed + base_on, 6))))
    return off_curve, on_curve


def _compile_sub_rocket(
    design: RocketDesign,
    parts: list,
    part_reports: list[dict],
    part_radii: list[float],
    *,
    sub_mass: dict,
    full_radius: float,
    motor,
    motor_position: float,
    tanks: list,
    power_off_override,
    power_on_override,
    stage_label: str,
    notes: list[str],
) -> tuple[RocketConfig, list]:
    sub_radius = max(part_radii)
    sub_auto_drag = None
    power_off = (
        power_off_override if power_off_override is not None else design.power_off_drag
    )
    power_on = (
        power_on_override if power_on_override is not None else design.power_on_drag
    )
    if (
        power_off_override is None
        and power_on_override is None
        and design.automatic_drag is not None
    ):
        from app.aerodynamics import compile_drag

        candidate = design.model_copy(
            update={
                "stages": [],
                "components": [c.model_copy(update={"stage_id": None}) for c in parts],
                "motor": motor,
                "motor_position": motor_position,
                "tanks": tanks,
            }
        )
        try:
            sub_auto_drag, _ = compile_drag(candidate, part_reports, sub_radius)
        except ValueError:
            power_off, power_on = _separated_fallback_drag(
                parts, part_reports, sub_radius, motor
            )
            notes.append(
                f"{stage_label}: 분리 후 형상이 노즈콘 단독 몰드라인 조건 밖이어서 "
                "무딘 전면·마찰·기저부 근사 항력 곡선을 사용합니다."
            )
    surfaces = [c.surface for c in parts if isinstance(c, SurfaceDesign)]
    rocket = RocketConfig(
        radius=sub_radius,
        mass=sub_mass["mass_kg"],
        center_of_mass_without_motor=sub_mass["center_of_mass_m"],
        center_of_mass_lateral_m=sub_mass["center_of_mass_lateral_m"],
        inertia=tuple(float(x) for x in sub_mass["inertia_kg_m2"]),
        power_off_drag=power_off,
        power_on_drag=power_on,
        automatic_drag=sub_auto_drag,
        su2_drag=None,
        angle_of_attack_drag=design.incidence_model,
        component_drag=(
            design.component_drag
            if abs(sub_radius - full_radius) <= 1e-7 * full_radius
            else []
        ),
        motor_position=motor_position,
        rail_buttons=None,
        parachutes=_parachutes_for(parts),
    )
    return rocket, surfaces


def storable_config(design: RocketDesign) -> SimulationConfig:
    """Check a design for storage, which accepts one without an airframe yet.

    A stand-in tube lets the other inputs pass the same checks as a flight.
    """
    if design.has_airframe:
        return compile_design(design)[0]
    tube = BodyTubeDesign(
        id="stand-in",
        material="stand-in",
        position=0,
        length=1,
        outer_radius=0.05,
        thickness=0.001,
    )
    config, _ = compile_design(
        design.model_copy(
            update={
                "components": [*design.components, tube],
                "materials": {
                    **design.materials,
                    "stand-in": MaterialConfig(name="stand-in", density=1000),
                },
                # These describe an airframe that is not there.
                "automatic_drag": None,
                "su2_drag": None,
                "component_drag": [],
            }
        )
    )
    return config


def aft_end(design: RocketDesign) -> float:
    """Rear of the airframe, or the origin while there is none yet."""
    design, _ = resolve_joints(design)
    return min(
        (
            z
            for c in design.components
            if isinstance(c, (BodyTubeDesign, SurfaceDesign))
            for z, _ in _component_properties(c, design)[0]["outline_z_radius_m"]
        ),
        default=0.0,
    )


def _effective_mass(automatic: dict, design: RocketDesign):
    """Apply measured whole-rocket values to the summed component properties."""
    mass = automatic["mass_kg"]
    center = automatic["center_of_mass_m"]
    inertia = np.array(automatic["inertia_kg_m2"], dtype=float)
    if design.overrides.mass is not None:
        inertia *= design.overrides.mass / mass
        mass = design.overrides.mass
    if design.overrides.center_of_mass is not None:
        center = design.overrides.center_of_mass
    if design.overrides.inertia is not None:
        inertia = np.array((*design.overrides.inertia, 0, 0, 0)[:6])
    return mass, center, inertia


def _mass_sources(design: RocketDesign) -> dict:
    return {
        key: "measured" if getattr(design.overrides, key) is not None else "computed"
        for key in ("mass", "center_of_mass", "inertia")
    }


def parts_report(design: RocketDesign) -> dict:
    """Shape and mass of parts that do not form an airframe yet, such as one CAD file.

    There is no reference radius, so no drag, stability or flight input.
    """
    if not design.components:
        raise ValueError(NO_AIRFRAME)
    design, poses = resolve_joints(design)
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            components = [
                _component_properties(component, design)[0]
                for component in design.components
            ]
            automatic = _combine_mass_properties(components)
            mass, center, inertia = _effective_mass(automatic, design)
    except ArithmeticError as error:
        raise ValueError(
            "Design dimensions exceed the supported numerical range."
        ) from error
    report = {
        "scope": "airframe_without_motor",
        "coordinate_system": "tail_to_nose",
        "automatic": automatic,
        "effective": {
            "mass_kg": mass,
            "center_of_mass_m": center,
            "center_of_mass_lateral_m": automatic["center_of_mass_lateral_m"],
            "inertia_kg_m2": inertia.tolist(),
        },
        "sources": _mass_sources(design),
        "components": components,
        "joints": poses,
        "notes": [
            "There is no body tube or aerodynamic surface yet: only shape and mass are calculated."
        ],
    }
    return DesignReport.model_validate(report).model_dump(mode="json")


def compile_design(design: RocketDesign) -> tuple[SimulationConfig, dict]:
    """Compute airframe properties; motor and propellant are added by RocketPy."""
    if not design.has_airframe:
        raise ValueError(NO_AIRFRAME)
    design, poses = resolve_joints(design)
    components, radii = [], []
    drag_geometry = drag_report = su2_drag = None
    compiled_stages: list[CompiledStageConfig] = []
    upper_stacks: list[CompiledStackConfig] = []
    stage_reports: list[dict] = []
    stage_notes: list[str] = []
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            for component in design.components:
                properties, radius = _component_properties(component, design)
                components.append(properties)
                radii.append(radius)
            automatic = _combine_mass_properties(components)
            lateral = automatic["center_of_mass_lateral_m"]
            mass, center, inertia = _effective_mass(automatic, design)
            if design.automatic_drag is not None:
                from app.aerodynamics import compile_drag

                drag_geometry, drag_report = compile_drag(
                    design, components, max(radii)
                )
            if design.su2_drag is not None:
                from app.su2_drag import finished_table, su2_report

                drag_report = su2_report(design)
                su2_drag = finished_table(design)
            if design.stages:
                members = [
                    [
                        i
                        for i, c in enumerate(design.components)
                        if c.stage_id == stage.id
                    ]
                    for stage in design.stages
                ]
                stage_masses, inertia_fits = _match_measured_assembly(
                    components, members, mass=mass, center=center, inertia=inertia
                )
                if not inertia_fits:
                    stage_notes.append(
                        "The measured inertia is too small for stages this far apart; separated stages keep their computed inertia."
                    )
                for idx, stage in enumerate(design.stages):
                    indices = members[idx]
                    s_parts = [design.components[i] for i in indices]
                    s_props = [components[i] for i in indices]
                    s_radii = [radii[i] for i in indices]
                    s_mass = stage_masses[idx]
                    stage_reports.append(
                        {
                            "id": stage.id,
                            "name": stage.name,
                            "order": idx + 1,
                            "component_count": len(s_parts),
                            **s_mass,
                        }
                    )
                    s_motor = design.motor if idx == 0 else stage.motor
                    s_motor_pos = (
                        design.motor_position if idx == 0 else stage.motor_position
                    )
                    s_tanks = design.tanks if idx == 0 else stage.tanks
                    s_rocket, s_surfaces = _compile_sub_rocket(
                        design,
                        s_parts,
                        s_props,
                        s_radii,
                        sub_mass=s_mass,
                        full_radius=max(radii),
                        motor=s_motor,
                        motor_position=s_motor_pos,
                        tanks=s_tanks,
                        power_off_override=stage.power_off_drag,
                        power_on_override=stage.power_on_drag,
                        stage_label=stage.name,
                        notes=stage_notes,
                    )
                    compiled_stages.append(
                        CompiledStageConfig(
                            id=stage.id,
                            name=stage.name,
                            rocket=s_rocket,
                            surfaces=s_surfaces,
                            motor=None if idx == 0 else stage.motor,
                            tanks=[] if idx == 0 else stage.tanks,
                            separation=stage.separation,
                            ignition_delay_s=stage.ignition_delay_s,
                            max_ignition_tilt_deg=stage.max_ignition_tilt_deg,
                            parachute_indices=[
                                n
                                for n, c in enumerate(
                                    c
                                    for c in design.components
                                    if isinstance(c, ParachuteDesign)
                                )
                                if c.stage_id == stage.id
                            ],
                        )
                    )
                for k in range(1, len(design.stages) - 1):
                    active_ids = {s.id for s in design.stages[k:]}
                    indices = [
                        i
                        for i, c in enumerate(design.components)
                        if c.stage_id in active_ids
                    ]
                    k_stage = design.stages[k]
                    stack_rocket, stack_surfaces = _compile_sub_rocket(
                        design,
                        [design.components[i] for i in indices],
                        [components[i] for i in indices],
                        [radii[i] for i in indices],
                        sub_mass=_combine_mass_properties(stage_masses[k:]),
                        full_radius=max(radii),
                        motor=k_stage.motor,
                        motor_position=k_stage.motor_position,
                        tanks=k_stage.tanks,
                        power_off_override=k_stage.power_off_drag,
                        power_on_override=k_stage.power_on_drag,
                        stage_label=f"{k_stage.name} 이상 결합체",
                        notes=stage_notes,
                    )
                    upper_stacks.append(
                        CompiledStackConfig(
                            from_stage_index=k,
                            rocket=stack_rocket,
                            surfaces=stack_surfaces,
                        )
                    )
            config = SimulationConfig(
                environment=design.environment,
                flight=design.flight,
                motor=design.motor,
                tanks=design.tanks,
                stages=compiled_stages,
                upper_stacks=upper_stacks,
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
                    su2_drag=su2_drag,
                    angle_of_attack_drag=design.incidence_model,
                    component_drag=design.component_drag,
                    motor_position=design.motor_position,
                    rail_buttons=design.rail_buttons,
                    parachutes=_parachutes_for(design.components),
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
        "sources": _mass_sources(design),
        "components": components,
        "stages": stage_reports,
        "joints": poses,
        "fitted_factors": list(config.fitted_factors),
        "aerodynamics": drag_report,
        "notes": [
            *stage_notes,
            *(
                [
                    "Measured whole-rocket values are shared among the stages in proportion to their computed mass. Enter measured component masses for a known split."
                ]
                if design.stages
                and any(
                    getattr(design.overrides, key) is not None
                    for key in ("mass", "center_of_mass", "inertia")
                )
                else []
            ),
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
