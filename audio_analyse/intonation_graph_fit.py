# intonation_graph_fit.py
import argparse
import math
import posixpath
import re
import sys
import zipfile
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


ANCHOR_NOTE = "A4"
OUTPUT_FILE_NAME = "intonation_fit.xlsx"
REQUIRED_COLUMNS = ("note", "h1_mean_hz", "note_name")
GROUP_KEY_COLUMNS = ("sample_name", "file_name")

NOTE_CLASS_TO_SEMITONE = {
    "C": 0,
    "C#": 1,
    "DB": 1,
    "D": 2,
    "D#": 3,
    "EB": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "GB": 6,
    "G": 7,
    "G#": 8,
    "AB": 8,
    "A": 9,
    "A#": 10,
    "BB": 10,
    "B": 11,
}

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": MAIN_NS, "r": REL_NS, "pr": PKG_REL_NS}


class ConnectivityError(ValueError):
    def __init__(self, anchor_note, components):
        self.anchor_note = anchor_note
        self.components = components
        self.disconnected_notes = disconnected_notes_from_components(anchor_note, components)
        super().__init__(
            f"Notes are not fully connected to {anchor_note}: "
            f"{', '.join(self.disconnected_notes) or 'anchor missing'}"
        )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Fit instrument intonation offsets from pairwise interval observations."
    )
    parser.add_argument("--input", required=True, help="Input Excel file from auto_pitch_analysis.py")
    parser.add_argument(
        "--output",
        help=f"Output Excel path, default: input directory/{OUTPUT_FILE_NAME}",
    )
    parser.add_argument(
        "--sheet",
        help="Input sheet name. Defaults to the first sheet in the workbook.",
    )
    parser.add_argument(
        "--anchor-note",
        default=ANCHOR_NOTE,
        help="Anchor note fixed at 0 cents, default: A4",
    )
    parser.add_argument(
        "--weight-mode",
        choices=("pair_se", "equal"),
        default="pair_se",
        help="WLS edge weighting mode, default: pair_se",
    )
    parser.add_argument(
        "--min-se-cents",
        type=float,
        default=1.0,
        help="Minimum SE used by pair_se weights, default: 1.0",
    )
    parser.add_argument(
        "--default-se-cents",
        type=float,
        default=5.0,
        help="SE used for single-observation pair edges, default: 5.0",
    )
    parser.add_argument(
        "--high-error-cents",
        type=float,
        default=10.0,
        help="Pair model error threshold for is_high_error_pair, default: 10.0",
    )
    parser.add_argument(
        "--min-pair-observations",
        type=int,
        default=2,
        help="Minimum sample observations expected for each pair edge, default: 2",
    )
    return parser.parse_args(argv)


def normalize_note_name(note_name):
    text = str(note_name).strip()
    match = re.fullmatch(r"([A-Ga-g])([#bB]?)(-?\d+)", text)
    if not match:
        raise ValueError(f"Invalid note name: {note_name}")

    letter, accidental, octave = match.groups()
    letter = letter.upper()
    accidental = "b" if accidental in ("b", "B") else accidental
    normalized = f"{letter}{accidental}{int(octave)}"
    note_class = f"{letter}{accidental}".upper()
    if note_class not in NOTE_CLASS_TO_SEMITONE:
        raise ValueError(f"Invalid note name: {note_name}")
    return normalized


def semitone_from_a4(note_name):
    normalized = normalize_note_name(note_name)
    match = re.fullmatch(r"([A-G])([#b]?)(-?\d+)", normalized)
    letter, accidental, octave_text = match.groups()
    note_class = f"{letter}{accidental}".upper()
    octave = int(octave_text)
    midi_note = (octave + 1) * 12 + NOTE_CLASS_TO_SEMITONE[note_class]
    return midi_note - 69


def note_sort_key(note_name):
    return semitone_from_a4(note_name), normalize_note_name(note_name)


def parse_float(value):
    if value is None or value == "":
        raise ValueError("missing numeric value")
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        raise ValueError("invalid numeric value")
    return number


