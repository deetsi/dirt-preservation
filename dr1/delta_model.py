"""Experimental, opt-in DiRT Rally single-player delta model.

The module reads the installed game's read-only route centre-lines and the
already-extracted catalogue.  It never edits event fixtures or server state.
Generated targets are preservation estimates, not recovered RaceNet values.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


BINXML_MAGIC = b'\x1a\x22\x52\x72'
RALLY_CLASS_IDS = (69, 70, 71, 72, 73, 74, 76, 77, 85, 86)
HILLCLIMB_CLASS_IDS = (83, 91)
SURFACE_BY_REGION = {
    2: 'gravel',   # Greece
    3: 'gravel',   # Wales
    4: 'tarmac',   # Monaco (ice/snow is condition-dependent)
    5: 'tarmac',   # Germany
    13: 'gravel',  # Finland
    14: 'snow',    # Sweden
}
HILLCLIMB_SURFACE_BY_REGION = {
    6: 'tarmac',   # Pikes Peak, USA
    12: 'mixed',   # Pikes Peak, USA (Mixed Surface)
    15: 'gravel',  # Pikes Peak, USA (Gravel)
}
HILLCLIMB_LOCATION_LABEL = {
    6: 'Pikes Peak',
    12: 'Pikes Peak (Mixed Surface)',
    15: 'Pikes Peak (Gravel)',
}


def _i32(data: bytes, offset: int) -> tuple[int, int]:
    return struct.unpack_from('<i', data, offset)[0], offset + 4


def parse_ego_binxml(path: Path) -> ET.Element:
    """Parse the EGO BinXml variant used by DR1 route and AI-stat files.

    The layout follows EgoEngineLibrary's documented BinXml reader.  Only
    reading is implemented, deliberately keeping installed assets immutable.
    """
    data = path.read_bytes()
    if data[:4] != BINXML_MAGIC:
        try:
            return ET.fromstring(data)
        except ET.ParseError as exc:
            raise ValueError(f'{path}: unsupported XML encoding') from exc
    if len(data) < 32:
        raise ValueError(f'{path}: truncated BinXml')

    offset = 16
    tag, offset = _i32(data, offset)
    string_len, offset = _i32(data, offset)
    if tag != 0x7252221D or string_len < 0 or offset + string_len > len(data):
        raise ValueError(f'{path}: invalid BinXml string section')
    raw_strings = data[offset:offset + string_len]
    offset += string_len
    strings = [part.decode('utf-8') for part in raw_strings.split(b'\0')[:-1]]

    tag, offset = _i32(data, offset)
    locations_len, offset = _i32(data, offset)
    if tag != 0x7252221E or locations_len < 0 or offset + locations_len > len(data):
        raise ValueError(f'{path}: invalid BinXml string-index section')
    offset += locations_len

    tag, offset = _i32(data, offset)
    element_len, offset = _i32(data, offset)
    if tag != 0x7252221B or element_len < 24 or element_len % 24:
        raise ValueError(f'{path}: invalid BinXml element section')
    elements = []
    for _ in range(element_len // 24):
        elements.append(struct.unpack_from('<6i', data, offset))
        offset += 24

    tag, offset = _i32(data, offset)
    attribute_len, offset = _i32(data, offset)
    if tag != 0x7252221C or attribute_len < 0 or attribute_len % 8:
        raise ValueError(f'{path}: invalid BinXml attribute section')
    attributes = []
    for _ in range(attribute_len // 8):
        attributes.append(struct.unpack_from('<2i', data, offset))
        offset += 8

    def string_at(index: int) -> str:
        if not 0 <= index < len(strings):
            raise ValueError(f'{path}: invalid BinXml string id {index}')
        return strings[index]

    visiting: set[int] = set()

    def build(index: int) -> ET.Element:
        if not 0 <= index < len(elements) or index in visiting:
            raise ValueError(f'{path}: invalid BinXml element graph')
        visiting.add(index)
        name_id, value_id, attr_count, attr_start, child_count, child_start = elements[index]
        node = ET.Element(string_at(name_id))
        for attr_index in range(attr_start, attr_start + attr_count):
            if not 0 <= attr_index < len(attributes):
                raise ValueError(f'{path}: invalid BinXml attribute id')
            key_id, attr_value_id = attributes[attr_index]
            node.set(string_at(key_id), string_at(attr_value_id))
        for child_index in range(child_start, child_start + child_count):
            node.append(build(child_index))
        if value_id > 0 and child_count == 0:
            node.text = string_at(value_id)
        visiting.remove(index)
        return node

    return build(0)


def _vec3(value: str) -> tuple[float, float, float]:
    parts = value.split()
    if len(parts) != 3:
        raise ValueError(f'expected float3, got {value!r}')
    return tuple(map(float, parts))  # type: ignore[return-value]


def _resample(points: list[tuple[float, float, float, float]], step_m: float = 25.0):
    """Linearly resample (distance, x, y, z) points at fixed route distance."""
    if len(points) < 3 or points[-1][0] <= points[0][0]:
        raise ValueError('route needs at least three increasing-distance gates')
    result = []
    source = 1
    distance = points[0][0]
    while distance <= points[-1][0]:
        while source < len(points) and points[source][0] < distance:
            source += 1
        if source == len(points):
            break
        left, right = points[source - 1], points[source]
        span = right[0] - left[0]
        ratio = 0.0 if span <= 0 else (distance - left[0]) / span
        result.append((distance,) + tuple(left[i] + ratio * (right[i] - left[i]) for i in range(1, 4)))
        distance += step_m
    if result[-1][0] < points[-1][0]:
        result.append(points[-1])
    return result


def route_metrics(progress_track: Path) -> dict:
    root = parse_ego_binxml(progress_track)
    gates = []
    for gate in root.findall('.//gates/gate'):
        distance = gate.get('distance')
        crossing_node = gate.find('crossing')
        crossing = crossing_node.text if crossing_node is not None else None
        if distance is not None and crossing is not None:
            x, y, z = _vec3(crossing)
            gates.append((float(distance), x, y, z))
    gates.sort(key=lambda item: item[0])
    sampled = _resample(gates)

    heading_changes = []
    weighted_straight = 0.0
    total_weight = 0.0
    for left, middle, right in zip(sampled, sampled[1:], sampled[2:]):
        ax, az = middle[1] - left[1], middle[3] - left[3]
        bx, bz = right[1] - middle[1], right[3] - middle[3]
        alen, blen = math.hypot(ax, az), math.hypot(bx, bz)
        if alen <= 0 or blen <= 0:
            continue
        dot = max(-1.0, min(1.0, (ax * bx + az * bz) / (alen * blen)))
        angle_deg = math.degrees(math.acos(dot))
        weight = (alen + blen) / 2
        heading_changes.append((angle_deg, weight))
        total_weight += weight
        # Under 2.5 degrees per 25 m is an explicit, reproducible proxy for a straight.
        if angle_deg < 2.5:
            weighted_straight += weight

    distance_m = gates[-1][0] - gates[0][0]
    elevation_gain = sum(max(0.0, b[2] - a[2]) for a, b in zip(sampled, sampled[1:]))
    elevation_loss = sum(max(0.0, a[2] - b[2]) for a, b in zip(sampled, sampled[1:]))
    turn_deg_per_km = (sum(angle * weight for angle, weight in heading_changes)
                       / max(total_weight, 1.0) * 1000 / 25.0)
    split_gates = []
    for split in root.findall('.//routes/route/split'):
        # `shake_finish` marks the shorter shakedown route and is not a stage sector.
        if split.get('type') == 'time' and split.get('gate') is not None:
            split_gates.append(int(split.get('gate')))
    gate_distance = {int(g.get('id')): float(g.get('distance')) for g in root.findall('.//gates/gate')
                     if g.get('id') is not None and g.get('distance') is not None}
    return {
        'asset_distance_m': round(distance_m, 3),
        'gate_count': len(gates),
        'straight_fraction': round(weighted_straight / max(total_weight, 1.0), 6),
        'turn_deg_per_km': round(turn_deg_per_km, 6),
        'elevation_gain_m': round(elevation_gain, 3),
        'elevation_loss_m': round(elevation_loss, 3),
        'section_count': len(split_gates) + 1,
        'checkpoint_fractions': [round((gate_distance[g] - gates[0][0]) / distance_m, 6)
                                 for g in split_gates if g in gate_distance],
    }


def _median(values):
    return statistics.median(values) if values else None


def class_profiles(catalogue: dict, include_hillclimb: bool = False) -> dict[int, dict]:
    classes = {row['id']: row for row in catalogue['vehicle_class']}
    class_ids = RALLY_CLASS_IDS + (HILLCLIMB_CLASS_IDS if include_hillclimb else ())
    grouped = {class_id: [] for class_id in class_ids}
    for car in catalogue['vehicle']:
        if car['vehicle_class_id'] in grouped:
            grouped[car['vehicle_class_id']].append(car)
    result = {}
    for class_id, cars in grouped.items():
        if not cars:
            continue
        powers = [car['bhp'] for car in cars if car['bhp'] > 0]
        weights = [car['weight_in_kg'] for car in cars if 0 < car['weight_in_kg'] < 5000]
        power_weights = [car['bhp'] / car['weight_in_kg'] for car in cars
                         if car['bhp'] > 0 and 0 < car['weight_in_kg'] < 5000]
        drive_ids = [car['vehicle_drive_type_id'] for car in cars]
        result[class_id] = {
            'class_name': classes[class_id]['type_string_id'],
            'car_count': len(cars),
            'median_bhp': _median(powers),
            'median_weight_kg': _median(weights),
            'median_bhp_per_kg': _median(power_weights),
            'drive_type_id': statistics.mode(drive_ids),
            'source': 'installed database.bin catalogue',
        }
    return result


@dataclass(frozen=True)
class Estimate:
    overall_ms: int
    section_times_ms: tuple[int, ...]
    confidence: str
    provenance: str
    components: dict

    def protocol_split_times(self) -> list[int]:
        """Return the DR1 service's ten explicit section fields, zero padded."""
        if len(self.section_times_ms) > 10:
            raise ValueError('DR1 delta protocol supports at most ten sections')
        return [*self.section_times_ms, *([0] * (10 - len(self.section_times_ms)))]


