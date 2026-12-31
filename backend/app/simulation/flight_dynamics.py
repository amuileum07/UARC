"""RocketPy flight with the propellant's center-of-mass offset on the correct side."""

from importlib.metadata import version
from typing import override

from rocketpy import Flight
from rocketpy.mathutils.vector_matrix import Matrix, Vector


class CenteredFlight(Flight):
    """RocketPy 1.13 ``Flight`` whose standard equations turn about the real center of mass.

    ``u_dot_generalized`` needs the center of mass and the nozzle measured from the
    center of dry mass (CDM), but ``com_to_cdm_function`` and ``nozzle_to_cdm`` point
    the other way. Forces then turn a fueled rocket about a point mirrored across the
    CDM. Only its last step, the acceleration of the CDM, expects the stored direction.
    """

    def __init__(self, **kwargs):
        if version("rocketpy") != "1.13.0":
            raise RuntimeError(
                "Flight equations are verified only with RocketPy 1.13.0."
            )
        super().__init__(**kwargs)

    @override
    def u_dot_generalized(self, t, u, post_processing=False):
        rocket = self.rocket
        stored, nozzle = rocket.com_to_cdm_function, rocket.nozzle_to_cdm
        center = getattr(rocket, "uarc_center_from_cdm", None)
        if center is None:
            center = rocket.uarc_center_from_cdm = -stored
        rocket.com_to_cdm_function, rocket.nozzle_to_cdm = center, -nozzle
        try:
            u_dot = super().u_dot_generalized(t, u, post_processing)
        finally:
            rocket.com_to_cdm_function, rocket.nozzle_to_cdm = stored, nozzle
        offset = Vector([0, 0, 2 * center.get_value_opt(t)])
        shift = Matrix.transformation(u[6:10]) @ (offset ^ Vector(u_dot[10:13]))
        for i in range(3):
            u_dot[3 + i] += shift[i]
        if post_processing:
            self._Flight__post_processed_variables[-1][1:4] = u_dot[3:6]
        return u_dot
