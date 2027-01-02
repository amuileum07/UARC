"""Independent preliminary Cd0 models; equations and limits: docs/AERODYNAMICS.md.

Gregorek TR-11 body/streamlined-fin form and base drag, with NACA-793
fully turbulent smooth/rough flat-plate friction. No external simulator code.
Reference coefficients use the full body cross-section at zero incidence.
The optional compressible model adds a restricted conical/fin pressure estimate.
"""

from dataclasses import dataclass
from math import (
    atan,
    degrees,
    hypot,
    isclose,
    isfinite,
    log10,
    pi,
    radians,
    sin,
    sqrt,
    tan,
)

from app.incidence_drag import axial_drag_factor, incidence_note
from app.schemas.aerodynamics import (
    DETAILED_MODELS,
    DragFin,
    DragGeometry,
    DragReport,
    DragSurface,
    TransonicGeometry,
)
from app.schemas.design import BodyTubeDesign, RocketDesign, SurfaceDesign
from app.schemas.rocket import (
    EllipticalFinsConfig,
    NoseConeConfig,
    TailConfig,
    TrapezoidalFinsConfig,
)

MAX_MACH = 0.7
# Engineering limit for treating a conical boattail as attached, not a separation model.
ATTACHED_BOATTAIL_RAD = radians(10)


# Blunt-edge pressure Cd on the fin frontal area (thickness x span). TR-11 Fig. 39
# and the accompanying text give 0.0563, 0.0313 and 0.0090 on the planform area for
# square, rounded and streamlined sections at thickness/chord 0.0625.
FIN_EDGE_CD = {
    "square": (0.0563 - 0.0090) / 0.0625,
    "rounded": (0.0313 - 0.0090) / 0.0625,
}
# Hoerner p. 5-8, quoted by Niskanen (2013): circular pin on a wall, and a protrusion at least twice as long
# as it is high, both on the frontal area.
GUIDE_CD = {"rail_button": 0.80, "launch_lug": 0.74}
# Mass-produced aircraft paint, Hoerner p. 5-3. The same table lists 5 um for the
# best sprayed paint and 200 um for paint sprayed incorrectly.
DEFAULT_ROUGHNESS_M = 20e-6


def skin_friction(reynolds: float, length: float, roughness: float) -> float:
    """Plate-average turbulent Cf. Re<1e4 uses a finite low-speed floor."""
    smooth = 0.455 / log10(max(reynolds, 1e4)) ** 2.58
    rough = (1.89 + 1.62 * log10(length / roughness)) ** -2.5 if roughness else 0
    # An envelope between smooth and fully rough limits, not a transition solver.
    return max(smooth, rough)


@dataclass(frozen=True)
class DragValues:
    skin_friction: float
    form: float
    base_off: float
    base_on: float
    nose_pressure: float = 0.0
    fin_pressure: float = 0.0
    interference: float = 0.0
    launch_guide: float = 0.0
    boattail_pressure: float = 0.0

    @property
    def total_off(self):
        return self._without_base + self.base_off

    @property
    def total_on(self):
        return self._without_base + self.base_on

    @property
    def _without_base(self):
        return (
            self.skin_friction
            + self.form
            + self.nose_pressure
            + self.fin_pressure
            + self.interference
            + self.launch_guide
            + self.boattail_pressure
        )


def mach_limit(model: str) -> float:
    return {"compressible_v1": 3.0, "transonic_v1": 1.2}.get(model, MAX_MACH)