def parse_note_order(value, fallback_index):
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback_index


def pitch_cents(freq_hz):
    freq = parse_float(freq_hz)
    if freq <= 0:
        raise ValueError("frequency must be positive")
    return 1200.0 * math.log2(freq)


def mean(values):
    values = list(values)
    if not values:
        return None
    return sum(values) / len(values)


def sample_std(values):
    values = list(values)
    if len(values) < 2:
        return None
    avg = mean(values)
    variance = sum((value - avg) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance)


def ensure_required_columns(rows):
    if not rows:
        raise ValueError("Input sheet has no data rows.")
    columns = set(rows[0].keys())
    missing = [column for column in REQUIRED_COLUMNS if column not in columns]
    if not any(column in columns for column in GROUP_KEY_COLUMNS):
        missing.append("sample_name")
    if missing:
        raise ValueError(f"Input sheet is missing required columns: {', '.join(missing)}")


def get_sample_name(row):
    for column in GROUP_KEY_COLUMNS:
        sample_name = str(row.get(column, "")).strip()
        if sample_name:
            return sample_name
    return "<missing sample_name>"


def group_rows_by_sample(rows):
    groups = OrderedDict()
    for row in rows:
        sample_name = get_sample_name(row)
        groups.setdefault(sample_name, []).append(row)
    return groups


def build_pair_observations(rows):
    ensure_required_columns(rows)
    observations = []
    rejected_files = []

    for sample_name, sample_rows in group_rows_by_sample(rows).items():
        observation, rejected = build_pair_observation(sample_name, sample_rows)
        if rejected:
            rejected_files.append(rejected)
        else:
            observations.append(observation)

    observations.sort(key=lambda row: row["sample_name"])
    rejected_files.sort(key=lambda row: row["sample_name"])
    return observations, rejected_files


def build_pair_observation(sample_name, sample_rows):
    row_count = len(sample_rows)
    if row_count < 2:
        return None, rejected_file(sample_name, "fewer than 2 note segments", sample_rows)

    try:
        sorted_rows = sorted(
            enumerate(sample_rows),
            key=lambda item: parse_note_order(item[1].get("note"), item[0]),
        )
        prepared_rows = []
        for _, row in sorted_rows:
            note_name = normalize_note_name(row.get("note_name", ""))
            cents = pitch_cents(row.get("h1_mean_hz"))
            prepared_rows.append({
                "note_name": note_name,
                "pitch_cents": cents,
            })
    except ValueError as exc:
        return None, rejected_file(sample_name, str(exc), sample_rows)

    unique_note_names = sorted(
        {row["note_name"] for row in prepared_rows},
        key=note_sort_key,
    )
    if len(unique_note_names) != 2:
        return None, rejected_file(
            sample_name,
            f"expected exactly 2 unique note names, got {len(unique_note_names)}",
            sample_rows,
            unique_note_names,
        )

    note_i, note_j = unique_note_names
    semitone_i = semitone_from_a4(note_i)
    semitone_j = semitone_from_a4(note_j)
    if semitone_i == semitone_j:
        return None, rejected_file(
            sample_name,
            "two note names resolve to the same semitone",
            sample_rows,
            unique_note_names,
        )
    if semitone_i > semitone_j:
        note_i, note_j = note_j, note_i
        semitone_i, semitone_j = semitone_j, semitone_i

    cents_by_note = defaultdict(list)
    for row in prepared_rows:
        cents_by_note[row["note_name"]].append(row["pitch_cents"])

    count_i = len(cents_by_note[note_i])
    count_j = len(cents_by_note[note_j])
    mean_pitch_cents_i = mean(cents_by_note[note_i])
    mean_pitch_cents_j = mean(cents_by_note[note_j])
    observed_interval = mean_pitch_cents_j - mean_pitch_cents_i
    semitone_distance = semitone_j - semitone_i
    theoretical_interval = 100.0 * semitone_distance
    residual = observed_interval - theoretical_interval

    sequence = ["i" if row["note_name"] == note_i else "j" for row in prepared_rows]
    sequence_type = "".join(sequence)
    alternation_ok = all(sequence[index] != sequence[index - 1] for index in range(1, len(sequence)))
    first_note_name = prepared_rows[0]["note_name"]

    return {
        "sample_name": sample_name,
        "note_i": note_i,
        "note_j": note_j,
        "semitone_i": semitone_i,
        "semitone_j": semitone_j,
        "semitone_distance": semitone_distance,
        "first_note_name": first_note_name,
        "sequence_type": sequence_type,
        "alternation_ok": alternation_ok,
        "count_i": count_i,
        "count_j": count_j,
        "observed_interval_cents": observed_interval,
        "theoretical_interval_cents": theoretical_interval,
        "residual_cents": residual,
    }, None


