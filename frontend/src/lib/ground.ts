import type { EnvironmentConfig, GroundStation } from "./types";

// Matches app.terrain and app.avionics.radio_link.
const EARTH_RADIUS_M = 6371008.8;
const DEGREE = Math.PI / 180;
/** Farther than this from the pad is likely a leftover of another launch site. */
export const FAR_M = 5000;

type Place = Pick<EnvironmentConfig, "latitude" | "longitude">;

/** Distance in m and bearing in degrees from north, seen from the launch point. */
export function groundPolar(pad: Place, station: Place) {
  const north = (station.latitude - pad.latitude) * DEGREE * EARTH_RADIUS_M;
  const turn = ((station.longitude - pad.longitude + 540) % 360) - 180;
  const east = turn * DEGREE * EARTH_RADIUS_M * Math.cos(pad.latitude * DEGREE);
  const bearing = (Math.atan2(east, north) / DEGREE + 360) % 360;
  return { distance: Math.hypot(east, north), bearing };
}

/** Coordinates of the station at a distance and bearing from the launch point. */
export function groundPlace(
  pad: Place,
  distance: number,
  bearing: number,
): Place {
  const north = distance * Math.cos(bearing * DEGREE);
  const east = distance * Math.sin(bearing * DEGREE);
  const across = EARTH_RADIUS_M * Math.cos(pad.latitude * DEGREE);
  const longitude = pad.longitude + (across > 1 ? east / across / DEGREE : 0);
  return {
    latitude: pad.latitude + north / EARTH_RADIUS_M / DEGREE,
    longitude: ((longitude + 540) % 360) - 180,
  };
}

/** A new station 100 m north of the pad. */
export function newGroundStation(pad: Place): GroundStation {
  return groundPlace(pad, 100, 0);
}