def drag_coefficients(
    geometry: DragGeometry, mach: float, reynolds: float
) -> DragValues:
    """Re is based on body DIAMETER, matching RocketPy's seven-input drag API."""
    high_speed = geometry.model == "compressible_v1"
    transonic = geometry.model == "transonic_v1"
    limit = mach_limit(geometry.model)
    if not isfinite(mach) or not 0 <= mach <= limit:
        raise ValueError(
            f"Automatic Cd0 ({geometry.model}) supports Mach 0–{limit}; received {mach:.4g}. "
            "Use a measured/imported drag curve for faster flight."
        )
    if not isfinite(reynolds) or reynolds < 0:
        raise ValueError("Drag Reynolds number must be finite and non-negative.")
    diameter = 2 * geometry.reference_radius_m
    reference_area = pi * geometry.reference_radius_m**2
    friction = form = forebody = body_skin = body_skin_at_one = 0.0
    edges = interference = 0.0
    # Stagnation / dynamic pressure of isentropic flow. Blunt faces follow it.
    stagnation = 1 + mach**2 / 4 + mach**4 / 40
    for surface in geometry.surfaces:
        local_re = reynolds * surface.length_m / diameter
        cf = (
            _compressible_friction(
                local_re, surface.length_m, surface.roughness_m, mach
            )
            if high_speed or transonic
            else skin_friction(local_re, surface.length_m, surface.roughness_m)
        )
        skin = cf * surface.wetted_area_m2 / reference_area
        friction += skin
        form += skin * (surface.form_factor - 1)
        if surface.kind == "fin":
            edge = surface.edge_cd * stagnation
            edges += edge
            interference += (skin * surface.form_factor + edge) * surface.covered_ratio
        if surface.kind == "body":
            forebody += skin * surface.form_factor
            body_skin += skin
            if high_speed:
                body_skin_at_one += (
                    _compressible_friction(
                        local_re / mach if mach else 0.0,
                        surface.length_m,
                        surface.roughness_m,
                        1.0,
                    )
                    * surface.wetted_area_m2
                    / reference_area
                )
    base_ratio = (geometry.base_radius_m or geometry.reference_radius_m) ** 2
    base_ratio /= geometry.reference_radius_m**2
    exposed = base_ratio - (geometry.nozzle_radius_m / geometry.reference_radius_m) ** 2
    if high_speed:
        from app.compressible_drag import pressure_drag

        nose, fins, base = pressure_drag(geometry, mach, body_skin, body_skin_at_one)
        return DragValues(friction, form, base, base * exposed**1.5, nose, fins)
    # TR-11 Eq. 2, with Eq. 3's equivalent exposed base diameter during thrust.
    # A boattail scales the same relation by (base diameter / reference)³.
    base = 0.029 / sqrt(forebody)
    if transonic:
        from app.transonic_drag import pressure_terms

        nose, wave, boattail, base_off = pressure_terms(
            geometry, mach, base * base_ratio**1.5
        )
        return DragValues(
            friction,
            form + geometry.shoulder_cd,
            base_off,
            base_off * (exposed / base_ratio) ** 1.5,
            nose,
            edges + wave,
            interference,
            geometry.launch_guide_cd * stagnation,
            boattail,
        )
    return DragValues(
        friction,
        form + geometry.shoulder_cd,
        base * base_ratio**1.5,
        base * exposed**1.5,
        fin_pressure=edges,
        interference=interference,
        launch_guide=geometry.launch_guide_cd * stagnation,
    )


def _compressible_friction(reynolds, length, roughness, mach):
    # Recovery-wall smooth and rough correlations, Barrowman Eqs. 4-12/13.
    # The recovery-wall relation supplies a continuous low-Mach extension.
    smooth = skin_friction(reynolds, length, 0) / (1 + 0.15 * mach**2) ** 0.58
    rough = (
        (1.89 + 1.62 * log10(length / roughness)) ** -2.5 / (1 + 0.18 * mach**2)
        if roughness
        else 0.0
    )
    return max(smooth, rough)