def rejected_file(sample_name, reason, rows, unique_note_names=None):
    if unique_note_names is None:
        unique_note_names = sorted({
            str(row.get("note_name", "")).strip()
            for row in rows
            if str(row.get("note_name", "")).strip()
        })
    return {
        "sample_name": sample_name,
        "reason": reason,
        "unique_note_names": ", ".join(unique_note_names),
        "row_count": len(rows),
    }


def summarize_pair_observations(
    observations,
    weight_mode="pair_se",
    min_se_cents=1.0,
    default_se_cents=5.0,
):
    grouped = defaultdict(list)
    for observation in observations:
        grouped[(observation["note_i"], observation["note_j"])].append(observation)

    summaries = []
    for (note_i, note_j), group in grouped.items():
        group.sort(key=lambda row: row["sample_name"])
        residuals = [row["residual_cents"] for row in group]
        observed_intervals = [row["observed_interval_cents"] for row in group]
        theoretical_intervals = [row["theoretical_interval_cents"] for row in group]
        n = len(group)
        std_residual = sample_std(residuals)
        if std_residual is None:
            se_residual = default_se_cents
        else:
            se_residual = std_residual / math.sqrt(n)

        if weight_mode == "equal":
            weight = 1.0
        elif weight_mode == "pair_se":
            weight = 1.0 / max(se_residual ** 2, min_se_cents ** 2)
        else:
            raise ValueError(f"Unsupported weight mode: {weight_mode}")

        sequence_types = sorted({row["sequence_type"] for row in group})
        summaries.append({
            "note_i": note_i,
            "note_j": note_j,
            "semitone_i": semitone_from_a4(note_i),
            "semitone_j": semitone_from_a4(note_j),
            "semitone_distance": semitone_from_a4(note_j) - semitone_from_a4(note_i),
            "n_observations": n,
            "mean_observed_interval_cents": mean(observed_intervals),
            "mean_theoretical_interval_cents": mean(theoretical_intervals),
            "mean_residual_cents": mean(residuals),
            "std_residual_cents": std_residual,
            "se_residual_cents": se_residual,
            "weight": weight,
            "sequence_types_present": ", ".join(sequence_types),
            "n_files_starting_with_i": sum(1 for row in group if row["first_note_name"] == note_i),
            "n_files_starting_with_j": sum(1 for row in group if row["first_note_name"] == note_j),
            "model_predicted_residual_cents": None,
            "model_residual_error_cents": None,
            "abs_model_residual_error_cents": None,
            "is_high_error_pair": False,
            "is_low_observation_count": False,
            "is_unbalanced_sequence": False,
        })

    summaries.sort(key=lambda row: (row["semitone_i"], row["semitone_j"], row["note_i"], row["note_j"]))
    return summaries


def notes_from_pair_summaries(pair_summaries):
    notes = set()
    for summary in pair_summaries:
        notes.add(summary["note_i"])
        notes.add(summary["note_j"])
    return sorted(notes, key=note_sort_key)


def build_adjacency(notes, pair_summaries):
    adjacency = {note: set() for note in notes}
    for summary in pair_summaries:
        adjacency.setdefault(summary["note_i"], set()).add(summary["note_j"])
        adjacency.setdefault(summary["note_j"], set()).add(summary["note_i"])
    return adjacency