class DeltaModel:
    """Transparent relative model anchored by reviewed user runs."""

    def __init__(self, config: dict, stages: dict[int, dict], classes: dict[int, dict]):
        self.config = config
        self.stages = stages
        self.classes = classes

    def estimate(self, stage_id: int, class_id: int, condition: str = 'dry',
                 challenge: str = 'standard') -> Estimate:
        stage, car_class = self.stages[stage_id], self.classes[class_id]
        anchor = self.config['anchor']
        anchor_stage = self.stages[anchor['track_model_id']]
        anchor_class = self.classes[anchor['vehicle_class_id']]
        coefficients = self.config['coefficients']

        length_ratio = stage['asset_distance_m'] / anchor_stage['asset_distance_m']
        curvature_delta = (stage['turn_deg_per_km'] - anchor_stage['turn_deg_per_km']) / 100.0
        straight_delta = stage['straight_fraction'] - anchor_stage['straight_fraction']
        climb_delta = ((stage['elevation_gain_m'] / stage['asset_distance_m'])
                       - (anchor_stage['elevation_gain_m'] / anchor_stage['asset_distance_m']))
        geometry_factor = math.exp(
            coefficients['turn_log_per_100_deg_km'] * curvature_delta
            + coefficients['straight_log_per_fraction'] * straight_delta
            + coefficients['climb_log_per_grade'] * climb_delta
        )

        ref_pw = anchor_class['median_bhp_per_kg']
        pw = car_class['median_bhp_per_kg']
        saturated_ref = min(ref_pw, coefficients['power_to_weight_saturation'])
        saturated_pw = min(pw, coefficients['power_to_weight_saturation'])
        power_weight = (coefficients['power_weight_technical'] * (1 - stage['straight_fraction'])
                        + coefficients['power_weight_straight'] * stage['straight_fraction'])
        power_factor = (saturated_ref / saturated_pw) ** power_weight

        surface = stage['surface']
        drive = str(car_class['drive_type_id'])
        traction = self.config['traction_time_factor'][surface][drive]
        anchor_traction = self.config['traction_time_factor'][anchor_stage['surface']][str(anchor_class['drive_type_id'])]
        traction_factor = traction / anchor_traction
        handling_factor = self.config['class_handling_time_factor'].get(str(class_id), 1.0)
        anchor_handling = self.config['class_handling_time_factor'].get(str(anchor['vehicle_class_id']), 1.0)
        surface_factor = self.config['surface_time_factor'][surface] / self.config['surface_time_factor'][anchor_stage['surface']]
        # Sparse empirical residuals refine a whole installed rally region after
        # the geometry-only prediction. The absolute anchor is exempt even though
        # it shares Wales with the Pant Mawr calibration observation.
        region_factor = 1.0 if stage_id == anchor['track_model_id'] else self.config.get(
            'regional_residual_time_factor', {}).get(str(stage.get('region')), 1.0)
        condition_factor = self.config['condition_time_factor'][surface][condition]
        challenge_factor = self.config['challenge_factor'][challenge]

        factors = {
            'length': length_ratio,
            'geometry': geometry_factor,
            'power_to_weight': power_factor,
            'traction': traction_factor,
            'handling': handling_factor / anchor_handling,
            'surface': surface_factor,
            'regional_residual': region_factor,
            'condition': condition_factor,
            'challenge': challenge_factor,
        }
        overall_ms = round(anchor['overall_ms'] * math.prod(factors.values()))
        boundaries = [0.0, *stage['checkpoint_fractions'], 1.0]
        proportions = [right - left for left, right in zip(boundaries, boundaries[1:])]
        if stage_id == anchor['track_model_id'] and class_id == anchor['vehicle_class_id']:
            anchor_sections = anchor.get('section_times_ms')
            if anchor_sections and sum(anchor_sections) > 0:
                proportions = [value / sum(anchor_sections) for value in anchor_sections]
        sections = [round(overall_ms * proportion) for proportion in proportions]
        sections[-1] += overall_ms - sum(sections)
        return Estimate(
            overall_ms=overall_ms,
            section_times_ms=tuple(sections),
            confidence='low',
            provenance='experimental_model_v2; user_selected_anchor; installed_geometry_and_catalogue; sparse_regional_residuals',
            components={key: round(value, 6) for key, value in factors.items()},
        )


