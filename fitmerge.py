"""Experimental local-only merge for Garmin indoor cycling rides."""
import argparse
import json
from pathlib import Path

from fitcheck import activity, match, read_fit
from fitraw import decode, encode

U8, U16, U32, S32, ENUM = (1, 2), (2, 132), (4, 134), (4, 133), (1, 0)
ROUTE = {0: S32, 1: S32, 5: U32, 6: U16, 73: U32, 2: U16, 78: U32}
ROUTE_GEO_ONLY = {0: S32, 1: S32, 2: U16, 78: U32}


def field(spec, value):
    return (*spec, value)


def one(messages, number):
    items = [m for m in messages if m.definition.number == number]
    if len(items) != 1:
        raise ValueError(f'Expected exactly one FIT message {number}')
    return items[0]


def check_source(messages, manufacturer):
    identity = one(messages, 0)
    if identity.integer(0) != 4 or identity.integer(1) != manufacturer:
        raise ValueError('Unexpected FIT file type or manufacturer')


def route_values(record):
    values = {n: record.integer(n) for n in ROUTE}
    for legacy, enhanced in ((6, 73), (2, 78)):
        if values[enhanced] is None:
            values[enhanced] = values[legacy]
        if values[legacy] is None and values[enhanced] is not None and values[enhanced] < 65535:
            values[legacy] = values[enhanced]
    if values[0] is None or values[1] is None:
        values[0] = values[1] = None
    return values