def connected_components(notes, pair_summaries):
    adjacency = build_adjacency(notes, pair_summaries)
    remaining = set(notes)
    components = []

    while remaining:
        start = min(remaining, key=note_sort_key)
        component = []
        queue = deque([start])
        remaining.remove(start)
        while queue:
            note = queue.popleft()
            component.append(note)
            for neighbor in sorted(adjacency.get(note, ()), key=note_sort_key):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
        components.append(sorted(component, key=note_sort_key))

    components.sort(key=lambda component: note_sort_key(component[0]))
    return components


def disconnected_notes_from_components(anchor_note, components):
    anchor_component = None
    for component in components:
        if anchor_note in component:
            anchor_component = set(component)
            break
    if anchor_component is None:
        return [note for component in components for note in component]
    return [
        note
        for component in components
        for note in component
        if note not in anchor_component
    ]


def validate_graph_connected(notes, pair_summaries, anchor_note=ANCHOR_NOTE):
    components = connected_components(notes, pair_summaries)
    if anchor_note not in notes or len(components) != 1:
        raise ConnectivityError(anchor_note, components)
    return components


def solve_weighted_least_squares(pair_summaries, anchor_note=ANCHOR_NOTE):
    notes = notes_from_pair_summaries(pair_summaries)
    validate_graph_connected(notes, pair_summaries, anchor_note)

    unknown_notes = [note for note in notes if note != anchor_note]
    note_to_index = {note: index for index, note in enumerate(unknown_notes)}
    size = len(unknown_notes)
    normal_matrix = [[0.0 for _ in range(size)] for _ in range(size)]
    normal_rhs = [0.0 for _ in range(size)]

    for summary in pair_summaries:
        row = [0.0 for _ in range(size)]
        if summary["note_i"] != anchor_note:
            row[note_to_index[summary["note_i"]]] = -1.0
        if summary["note_j"] != anchor_note:
            row[note_to_index[summary["note_j"]]] = 1.0

        y_value = summary["mean_residual_cents"]
        weight = summary["weight"]
        for row_index in range(size):
            normal_rhs[row_index] += weight * row[row_index] * y_value
            for col_index in range(size):
                normal_matrix[row_index][col_index] += (
                    weight * row[row_index] * row[col_index]
                )

    solution = solve_linear_system(normal_matrix, normal_rhs) if size else []
    offsets = {anchor_note: 0.0}
    for note, index in note_to_index.items():
        offsets[note] = solution[index]

    weighted_sse = 0.0
    for summary in pair_summaries:
        predicted = offsets[summary["note_j"]] - offsets[summary["note_i"]]
        summary["model_predicted_residual_cents"] = predicted
        summary["model_residual_error_cents"] = summary["mean_residual_cents"] - predicted
        weighted_sse += summary["weight"] * summary["model_residual_error_cents"] ** 2

    standard_errors = {anchor_note: 0.0}
    if size:
        covariance_scale = 1.0
        degrees_of_freedom = len(pair_summaries) - size
        if degrees_of_freedom > 0:
            covariance_scale = max(1.0, weighted_sse / degrees_of_freedom)
        inverse_normal = invert_matrix(normal_matrix)
        for note, index in note_to_index.items():
            variance = max(inverse_normal[index][index] * covariance_scale, 0.0)
            standard_errors[note] = math.sqrt(variance)

    return offsets, standard_errors, matrix_condition_number(normal_matrix)


def solve_linear_system(matrix, rhs, tolerance=1e-12):
    size = len(rhs)
    augmented = [list(matrix[row]) + [rhs[row]] for row in range(size)]

    for pivot_index in range(size):
        pivot_row = max(
            range(pivot_index, size),
            key=lambda row: abs(augmented[row][pivot_index]),
        )
        pivot_value = augmented[pivot_row][pivot_index]
        if abs(pivot_value) < tolerance:
            raise ValueError("Weighted least-squares system is singular.")
        if pivot_row != pivot_index:
            augmented[pivot_index], augmented[pivot_row] = augmented[pivot_row], augmented[pivot_index]

        pivot_value = augmented[pivot_index][pivot_index]
        for col in range(pivot_index, size + 1):
            augmented[pivot_index][col] /= pivot_value

        for row in range(size):
            if row == pivot_index:
                continue
            factor = augmented[row][pivot_index]
            if factor == 0:
                continue
            for col in range(pivot_index, size + 1):
                augmented[row][col] -= factor * augmented[pivot_index][col]

    return [augmented[row][size] for row in range(size)]