def _split_sections(overall_ms: int, checkpoint_fractions: list[float]) -> tuple[int, ...]:
    boundaries = [0.0, *checkpoint_fractions, 1.0]
    proportions = [right - left for left, right in zip(boundaries, boundaries[1:])]
    sections = [max(1, round(overall_ms * proportion)) for proportion in proportions]
    sections[-1] += overall_ms - sum(sections)
    if sections[-1] <= 0:
        raise ValueError('overall_ms too small for stage checkpoints')
    return tuple(sections)


def _geometry_factor(stage: dict, ref_stage: dict, coefficients: dict) -> float:
    curvature_delta = (stage['turn_deg_per_km'] - ref_stage['turn_deg_per_km']) / 100.0
    straight_delta = stage['straight_fraction'] - ref_stage['straight_fraction']
    climb_delta = (
        (stage['elevation_gain_m'] / stage['asset_distance_m'])
        - (ref_stage['elevation_gain_m'] / ref_stage['asset_distance_m'])
    )
    return math.exp(
        coefficients['turn_log_per_100_deg_km'] * curvature_delta
        + coefficients['straight_log_per_fraction'] * straight_delta
        + coefficients['climb_log_per_grade'] * climb_delta
    )


class WRDeltaModel:
    """WR-calibrated delta model covering all 72 Rally stages and 12 Pikes Peak stages."""

    def __init__(
        self,
        config: dict,
        stages: dict[int, dict],
        classes: dict[int, dict],
        wr_offset_percent: float | None = None,
    ):
        wr = config.get('wr_calibration')
        if not isinstance(wr, dict):
            raise ValueError('model config missing wr_calibration section')
        self.config = config
        self.wr = wr
        self.stages = {int(k): v for k, v in stages.items()}
        self.classes = {int(k): v for k, v in classes.items()}
        self.wr_offset_percent = (
            float(wr['wr_offset_percent'])
            if wr_offset_percent is None
            else float(wr_offset_percent)
        )
        if self.wr_offset_percent <= -50.0 or self.wr_offset_percent > 200.0:
            raise ValueError('wr_offset_percent must be between -50 and 200')

    @property
    def stage_count(self) -> int:
        return len(self.stages)

    def supports(self, stage_id: int, class_id: int) -> bool:
        stage = self.stages.get(stage_id)
        if stage is None:
            return False
        region_key = str(stage.get('region'))
        if region_key in self.wr.get('hillclimb_anchors', {}):
            anchor = self.wr['hillclimb_anchors'][region_key]
            return str(class_id) in anchor.get('wr_overall_ms_by_class', {})
        if region_key in self.wr.get('regional_wr_scale', {}):
            return class_id in self.classes and str(class_id) in self.wr.get(
                'class_handling_time_factor', {}
            )
        return False

    def estimate(
        self,
        stage_id: int,
        class_id: int,
        weather_id: int = 0,
        lighting_id: int = 0,
        wr_offset_percent: float | None = None,
    ) -> Estimate:
        if not self.supports(stage_id, class_id):
            raise KeyError((stage_id, class_id))
        stage = self.stages[stage_id]
        region_key = str(stage['region'])
        surface = stage['surface']
        coefficients = self.wr['coefficients']
        offset = self.wr_offset_percent if wr_offset_percent is None else float(wr_offset_percent)
        if offset <= -50.0 or offset > 200.0:
            raise ValueError('wr_offset_percent must be between -50 and 200')
        pace_factor = 1.0 + offset / 100.0

        condition_name = self.wr.get('weather_id_condition', {}).get(str(weather_id), 'wet')
        condition_factor = self.wr['condition_time_factor'][surface][condition_name]
        lighting_factor = self.wr.get('lighting_id_factor', {}).get(str(lighting_id), 1.0)

        if region_key in self.wr.get('hillclimb_anchors', {}):
            hc = self.wr['hillclimb_anchors'][region_key]
            ref_stage = self.stages[int(hc['anchor_track_model_id'])]
            base_wr_ms = float(hc['wr_overall_ms_by_class'][str(class_id)])
            length_ratio = stage['asset_distance_m'] / ref_stage['asset_distance_m']
            geometry = _geometry_factor(stage, ref_stage, coefficients)
            factors = {
                'length': length_ratio,
                'geometry': geometry,
                'condition': condition_factor,
                'lighting': lighting_factor,
                'wr_offset': pace_factor,
            }
            overall_ms = round(base_wr_ms * math.prod(factors.values()))
        else:
            car_class = self.classes[class_id]
            anchor = self.wr['rally_anchor']
            anchor_stage = self.stages[int(anchor['track_model_id'])]
            anchor_class = self.classes[int(anchor['vehicle_class_id'])]

            length_ratio = stage['asset_distance_m'] / anchor_stage['asset_distance_m']
            geometry = _geometry_factor(stage, anchor_stage, coefficients)

            ref_pw = anchor_class['median_bhp_per_kg']
            pw = car_class['median_bhp_per_kg']
            saturated_ref = min(ref_pw, coefficients['power_to_weight_saturation'])
            saturated_pw = min(pw, coefficients['power_to_weight_saturation'])
            power_weight = (
                coefficients['power_weight_technical'] * (1 - stage['straight_fraction'])
                + coefficients['power_weight_straight'] * stage['straight_fraction']
            )
            power_factor = (saturated_ref / saturated_pw) ** power_weight

            drive = str(car_class['drive_type_id'])
            traction = self.wr['traction_time_factor'][surface][drive]
            anchor_traction = self.wr['traction_time_factor'][anchor_stage['surface']][
                str(anchor_class['drive_type_id'])
            ]
            traction_factor = traction / anchor_traction
            handling_factor = self.wr['class_handling_time_factor'][str(class_id)]
            anchor_handling = self.wr['class_handling_time_factor'][str(anchor['vehicle_class_id'])]
            surface_factor = (
                self.wr['surface_time_factor'][surface]
                / self.wr['surface_time_factor'][anchor_stage['surface']]
            )
            regional_scale = self.wr['regional_wr_scale'][region_key]
            factors = {
                'length': length_ratio,
                'geometry': geometry,
                'power_to_weight': power_factor,
                'traction': traction_factor,
                'handling': handling_factor / anchor_handling,
                'surface': surface_factor,
                'regional_wr_scale': regional_scale,
                'condition': condition_factor,
                'lighting': lighting_factor,
                'wr_offset': pace_factor,
            }
            overall_ms = round(anchor['overall_ms'] * math.prod(factors.values()))

        sections = _split_sections(overall_ms, stage['checkpoint_fractions'])
        return Estimate(
            overall_ms=overall_ms,
            section_times_ms=sections,
            confidence='wr_calibrated',
            provenance=self.wr.get('provenance', 'wr_calibrated_model'),
            components={key: round(value, 6) for key, value in factors.items()},
        )


