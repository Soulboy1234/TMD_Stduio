"""Generate independent numeric fixtures using local Orekit 12.2.1 / Hipparchus 3.1 jars.

Manual provenance utility, never invoked by pytest. Requires JPype1 in a separate
environment, --jars and --jvm. Does not download, use atmospheric kernels or EOP.
"""

import argparse
import importlib
import json
from hashlib import file_digest
from math import cos, radians, sin, sqrt
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jars", type=Path, required=True)
    parser.add_argument("--jvm", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jp = importlib.import_module("jpype")
    jars = sorted(args.jars.glob("*.jar"))
    jp.startJVM(args.jvm, classpath=[str(path) for path in jars], convertStrings=True)
    cls = jp.JClass
    vector = cls("org.hipparchus.geometry.euclidean.threed.Vector3D")
    frame = cls("org.orekit.frames.FramesFactory").getGCRF()
    date = cls("org.orekit.time.AbsoluteDate").J2000_EPOCH
    mu, radius, j2 = 3.986004418e14, 6378137.0, 1.082629821313e-3
    a = radius + 400000
    speed = sqrt(mu / a)
    initial = [a, 0.0, 0.0, 0.0, speed * cos(radians(51.6)), speed * sin(radians(51.6))]
    position, velocity = vector(*initial[:3]), vector(*initial[3:])
    pv = cls("org.orekit.utils.PVCoordinates")(position, velocity)
    orbit = cls("org.orekit.orbits.CartesianOrbit")(pv, frame, date, mu)
    cases = {}
    for name, use_j2, use_drag in (
        ("two_body", False, False),
        ("j2", True, False),
        ("constant_drag", True, True),
    ):
        integrator = cls("org.hipparchus.ode.nonstiff.DormandPrince853Integrator")(
            0.001,
            60.0,
            jp.JArray(jp.JDouble)([1e-5] * 3 + [1e-8] * 3 + [1e-9]),
            jp.JArray(jp.JDouble)([1e-12] * 7),
        )
        propagator = cls("org.orekit.propagation.numerical.NumericalPropagator")(integrator)
        propagator.setOrbitType(cls("org.orekit.orbits.OrbitType").CARTESIAN)
        propagator.setInitialState(cls("org.orekit.propagation.SpacecraftState")(orbit, 500.0))
        if use_j2:
            propagator.addForceModel(
                cls("org.orekit.forces.gravity.J2OnlyPerturbation")(mu, radius, j2, frame)
            )
        if use_drag:

            class Atmosphere:
                def getFrame(self) -> Any:
                    return frame

                def getDensity(self, *unused: Any) -> float:
                    return 4e-12

                def getVelocity(self, *unused: Any) -> Any:
                    return vector.ZERO

            air = jp.JProxy("org.orekit.models.earth.atmosphere.Atmosphere", inst=Atmosphere())
            spacecraft = cls("org.orekit.forces.drag.IsotropicDrag")(10.0, 2.2)
            propagator.addForceModel(cls("org.orekit.forces.drag.DragForce")(air, spacecraft))
        # One propagation, then query its bounded ephemeris without restarting the solver.
        generator = propagator.getEphemerisGenerator()
        propagator.propagate(date.shiftedBy(86400.0))
        ephemeris = generator.getGeneratedEphemeris()
        samples = []
        for seconds in range(0, 86401, 600):
            state = ephemeris.propagate(date.shiftedBy(float(seconds))).getPVCoordinates(frame)
            samples.append(
                [
                    seconds,
                    *list(state.getPosition().toArray()),
                    *list(state.getVelocity().toArray()),
                ]
            )
        cases[name] = samples
    hashes = {}
    for path in jars:
        with path.open("rb") as stream:
            hashes[path.name] = file_digest(stream, "sha256").hexdigest()
    result = {
        "source": "Orekit 12.2.1 / Hipparchus 3.1; Apache-2.0; Maven Central binary jars",
        "purpose": "independent numerical reference, not satellite observations",
        "epoch_utc": "2000-01-01T11:58:55.816Z",
        "epoch_definition": "AbsoluteDate.J2000_EPOCH (TT)",
        "frame": "GCRF (GCRS axes); J2 symmetry axis frozen to inertial z; no EOP or corotation",
        "mu_m3_s2": mu,
        "radius_m": radius,
        "j2": j2,
        "density_kg_m3": 4e-12,
        "mass_kg": 500,
        "area_m2": 10,
        "cd": 2.2,
        "initial_gcrs_si": initial,
        "integrator": {
            "name": "DormandPrince853",
            "max_step_s": 60,
            "rtol": 1e-12,
            "position_atol_m": 1e-5,
            "velocity_atol_m_s": 1e-8,
        },
        "java_version": cls("java.lang.System").getProperty("java.version"),
        "jpype_version": jp.__version__,
        "jar_sha256": hashes,
        "samples": cases,
    }
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