def invert_matrix(matrix, tolerance=1e-12):
    size = len(matrix)
    augmented = [
        list(matrix[row]) + [1.0 if row == col else 0.0 for col in range(size)]
        for row in range(size)
    ]

    for pivot_index in range(size):
        pivot_row = max(
            range(pivot_index, size),
            key=lambda row: abs(augmented[row][pivot_index]),
        )
        pivot_value = augmented[pivot_row][pivot_index]
        if abs(pivot_value) < tolerance:
            raise ValueError("Matrix is singular.")
        if pivot_row != pivot_index:
            augmented[pivot_index], augmented[pivot_row] = augmented[pivot_row], augmented[pivot_index]

        pivot_value = augmented[pivot_index][pivot_index]
        for col in range(2 * size):
            augmented[pivot_index][col] /= pivot_value

        for row in range(size):
            if row == pivot_index:
                continue
            factor = augmented[row][pivot_index]
            if factor == 0:
                continue
            for col in range(2 * size):
                augmented[row][col] -= factor * augmented[pivot_index][col]

    return [row[size:] for row in augmented]


def matrix_condition_number(matrix):
    if not matrix:
        return 1.0
    try:
        import numpy as np
    except ImportError:
        return None
    return float(np.linalg.cond(np.array(matrix, dtype=float)))


def build_note_offsets(notes, offsets, standard_errors=None, anchor_note=ANCHOR_NOTE):
    standard_errors = standard_errors or {}
    rows = []
    for note_name in sorted(notes, key=note_sort_key):
        semitone = semitone_from_a4(note_name)
        theoretical_distance = 100.0 * semitone
        estimated_offset = offsets.get(note_name)
        standard_error = standard_errors.get(note_name)
        if estimated_offset is None:
            estimated_distance = None
            ci95_low = None
            ci95_high = None
        else:
            estimated_distance = theoretical_distance + estimated_offset
            if standard_error is None:
                ci95_low = None
                ci95_high = None
            else:
                ci95_low = estimated_offset - 1.96 * standard_error
                ci95_high = estimated_offset + 1.96 * standard_error
        rows.append({
            "note_name": note_name,
            "semitone_from_A4": semitone,
            "theoretical_distance_from_A4_cents": theoretical_distance,
            "estimated_offset_cents": estimated_offset,
            "standard_error_cents": standard_error,
            "ci95_low_cents": ci95_low,
            "ci95_high_cents": ci95_high,
            "estimated_distance_from_A4_cents": estimated_distance,
            "is_anchor": note_name == anchor_note,
        })
    return rows


def apply_pair_risk_flags(
    pair_summaries,
    high_error_cents=10.0,
    min_pair_observations=2,
):
    for summary in pair_summaries:
        model_error = summary.get("model_residual_error_cents")
        abs_error = abs(model_error) if model_error is not None else None
        summary["abs_model_residual_error_cents"] = abs_error
        summary["is_high_error_pair"] = (
            abs_error is not None and abs_error >= high_error_cents
        )
        summary["is_low_observation_count"] = (
            summary["n_observations"] < min_pair_observations
        )
        summary["is_unbalanced_sequence"] = (
            summary["n_files_starting_with_i"] == 0 or
            summary["n_files_starting_with_j"] == 0
        )