def load_wr_delta_model(
    model_input_path: Path,
    config_path: Path | None = None,
    wr_offset_percent: float | None = None,
) -> WRDeltaModel:
    data = json.loads(Path(model_input_path).read_text(encoding='utf-8'))
    config = (
        json.loads(Path(config_path).read_text(encoding='utf-8'))
        if config_path is not None and Path(config_path).is_file()
        else data['config']
    )
    return WRDeltaModel(config, data['stages'], data['classes'], wr_offset_percent)


def build(args) -> None:
    catalogue_dir = args.catalogue.resolve()
    game = args.game.resolve()
    output = args.output.resolve()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    catalogue = json.loads((catalogue_dir / 'selected-tables.json').read_text(encoding='utf-8'))
    language = json.loads((catalogue_dir / 'language.json').read_text(encoding='utf-8'))
    stage_rows = list(csv.DictReader((catalogue_dir / 'rally-stages.csv').open(encoding='utf-8-sig')))
    stages = {}
    geometry_rows = []
    for row in stage_rows:
        stage_id = int(row['track_model_id'])
        progress = game / 'tracks' / 'locations' / Path(row['asset_route']) / 'progress_track.xml'
        metrics = route_metrics(progress)
        stage = {
            'name': row['name'].strip(),
            'track_model_id': stage_id,
            'catalogue_length_m': float(row['length_m']),
            'asset_route': row['asset_route'],
            'region': int(row['region']),
            'surface': SURFACE_BY_REGION[int(row['region'])],
            'discipline': 'rally',
            **metrics,
        }
        stages[stage_id] = stage
        geometry_rows.append({**stage, 'checkpoint_fractions': ';'.join(
            map(str, metrics['checkpoint_fractions']))})

    for row in catalogue.get('track_model', []):
        if not row.get('enable_in_hillclimb') or row.get('region') not in HILLCLIMB_SURFACE_BY_REGION:
            continue
        stage_id = int(row['id'])
        asset_route = f"{row['folder_string']}/{row['file_string']}/{row['route_string']}"
        progress = game / 'tracks' / 'locations' / Path(asset_route) / 'progress_track.xml'
        if not progress.is_file():
            continue
        metrics = route_metrics(progress)
        sector_name = language.get('db_' + row['name_string_id'], row['name_string_id']).strip()
        region = int(row['region'])
        stage = {
            'name': f"{HILLCLIMB_LOCATION_LABEL[region]} - {sector_name}",
            'track_model_id': stage_id,
            'catalogue_length_m': float(row['length']),
            'asset_route': asset_route,
            'region': region,
            'surface': HILLCLIMB_SURFACE_BY_REGION[region],
            'discipline': 'hillclimb',
            **metrics,
        }
        stages[stage_id] = stage
        geometry_rows.append({**stage, 'checkpoint_fractions': ';'.join(
            map(str, metrics['checkpoint_fractions']))})

    classes = class_profiles(catalogue, include_hillclimb=True)
    rally_classes = {cid: prof for cid, prof in classes.items() if cid in RALLY_CLASS_IDS}
    rally_stages = {sid: st for sid, st in stages.items() if st.get('discipline') == 'rally'}
    model = DeltaModel(config, rally_stages, rally_classes)
    wr_model = WRDeltaModel(config, stages, classes) if 'wr_calibration' in config else None
    reviewed = {(item['track_model_id'], item['vehicle_class_id']): item
                for item in config.get('reviewed_targets', [])}
    observations = {}
    for item in config.get('observations', []):
        observations.setdefault((item['track_model_id'], item['vehicle_class_id']), []).append(item)
    coverage = []
    for stage_id, stage in stages.items():
        class_ids = (
            RALLY_CLASS_IDS if stage.get('discipline') == 'rally' else HILLCLIMB_CLASS_IDS
        )
        for class_id in class_ids:
            if class_id not in classes:
                continue
            profile = classes[class_id]
            wr_est = (
                wr_model.estimate(stage_id, class_id)
                if wr_model and wr_model.supports(stage_id, class_id)
                else None
            )
            if stage.get('discipline') == 'rally':
                estimate = model.estimate(stage_id, class_id)
                est_ms = estimate.overall_ms
                est_sections = ';'.join(map(str, estimate.section_times_ms))
                est_conf = estimate.confidence
                est_prov = estimate.provenance
            else:
                est_ms = wr_est.overall_ms if wr_est else ''
                est_sections = ';'.join(map(str, wr_est.section_times_ms)) if wr_est else ''
                est_conf = wr_est.confidence if wr_est else 'low'
                est_prov = wr_est.provenance if wr_est else ''
            review = reviewed.get((stage_id, class_id))
            evidence = observations.get((stage_id, class_id), [])
            coverage.append({
                'stage': stage['name'],
                'track_model_id': stage_id,
                'class_name': profile['class_name'],
                'vehicle_class_id': class_id,
                'surface': stage['surface'],
                'estimated_ms': est_ms,
                'estimated_section_ms': est_sections,
                'wr_target_ms': wr_est.overall_ms if wr_est else '',
                'wr_section_ms': ';'.join(map(str, wr_est.section_times_ms)) if wr_est else '',
                'configured_target_ms': review['overall_ms'] if review else '',
                'configured_target_status': review['status'] if review else '',
                'observation_count': len(evidence),
                'confidence': review['confidence'] if review else est_conf,
                'eligible_for_live_generation': 'false',
                'provenance': review['provenance'] if review else est_prov,
            })

    output.mkdir(parents=True, exist_ok=True)
    for name, rows in [('stage-geometry.csv', geometry_rows), ('coverage.csv', coverage)]:
        with (output / name).open('w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (output / 'class-profiles.json').write_text(json.dumps(classes, indent=2), encoding='utf-8')
    (output / 'model-input.json').write_text(json.dumps({
        'schema_version': 2,
        'config': config,
        'stages': stages,
        'classes': classes,
    }, indent=2), encoding='utf-8')
    print(f'Wrote {len(stages)} stages and {len(coverage)} stage/class estimates to {output}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, default=Path(r'C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally'))
    parser.add_argument('--catalogue', type=Path, default=Path('outputs/catalog-discovery/runtime'))
    parser.add_argument('--config', type=Path, default=Path('outputs/delta-model/model-config.json'))
    parser.add_argument('--output', type=Path, default=Path('outputs/delta-model'))
    args = parser.parse_args()
    build(args)


if __name__ == '__main__':
    main()