def merge(edge_bytes, zwift_bytes, alignment):
    """Return a separate experimental FIT and a local provenance report."""
    if not alignment.get('candidate'):
        raise ValueError('Ambiguous activity alignment')
    offset = alignment['zwift_minus_garmin_seconds']
    if not isinstance(offset, int) or abs(offset) > 30:
        raise ValueError('Unexpected alignment offset')
    # Recompute alignment from the provided bytes; never trust a caller's flag.
    def parsed(data):
        rows = read_fit(data)
        return ([v for n,v in rows if n == 18][0],
                [v for n,v in rows if n == 20 and 253 in v])
    actual = match(parsed(edge_bytes), parsed(zwift_bytes))
    if not actual['candidate'] or actual['zwift_minus_garmin_seconds'] != offset:
        raise ValueError('Alignment does not match input files')
    header, edge = decode(edge_bytes)
    _, zwift = decode(zwift_bytes)
    check_source(edge, 1)
    check_source(zwift, 260)
    es, zs = one(edge, 18), one(zwift, 18)
    laps = [m for m in edge if m.definition.number == 19]
    if es.integer(5) != 2 or es.integer(6) != 6 or zs.integer(5) != 2 or zs.integer(6) != 58:
        raise ValueError('Only Garmin indoor and Zwift virtual rides are supported')
    if not laps or es.integer(26) not in (None, len(laps)):
        raise ValueError('Inconsistent Garmin lap count')
    et, zt = es.integer(8), zs.integer(8)
    garmin_distance = es.integer(9)
    zwift_distance, ascent, descent = (zs.integer(n) for n in (9, 22, 23))
    if not et or not zt or not zwift_distance or ascent is None or descent is None:
        raise ValueError('Missing source totals')
    use_garmin_distance = garmin_distance is not None and garmin_distance > zwift_distance
    distance = garmin_distance if use_garmin_distance else zwift_distance
    distance_source = 'garmin' if use_garmin_distance else 'zwift'
    if abs(et - zt) / max(et, zt) > .05:
        raise ValueError('Source timer durations differ by more than five percent')
    er = [m for m in edge if m.definition.number == 20]
    zr = [m for m in zwift if m.definition.number == 20]
    for records in (er, zr):
        times = [m.integer(253) for m in records]
        if not times or any(t is None for t in times) or any(b <= a for a,b in zip(times,times[1:])):
            raise ValueError('Expected strictly increasing timestamps')
    index = {m.integer(253): route_values(m) for m in zr}
    mapped = [index.get(m.integer(253) + offset) for m in er]
    positions = [v for v in mapped if v is not None and v[0] is not None]
    route_distances = [v[5] for v in mapped if v is not None and v[5] is not None]
    coverage = len(positions) / max(len(er), len(zr))
    if coverage < .95 or len(route_distances) < .95 * max(len(er), len(zr)):
        raise ValueError('Insufficient virtual route coverage')
    if any(b < a for a,b in zip(route_distances, route_distances[1:])):
        raise ValueError('Non-monotonic virtual distance')
    # Reject materially truncated routes instead of pretending they are complete.
    tolerance = max(100, round(zwift_distance * .01))
    if route_distances[0] > tolerance or abs(zwift_distance - route_distances[-1]) > tolerance:
        raise ValueError('Virtual distance endpoints do not agree with the source total')
    start, end = positions[0], positions[-1]
    if max(v[1] for v in positions) - min(v[1] for v in positions) > 2**31:
        raise ValueError('Longitude wrap is not supported')
    def speeds(avg_field, max_field, enhanced_avg, enhanced_max, avg_speed, max_speed):
        return {avg_field: field(U16, avg_speed if avg_speed < 65535 else None),
                max_field: field(U16, max_speed if max_speed < 65535 else None),
                enhanced_avg: field(U32, avg_speed), enhanced_max: field(U32, max_speed)}
    session_distance_updates = {}
    lap_distance_updates = {}
    if not use_garmin_distance:
        max_speed = zs.integer(15)
        avg_speed = round(distance * 10000 / et)
        if max_speed is None:
            max_speed = max((v[73] for v in positions if v[73] is not None), default=None)
        if max_speed is None or avg_speed > max_speed:
            raise ValueError('Missing or inconsistent virtual speed')
        session_distance_updates = {9: field(U32, distance), **speeds(14, 15, 124, 125, avg_speed, max_speed)}
        lap_distance_updates = {9: field(U32, distance), **speeds(13, 14, 110, 111, avg_speed, max_speed)}
    bounds = (max(v[0] for v in positions), max(v[1] for v in positions),
              min(v[0] for v in positions), min(v[1] for v in positions))
    session_updates = {6: field(ENUM, 58),
                       22: field(U16, ascent), 23: field(U16, descent),
                       3: field(S32, start[0]), 4: field(S32, start[1]),
                       29: field(S32, bounds[0]), 30: field(S32, bounds[1]),
                       31: field(S32, bounds[2]), 32: field(S32, bounds[3]),
                       38: field(S32, end[0]), 39: field(S32, end[1]),
                       **session_distance_updates}
    lap_updates = {39: field(ENUM, 58),
                   21: field(U16, ascent), 22: field(U16, descent),
                   3: field(S32, start[0]), 4: field(S32, start[1]),
                   5: field(S32, end[0]), 6: field(S32, end[1]),
                   **lap_distance_updates}
    # For multiple laps require shared, exact recorded boundaries and complete
    # virtual samples. No interpolation, time-weighted distance or elevation allocation.
    per_lap = [lap_updates]
    elevation_reconciled = True
    if len(laps) > 1:
        times = [m.integer(253) for m in er]
        starts = [lap.integer(2) for lap in laps]
        ends = [lap.integer(253) for lap in laps]
        timers = [lap.integer(8) for lap in laps]
        if (any(t is None for t in starts + ends + timers) or
                starts[0] != times[0] or ends[-1] != times[-1] or
                starts[1:] != ends[:-1] or any(a >= b for a,b in zip(starts,ends)) or
                any(t <= 0 or t > (b-a+1)*1000 for a,b,t in zip(starts,ends,timers)) or
                abs(sum(timers)-et) > 1000):
            raise ValueError('Unsupported or ambiguous multi-lap boundaries')
        if any(v is None or any(v[k] is None for k in (0,1,5,73,78)) for v in mapped):
            raise ValueError('Multi-lap route requires complete aligned samples')
        if not use_garmin_distance and (mapped[0][5] != 0 or mapped[-1][5] != zwift_distance):
            raise ValueError('Multi-lap distance endpoints require exact source totals')
        by_time = {t:i for i,t in enumerate(times)}
        if any(t not in by_time for t in starts+ends):
            raise ValueError('Missing recorded lap boundary')
        if any(b-a != 1 for a,b in zip(times,times[1:])):
            raise ValueError('Multi-lap route requires continuous one-second recording')
        per_lap = []
        climbs, drops = [], []
        for a,b,timer in zip(starts,ends,timers):
            route = mapped[by_time[a]:by_time[b]+1]
            first,last = route[0],route[-1]
            extra = {}
            if not use_garmin_distance:
                lap_distance = last[5]-first[5]
                peak = max(v[73] for v in route)
                mean = round(lap_distance * 10000 / timer)
                if mean > peak:
                    raise ValueError('Inconsistent virtual lap speed')
                extra = {9: field(U32,lap_distance), **speeds(13,14,110,111,mean,peak)}
            changes_alt = [v[78]-u[78] for u,v in zip(route,route[1:])]
            climbs.append(sum(max(0,x) for x in changes_alt))
            drops.append(sum(max(0,-x) for x in changes_alt))
            per_lap.append({
                39: field(ENUM,58),
                3: field(S32,first[0]), 4: field(S32,first[1]),
                5: field(S32,last[0]), 6: field(S32,last[1]),
                **extra})
        # Raw altitude change is not necessarily the platform's smoothed total.
        # Only publish per-lap totals when individually rounded recorded changes
        # sum exactly to the source summary; otherwise explicitly invalidate them.
        up = [round(v/5) for v in climbs]
        down = [round(v/5) for v in drops]
        elevation_reconciled = sum(up) == ascent and sum(down) == descent
        for updates, gain, loss in zip(per_lap,up,down):
            updates[21] = field(U16,gain if elevation_reconciled else None)
            updates[22] = field(U16,loss if elevation_reconciled else None)
    route_fields = ROUTE_GEO_ONLY if use_garmin_distance else ROUTE
    lap_iter = iter(per_lap)
    output = []
    changes = []
    records = iter(mapped)
    for message in edge:
        n = message.definition.number
        updates = {}
        if n == 18:
            updates = session_updates
        elif n == 19:
            updates = next(lap_iter)
        elif n == 20:
            values = next(records) or {}
            # Unmatched samples retain native physiology but no invented GPS,
            # speed, distance or altitude. FIT invalid sentinels are explicit.
            updates = {k: field(spec, values.get(k)) for k, spec in route_fields.items()}
        output.append(message.replace(updates) if updates else message)
        changes.append(set(updates))
    result = encode(header, output)
    _, decoded = decode(result)
    if len(decoded) != len(edge):
        raise ValueError('Output message count changed')
    for original, new, modified in zip(edge, decoded, changes):
        if original.definition.number != new.definition.number or original.developer != new.developer:
            raise ValueError('Native message or developer payload changed')
        for spec, raw in zip(original.definition.fields, original.values):
            if spec[0] not in modified and new.raw(spec[0]) != (spec, raw):
                raise ValueError('Unrelated native field changed')
    report = {
        'experimental': True, 'virtual_cycling': True, 'alignment_seconds': offset,
        'route_coverage': coverage, 'gps_points': len(positions),
        'garmin_timer_seconds': et / 1000, 'zwift_timer_seconds': zt / 1000,
        'distance_m': distance / 100, 'distance_source': distance_source,
        'garmin_distance_m': garmin_distance / 100 if garmin_distance is not None else None,
        'zwift_distance_m': zwift_distance / 100, 'zwift_ascent_m': ascent,
        'first_matched_distance_m': route_distances[0] / 100,
        'last_matched_distance_m': route_distances[-1] / 100,
        'unmatched_records': sum(v is None for v in mapped),
        'garmin_laps': len(laps), 'lap_elevation_reconciled': elevation_reconciled,
        'warnings': [
            'Distance and speed come from whichever source recorded the greater total distance; elevation and GPS come from Zwift.',
            'Multi-lap elevation totals are omitted if recorded altitude changes do not reconcile with the source summary.',
            'GPS samples cover only the aligned overlap; no missing positions were invented.',
            'Garmin duration and physiological data are retained; native developer fields may describe the original trainer distance.',
            'Multi-lap support is restricted to continuous one-second recordings with exact boundaries. Import and aggregate metrics require manual validation.'
        ]}
    return result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('garmin', type=Path)
    parser.add_argument('zwift', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        alignment = match(activity(args.garmin), activity(args.zwift))
        merged, report = merge(args.garmin.read_bytes(), args.zwift.read_bytes(), alignment)
        # Exclusive creation prevents accidental replacement of originals.
        with args.output.open('xb') as stream:
            stream.write(merged)
        print(json.dumps(report, indent=2))
    except (ValueError, OSError, OverflowError) as exc:
        parser.exit(2, f'Merge refused: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