def build_diagnostics(
    notes,
    pair_summaries,
    pair_observations,
    anchor_note,
    weight_mode,
    connected,
    components,
    high_error_cents,
    min_pair_observations,
    condition_number=None,
):
    model_errors = [
        summary["model_residual_error_cents"]
        for summary in pair_summaries
        if summary["model_residual_error_cents"] is not None
    ]
    weighted_rmse = None
    if model_errors:
        weighted_total = sum(
            summary["weight"] * summary["model_residual_error_cents"] ** 2
            for summary in pair_summaries
            if summary["model_residual_error_cents"] is not None
        )
        weight_total = sum(
            summary["weight"]
            for summary in pair_summaries
            if summary["model_residual_error_cents"] is not None
        )
        weighted_rmse = math.sqrt(weighted_total / weight_total) if weight_total else None

    unweighted_rmse = (
        math.sqrt(sum(error ** 2 for error in model_errors) / len(model_errors))
        if model_errors else None
    )
    max_abs_error = max((abs(error) for error in model_errors), default=None)

    values = OrderedDict([
        ("n_notes", len(notes)),
        ("n_pair_edges", len(pair_summaries)),
        ("n_pair_observations", len(pair_observations)),
        ("anchor_note", anchor_note),
        ("weight_mode", weight_mode),
        ("high_error_cents", high_error_cents),
        ("min_pair_observations", min_pair_observations),
        ("is_graph_connected_to_anchor", connected),
        ("connected_components", format_components(components)),
        ("weighted_rmse_cents", weighted_rmse),
        ("unweighted_rmse_cents", unweighted_rmse),
        ("max_abs_pair_model_error_cents", max_abs_error),
        ("n_high_error_pairs", sum(1 for summary in pair_summaries if summary["is_high_error_pair"])),
        ("n_low_observation_pairs", sum(1 for summary in pair_summaries if summary["is_low_observation_count"])),
        ("n_unbalanced_sequence_pairs", sum(1 for summary in pair_summaries if summary["is_unbalanced_sequence"])),
        ("condition_number", condition_number),
    ])
    return [{"key": key, "value": value} for key, value in values.items()]


def format_components(components):
    return " | ".join(",".join(component) for component in components)


def analyze_rows(
    input_rows,
    anchor_note=ANCHOR_NOTE,
    weight_mode="pair_se",
    min_se_cents=1.0,
    default_se_cents=5.0,
    high_error_cents=10.0,
    min_pair_observations=2,
):
    anchor_note = normalize_note_name(anchor_note)
    observations, rejected_files = build_pair_observations(input_rows)
    pair_summaries = summarize_pair_observations(
        observations,
        weight_mode=weight_mode,
        min_se_cents=min_se_cents,
        default_se_cents=default_se_cents,
    )
    notes = notes_from_pair_summaries(pair_summaries)
    components = connected_components(notes, pair_summaries)
    connected = False
    offsets = {}
    standard_errors = {}
    condition_number = None
    if notes:
        try:
            validate_graph_connected(notes, pair_summaries, anchor_note)
            connected = True
            offsets, standard_errors, condition_number = solve_weighted_least_squares(
                pair_summaries,
                anchor_note,
            )
        except ConnectivityError:
            connected = False

    apply_pair_risk_flags(
        pair_summaries,
        high_error_cents=high_error_cents,
        min_pair_observations=min_pair_observations,
    )
    note_offsets = build_note_offsets(notes, offsets, standard_errors, anchor_note)
    diagnostics = build_diagnostics(
        notes,
        pair_summaries,
        observations,
        anchor_note,
        weight_mode,
        connected,
        components,
        high_error_cents,
        min_pair_observations,
        condition_number,
    )
    return {
        "note_offsets": note_offsets,
        "pair_observations": observations,
        "pair_summary": pair_summaries,
        "rejected_files": rejected_files,
        "diagnostics": diagnostics,
        "connected": connected,
        "components": components,
    }