@dataclass(frozen=True)
class DragFunction:
    geometry: DragGeometry
    powered: bool
    correct_incidence: bool = True

    def __call__(self, alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
        values = drag_coefficients(self.geometry, mach, reynolds)
        cd0 = values.total_on if self.powered else values.total_off
        return cd0 * axial_drag_factor(alpha, beta) if self.correct_incidence else cd0


def outer_tubes(components) -> list[BodyTubeDesign]:
    """Body tubes that air flows over. Motor mounts, couplers and rings are inside."""
    tubes = [c for c in components if isinstance(c, BodyTubeDesign)]
    spans = [(c.position, c.position + c.length, c.outer_radius) for c in tubes]
    spans += [
        (s.position - s.length, s.position, min(s.top_radius, s.bottom_radius))
        for s in (c.surface for c in components if isinstance(c, SurfaceDesign))
        if isinstance(s, TailConfig)
    ]

    def hidden(tube: BodyTubeDesign) -> bool:
        reached, end = tube.position, tube.position + tube.length
        for low, high, radius in sorted(spans):
            if radius > tube.outer_radius * (1 + 1e-6) and low <= reached + 1e-7:
                reached = max(reached, high)
        return reached >= end - 1e-7

    return [tube for tube in tubes if not hidden(tube)]


def compile_drag(design: RocketDesign, components: list[dict], radius: float):
    """Validate the supported outer mold line and derive immutable solver geometry."""
    high_speed = design.automatic_drag.model == "compressible_v1"
    transonic = design.automatic_drag.model == "transonic_v1"
    detailed = design.automatic_drag.model in DETAILED_MODELS
    tubes = sorted(outer_tubes(design.components), key=lambda c: c.position)
    noses = [
        c
        for c in design.components
        if isinstance(c, SurfaceDesign) and isinstance(c.surface, NoseConeConfig)
    ]
    fins = [
        c
        for c in design.components
        if isinstance(c, SurfaceDesign)
        and isinstance(c.surface, (TrapezoidalFinsConfig, EllipticalFinsConfig))
    ]
    tails = [
        c
        for c in design.components
        if isinstance(c, SurfaceDesign) and isinstance(c.surface, TailConfig)
    ]
    if not tubes or len(noses) != 1:
        raise ValueError(
            "Automatic Cd0 requires contiguous tubes, one pointed nose, "
            "and optional uncanted fins."
        )
    # Aft-to-fore outer mold line: (component, start, end, aft and fore radius).
    chain = sorted(
        [
            *(
                (c, c.position, c.position + c.length, c.outer_radius, c.outer_radius)
                for c in tubes
            ),
            *(
                (
                    c,
                    c.surface.position - c.surface.length,
                    c.surface.position,
                    c.surface.bottom_radius,
                    c.surface.top_radius,
                )
                for c in tails
            ),
        ],
        key=lambda piece: piece[1],
    )
    reference = max(max(piece[3:]) for piece in chain)
    if not isclose(radius, reference, rel_tol=1e-7):
        raise ValueError(
            "Automatic Cd0 requires the reference radius to match the body."
        )
    aft, front, body_radius = chain[0][1], chain[0][1], chain[0][3]
    for _, start, end, low, high in chain:
        if not isclose(low, body_radius, rel_tol=1e-7) or not isclose(
            start, front, abs_tol=1e-7
        ):
            raise ValueError(
                "Automatic Cd0 does not support body gaps, overlaps or steps."
            )
        front, body_radius = end, high
    if high_speed and (tails or not isclose(chain[0][3], reference, rel_tol=1e-7)):
        raise ValueError(
            "Mach 0–3 automatic Cd0 requires a constant body diameter. "
            "Use the subsonic model or a measured curve for transitions and boattails."
        )
    base_radius, shoulder_cd = _diameter_changes(chain, reference)
    nose = noses[0]
    shape = nose.surface
    reports = {c["id"]: c for c in components}
    nose_length = reports[nose.id]["effective_length_m"]
    if high_speed and (
        shape.kind != "conical"
        or not 3 - 1e-9 <= nose_length / (2 * body_radius) <= 10 + 1e-9
        or not isclose(shape.rocket_radius, body_radius, rel_tol=1e-7)
    ):
        raise ValueError(
            "Mach 0–3 automatic Cd0 requires a conical nose with length/diameter 3–10. "
            "Keep the current shape with a manual curve or the subsonic model."
        )
    if (
        shape.bluffness not in (None, 0)
        or nose_length / (2 * body_radius) < 2
        or not isclose(
            shape.base_radius or shape.rocket_radius, body_radius, rel_tol=1e-7
        )
        or not isclose(shape.position - nose_length, front, abs_tol=1e-7)
    ):
        raise ValueError(
            "Automatic Cd0 needs a sharp, flush nose with length/diameter ≥ 2."
        )
    total_length = front - aft + nose_length
    fineness = total_length / (2 * reference)
    if fineness < 5:
        raise ValueError("Automatic Cd0 requires overall length/diameter ≥ 5.")
    body_factor = 1 + 60 / fineness**3 + 0.0025 * (front - aft) / (2 * reference)
    if high_speed:
        body_factor = 1 + 1 / (2 * fineness)
    fin_geometry = []
    fin_wave = 0.0
    if transonic:
        from app.transonic_drag import boattail_wave_cd, fin_wave_cd, nose_wave_cd

        nose_wave = nose_wave_cd(
            shape.kind,
            reports[nose.id]["outline_z_radius_m"],
            nose_length,
            body_radius,
            reference,
        )
    patches, notes = [], []

    def add(component, kind, length, area, factor, **terms):
        finish = component.surface_finish
        roughness = 0.0
        if finish is None and detailed:
            roughness = min(DEFAULT_ROUGHNESS_M, length / 200)
            notes.append(
                f"{component.id}: no measured ks; production paint (20 um) assumed."
            )
        elif finish is None:
            notes.append(
                f"{component.id}: no measured ks; hydraulically smooth assumed."
            )
        elif finish.roughness_m and finish.roughness_type != "equivalent_sand_grain":
            raise ValueError(
                f"{component.id}: automatic Cd0 needs equivalent sand-grain ks; "
                "Ra/legacy roughness cannot be converted automatically."
            )
        else:
            roughness = finish.roughness_m
        patches.append(
            DragSurface(
                component_id=component.id,
                kind=kind,
                length_m=length,
                wetted_area_m2=area,
                form_factor=factor,
                roughness_m=roughness,
                **terms,
            )
        )

    for component, start, end, low, high in chain:
        wetted = pi * (low + high) * hypot(end - start, high - low)
        add(component, "body", total_length, wetted, body_factor)
    # Frustum strips integrate the same outer profile used for mass and rendering.
    profile = reports[nose.id]["outline_z_radius_m"]
    area = sum(
        pi * (r0 + r1) * hypot(z1 - z0, r1 - r0)
        for (z0, r0), (z1, r1) in zip(profile, profile[1:], strict=False)
    )
    add(nose, "body", total_length, area, body_factor)
    for fin in fins:
        surface = fin.surface
        if high_speed and fin.fin_section in ("airfoil", "rounded"):
            raise ValueError(
                f"{fin.id}: Mach 0–3 automatic Cd0 assumes sharp faceted fins, "
                f"not the {fin.fin_section} section."
            )
        if high_speed and fin.fin_section in (None, "square"):
            notes.append(
                f"{fin.id}: treated as a sharp double wedge; "
                "blunt fin edges add drag that is not included."
            )
        if high_speed:
            if not isinstance(surface, TrapezoidalFinsConfig) or surface.tip_chord <= 0:
                raise ValueError(
                    "Mach 0–3 automatic Cd0 needs trapezoidal fins with positive tip chord."
                )
            sweep = _sweep_length(surface)
            fin_geometry.append(
                DragFin(
                    count=surface.n,
                    root_chord_m=surface.root_chord,
                    tip_chord_m=surface.tip_chord,
                    span_m=surface.span,
                    thickness_m=fin.thickness,
                    midchord_sweep_deg=degrees(
                        atan(
                            (sweep + (surface.tip_chord - surface.root_chord) / 2)
                            / surface.span
                        )
                    ),
                )
            )
        outline = reports[fin.id]["outline_z_radius_m"]
        # The root chord needs one cylindrical stretch of its own mounting radius.
        mounts = [
            (start, end)
            for _, start, end, low, high in chain
            if isclose(low, surface.rocket_radius, rel_tol=1e-7)
            and isclose(high, surface.rocket_radius, rel_tol=1e-7)
        ]
        root_aft = surface.position - surface.root_chord
        for start, end in mounts:
            if start <= root_aft + 1e-7 < end:
                root_aft = end
        if (
            surface.cant_angle != 0
            or root_aft < surface.position - 1e-7
            or min(p[0] for p in outline) < aft - 1e-7
            or max(p[0] for p in outline) > front + 1e-7
            or fin.thickness / surface.root_chord > 0.1
        ):
            raise ValueError(
                f"{fin.id}: automatic Cd0 requires thin, uncanted fins on the tube."
            )
        if isinstance(surface, EllipticalFinsConfig):
            planform = pi * surface.root_chord * surface.span / 4
            chord = 8 * surface.root_chord / (3 * pi)
        else:
            planform = (surface.root_chord + surface.tip_chord) * surface.span / 2
            chord = (
                2
                / 3
                * (
                    surface.root_chord**2
                    + surface.root_chord * surface.tip_chord
                    + surface.tip_chord**2
                )
                / (surface.root_chord + surface.tip_chord)
            )
        if fin.thickness / chord > 0.1:
            raise ValueError(f"{fin.id}: fin thickness/MAC must be ≤ 0.1.")
        terms = {}
        if detailed:
            section = fin.fin_section or "square"
            if section == "beveled":
                section = "rounded"
                notes.append(
                    f"{fin.id}: mixed bevel edges use the rounded-edge estimate."
                )
            frontal = surface.n * fin.thickness * surface.span
            if transonic:
                # An ellipse is treated as its equal-area, unswept rectangle.
                tapered = isinstance(surface, TrapezoidalFinsConfig)
                root = surface.root_chord if tapered else planform / surface.span
                tip = surface.tip_chord if tapered else root
                fin_wave += fin_wave_cd(
                    surface.n,
                    root,
                    tip,
                    surface.span,
                    fin.thickness,
                    _sweep_length(surface) if tapered else 0.0,
                    reference,
                )
            terms = {
                "edge_cd": FIN_EDGE_CD.get(section, 0.0)
                * frontal
                / (pi * reference**2),
                "covered_ratio": surface.root_chord * surface.rocket_radius / planform,
            }
        add(
            fin,
            "fin",
            chord,
            2 * surface.n * planform,
            1.0 if high_speed else 1 + 2 * fin.thickness / chord,
            **terms,
        )
    nozzle_radius = 0.0
    if design.motor is not None:
        motor = design.motor
        sign = (
            1
            if motor.coordinate_system_orientation == "nozzle_to_combustion_chamber"
            else -1
        )
        if not isclose(
            design.motor_position + sign * motor.nozzle_position, aft, abs_tol=1e-7
        ):
            raise ValueError(
                "Automatic Cd0 currently requires a nozzle flush with the body base."
            )
        nozzle_radius = motor.nozzle_radius
    guide = design.automatic_drag.launch_guide
    guide_cd = 0.0
    if guide is not None:
        frontal = (
            guide.diameter_m * guide.height_m
            if guide.kind == "rail_button"
            else pi * guide.diameter_m**2 / 4
        )
        guide_cd = GUIDE_CD[guide.kind] * guide.count * frontal / (pi * reference**2)
    elif detailed:
        notes.append("Launch guides are not entered, so their drag is not included.")
    compressible = None
    if high_speed:
        from app.compressible_drag import prepare_compressible

        compressible = prepare_compressible(body_radius, nose_length, fin_geometry)
    waves = None
    if transonic:
        waves = TransonicGeometry(
            nose_wave_cd=nose_wave,
            fin_wave_cd=fin_wave,
            boattail_wave_cd=sum(
                boattail_wave_cd(angle, high, low, reference)
                for _, start, end, low, high in chain
                if 0
                < (angle := atan((high - low) / (end - start)))
                <= ATTACHED_BOATTAIL_RAD
            ),
        )
    geometry = DragGeometry(
        model=design.automatic_drag.model,
        reference_radius_m=reference,
        body_length_m=total_length,
        nozzle_radius_m=nozzle_radius,
        base_radius_m=(
            None if isclose(base_radius, reference, rel_tol=1e-7) else base_radius
        ),
        shoulder_cd=shoulder_cd,
        launch_guide_cd=guide_cd,
        surfaces=patches,
        compressible=compressible,
        transonic=waves,
    )
    if tails:
        notes.append(
            "Diameter changes: attached boattail flow up to 10° half-angle reduces the "
            "base area; steeper reductions count as separated base. Forward-facing "
            "shoulders add a Newtonian 2 sin² estimate. Neither is validated."
        )
    notes.append(incidence_note(design.incidence_model))
    return geometry, drag_report(geometry, notes, design.component_drag)


def _sweep_length(surface: TrapezoidalFinsConfig) -> float:
    if surface.sweep_length is not None:
        return surface.sweep_length
    if surface.sweep_angle is not None:
        return surface.span * tan(radians(surface.sweep_angle))
    return surface.root_chord - surface.tip_chord


def _diameter_changes(chain, reference):
    """Equivalent base radius and shoulder pressure Cd of an aft-to-fore chain."""
    base_area = pi * chain[0][3] ** 2
    shoulder = 0.0
    for _, start, end, low, high in chain:
        change = pi * abs(high**2 - low**2)
        angle = atan(abs(high - low) / (end - start))
        if high > low and angle > ATTACHED_BOATTAIL_RAD:
            base_area += change
        elif low > high:
            shoulder += 2 * sin(angle) ** 2 * change / (pi * reference**2)
    return min(sqrt(base_area / pi), reference), shoulder


def drag_report(
    geometry: DragGeometry, notes: list[str], increments=None
) -> DragReport:
    """A reproducible reference preview, not the launch-site weather or flight Re."""
    temperature, pressure = 288.15, 101325.0
    density = pressure / (287.05287 * temperature)
    viscosity = 1.458e-6 * temperature**1.5 / (temperature + 110.4)
    speed_of_sound = sqrt(1.4 * 287.05287 * temperature)
    samples = []
    high_speed = geometry.model == "compressible_v1"
    from app.component_drag import IncrementModel

    off = IncrementModel(increments or [], geometry.reference_radius_m, False)
    on = IncrementModel(increments or [], geometry.reference_radius_m, True)
    transonic = geometry.model == "transonic_v1"
    limit = mach_limit(geometry.model)
    mach_points = (0.1, 0.3, 0.5, 0.7)
    if high_speed:
        mach_points = (0.1, 0.3, 0.7, 0.9, 1.0, 1.1, 1.2, 1.5, 2.0, 2.5, 3.0)
    elif transonic:
        mach_points = (0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2)
    if increments:
        limit = min(limit, *(e.mach_delta_cd[-1][0] for e in increments))
        notes = [
            *notes,
            "Totals include component drag. The table stops at the shared Mach limit.",
        ]
    for mach in sorted({m for m in mach_points if m <= limit} | {limit}):
        reynolds = (
            density
            * speed_of_sound
            * mach
            * 2
            * geometry.reference_radius_m
            / viscosity
        )
        values = drag_coefficients(geometry, mach, reynolds)
        samples.append(
            dict(
                mach=mach,
                reynolds_diameter=reynolds,
                skin_friction=values.skin_friction,
                form=values.form,
                base_off=values.base_off,
                base_on=values.base_on,
                component_off=off.at(mach),
                component_on=on.at(mach),
                total_off=values.total_off + off.at(mach),
                total_on=values.total_on + on.at(mach),
                nose_pressure=values.nose_pressure,
                fin_pressure=values.fin_pressure,
                interference=values.interference,
                launch_guide=values.launch_guide,
                boattail_pressure=values.boattail_pressure,
            )
        )
    return DragReport(
        model=geometry.model,
        reference_area_m2=pi * geometry.reference_radius_m**2,
        reference_temperature_k=temperature,
        reference_pressure_pa=pressure,
        max_mach=limit,
        samples=samples,
        notes=[
            "Preliminary Cd0: Mach 0–3, conical nose and sharp symmetric double-wedge fins."
            if high_speed
            else "Preliminary Cd0: Mach ≤ 1.2, slender sharp-nosed axisymmetric body."
            if transonic
            else "Preliminary Cd0: Mach ≤ 0.7, slender sharp-nosed axisymmetric body.",
            "Fin edges, fin-body interference and entered launch guides are included. "
            "Fin fillets, other protuberances and separation are not modeled."
            if geometry.model in DETAILED_MODELS
            else "Finite-span/sweep pressure interactions, square edges, protuberances, "
            "and separation are not modeled.",
            "Transonic nose rise is calibrated to NACA RM L53K17 L_n/D=3 flight data; scaling to other fineness ratios is unvalidated."
            if high_speed
            else "Wave drag uses slender-body theory; the transonic rise follows NACA RM L53K17. "
            "Faster flight is rejected."
            if transonic
            else "No compressibility/wave-drag correction; transonic/supersonic flight is rejected.",
            "Powered base drag uses nozzle-area exclusion only; plume pressure/interactions are not resolved.",
            *(
                [
                    "NASA SP-3004 Table 9 checks cone pressure only (5°/7.5°, Mach 1.5–3); transonic total Cd0 and finite-fin pressure are not independently validated.",
                    "Double-wedge section is an aerodynamic assumption; mass/rendering keep the flat-plate approximation. Use measured fin mass overrides.",
                ]
                if high_speed
                else []
            ),
            "Fully turbulent boundary layer; Re_L < 1e4 is regularized, not validated.",
            "This table uses 288.15 K / 101325 Pa. Flight uses local weather and Reynolds number.",
            *notes,
        ],
    )