def sheet_columns():
    return {
        "note_offsets": [
            "note_name",
            "semitone_from_A4",
            "theoretical_distance_from_A4_cents",
            "estimated_offset_cents",
            "standard_error_cents",
            "ci95_low_cents",
            "ci95_high_cents",
            "estimated_distance_from_A4_cents",
            "is_anchor",
        ],
        "pair_observations": [
            "sample_name",
            "note_i",
            "note_j",
            "semitone_i",
            "semitone_j",
            "semitone_distance",
            "first_note_name",
            "sequence_type",
            "alternation_ok",
            "count_i",
            "count_j",
            "observed_interval_cents",
            "theoretical_interval_cents",
            "residual_cents",
        ],
        "pair_summary": [
            "note_i",
            "note_j",
            "semitone_i",
            "semitone_j",
            "semitone_distance",
            "n_observations",
            "mean_observed_interval_cents",
            "mean_theoretical_interval_cents",
            "mean_residual_cents",
            "std_residual_cents",
            "se_residual_cents",
            "weight",
            "sequence_types_present",
            "n_files_starting_with_i",
            "n_files_starting_with_j",
            "model_predicted_residual_cents",
            "model_residual_error_cents",
            "abs_model_residual_error_cents",
            "is_high_error_pair",
            "is_low_observation_count",
            "is_unbalanced_sequence",
        ],
        "rejected_files": [
            "sample_name",
            "reason",
            "unique_note_names",
            "row_count",
        ],
        "diagnostics": [
            "key",
            "value",
        ],
    }


def read_xlsx_records(path, sheet_name=None):
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        shared_strings = read_shared_strings(archive)
        sheet_path = resolve_sheet_path(archive, sheet_name)
        worksheet = ET.fromstring(archive.read(sheet_path))
        table = parse_worksheet(worksheet, shared_strings)

    if not table:
        return []

    headers = [str(value).strip() for value in table[0]]
    rows = []
    for values in table[1:]:
        if all(value in ("", None) for value in values):
            continue
        row = {}
        for index, header in enumerate(headers):
            if not header:
                continue
            row[header] = values[index] if index < len(values) else ""
        rows.append(row)
    return rows


def read_shared_strings(archive):
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    strings = []
    for item in root.findall("m:si", NS):
        strings.append("".join(text.text or "" for text in item.findall(".//m:t", NS)))
    return strings


def resolve_sheet_path(archive, sheet_name=None):
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    sheets = workbook.findall("m:sheets/m:sheet", NS)
    if not sheets:
        raise ValueError("Workbook has no sheets.")

    selected = None
    if sheet_name:
        for sheet in sheets:
            if sheet.get("name") == sheet_name:
                selected = sheet
                break
        if selected is None:
            raise ValueError(f"Sheet not found: {sheet_name}")
    else:
        selected = sheets[0]

    rel_id = selected.get(f"{{{REL_NS}}}id")
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.findall("pr:Relationship", NS):
        if rel.get("Id") == rel_id:
            target = rel.get("Target")
            if target.startswith("/"):
                return target.lstrip("/")
            return posixpath.normpath(posixpath.join("xl", target))
    raise ValueError(f"Worksheet relationship not found: {rel_id}")


def parse_worksheet(worksheet, shared_strings):
    rows = []
    for row in worksheet.findall(".//m:sheetData/m:row", NS):
        values = []
        for cell in row.findall("m:c", NS):
            col_index = cell_ref_to_col_index(cell.get("r", ""))
            while len(values) <= col_index:
                values.append("")
            values[col_index] = parse_cell_value(cell, shared_strings)
        rows.append(values)
    return rows


def parse_cell_value(cell, shared_strings):
    cell_type = cell.get("t")
    if cell_type == "inlineStr":
        return "".join(text.text or "" for text in cell.findall(".//m:t", NS))

    value_node = cell.find("m:v", NS)
    if value_node is None or value_node.text is None:
        return ""

    text = value_node.text
    if cell_type == "s":
        return shared_strings[int(text)]
    if cell_type == "b":
        return text == "1"
    if cell_type == "str":
        return text

    try:
        number = float(text)
    except ValueError:
        return text
    if number.is_integer():
        return int(number)
    return number


def cell_ref_to_col_index(cell_ref):
    match = re.match(r"([A-Z]+)", cell_ref.upper())
    if not match:
        return 0
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def write_xlsx(path, sheets):
    path = Path(path)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", build_content_types_xml(sheets))
        archive.writestr("_rels/.rels", build_root_rels_xml())
        archive.writestr("xl/workbook.xml", build_workbook_xml(sheets))
        archive.writestr("xl/_rels/workbook.xml.rels", build_workbook_rels_xml(sheets))
        for index, (sheet_name, headers, rows) in enumerate(sheets, start=1):
            archive.writestr(
                f"xl/worksheets/sheet{index}.xml",
                build_worksheet_xml(headers, rows),
            )


def build_workbook_xml(sheets):
    sheet_xml = []
    for index, (sheet_name, _, _) in enumerate(sheets, start=1):
        sheet_xml.append(
            f'<sheet name="{escape(sheet_name)}" sheetId="{index}" r:id="rId{index}"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}">'
        f'<sheets>{"".join(sheet_xml)}</sheets>'
        '</workbook>'
    )


def build_root_rels_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        '</Relationships>'
    )


def build_workbook_rels_xml(sheets):
    rels = []
    for index, _ in enumerate(sheets, start=1):
        rels.append(
            f'<Relationship Id="rId{index}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{index}.xml"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        f'{"".join(rels)}'
        '</Relationships>'
    )


def build_content_types_xml(sheets):
    overrides = [
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    ]
    for index, _ in enumerate(sheets, start=1):
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'{"".join(overrides)}'
        '</Types>'
    )


def build_worksheet_xml(headers, rows):
    table = [headers]
    for row in rows:
        table.append([row.get(header, "") for header in headers])

    rows_xml = []
    for row_index, row in enumerate(table, start=1):
        cells = []
        for col_index, value in enumerate(row, start=1):
            cell_ref = f"{column_name(col_index)}{row_index}"
            cells.append(build_cell_xml(cell_ref, value))
        rows_xml.append(f'<row r="{row_index}">{"".join(cells)}</row>')

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{MAIN_NS}">'
        '<sheetData>'
        f'{"".join(rows_xml)}'
        '</sheetData>'
        '</worksheet>'
    )


def build_cell_xml(cell_ref, value):
    if value is None:
        text = ""
        return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    if isinstance(value, bool):
        text = "true" if value else "false"
        return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isnan(value) or math.isinf(value):
            text = ""
            return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'
        return f'<c r="{cell_ref}"><v>{format(value, ".12g")}</v></c>'

    text = escape(str(value))
    return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def column_name(index):
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def build_output_sheets(analysis):
    columns = sheet_columns()
    return [
        ("note_offsets", columns["note_offsets"], analysis["note_offsets"]),
        ("pair_observations", columns["pair_observations"], analysis["pair_observations"]),
        ("pair_summary", columns["pair_summary"], analysis["pair_summary"]),
        ("rejected_files", columns["rejected_files"], analysis["rejected_files"]),
        ("diagnostics", columns["diagnostics"], analysis["diagnostics"]),
    ]


def main(argv=None):
    args = parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else input_path.parent / OUTPUT_FILE_NAME

    try:
        rows = read_xlsx_records(input_path, args.sheet)
        analysis = analyze_rows(
            rows,
            anchor_note=args.anchor_note,
            weight_mode=args.weight_mode,
            min_se_cents=args.min_se_cents,
            default_se_cents=args.default_se_cents,
            high_error_cents=args.high_error_cents,
            min_pair_observations=args.min_pair_observations,
        )
        write_xlsx(output_path, build_output_sheets(analysis))
    except Exception as exc:
        raise SystemExit(str(exc)) from exc

    print(
        f"wrote {output_path} "
        f"pair_observations={len(analysis['pair_observations'])} "
        f"pair_edges={len(analysis['pair_summary'])}",
        file=sys.stderr,
    )
    if not analysis["connected"]:
        components = format_components(analysis["components"])
        raise SystemExit(f"pair graph is not fully connected to {normalize_note_name(args.anchor_note)}: {components}")


if __name__ == "__main__":
    main()
