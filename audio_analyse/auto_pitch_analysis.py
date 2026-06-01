# auto_pitch_analysis.py
import argparse
import math
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import librosa
import numpy as np
from scipy.interpolate import interp1d

from config import BASE_PARAMS, MELODY_LAYER_PARAMS, PEAK_LAYER_PARAMS
from harmonic_analyzer import HarmonicAnalyzer
from peak_detector import PeakDetector

AUDIO_EXTENSIONS = {'.wav', '.mp3', '.ogg', '.flac', '.m4a', '.aac', '.aiff', '.aif'}
OUTPUT_FILE_NAME = 'auto_pitch_analysis.xlsx'
NOTE_NAMES_SHARP = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def parse_args():
    parser = argparse.ArgumentParser(
        description="Automatically segment stable notes and analyze H1 frequency."
    )
    parser.add_argument("audio_dir", help="Directory containing audio files to analyze")
    parser.add_argument(
        "--middle-ratio",
        type=float,
        default=0.5,
        help="Middle portion of each detected note used for analysis, default: 0.5",
    )
    parser.add_argument(
        "--pitch-change-cents",
        type=float,
        default=40.0,
        help="Pitch jump threshold for splitting adjacent notes, default: 40 cents",
    )
    parser.add_argument(
        "--smooth-window",
        type=int,
        default=5,
        help="Median smoothing window in frames for rough pitch, default: 5",
    )
    parser.add_argument(
        "--max-gap",
        type=float,
        default=0.12,
        help="Maximum silent/outlier gap to bridge within a note, default: 0.12s",
    )
    parser.add_argument(
        "--min-note-duration",
        type=float,
        default=0.35,
        help="Minimum detected note duration, default: 0.35s",
    )
    parser.add_argument(
        "--sample-silence-db",
        type=float,
        default=-55.0,
        help="Volume threshold used to split multiple samples in one file, default: -55 dB",
    )
    parser.add_argument(
        "--sample-min-silence",
        type=float,
        default=0.2,
        help="Minimum continuous silence duration used as a sample split point, default: 0.2s",
    )
    return parser.parse_args()


def iter_audio_files(audio_dir):
    audio_dir = Path(audio_dir)
    if not audio_dir.is_dir():
        raise ValueError(f"Not a directory: {audio_dir}")
    return [
        path for path in sorted(audio_dir.iterdir(), key=lambda item: item.name.lower())
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    ]


def compute_audio_params(sample_rate):
    multiplier = max(round(sample_rate / BASE_PARAMS['default_sample_rate']), 1)
    chunk_size = BASE_PARAMS['chunk_size'] * multiplier
    n_fft = BASE_PARAMS['n_fft'] * multiplier
    return chunk_size, n_fft


def build_frequency_context(sample_rate, n_fft):
    freqs = librosa.fft_frequencies(sr=sample_rate, n_fft=n_fft)
    freq_mask = (
        (freqs >= BASE_PARAMS['freq_range'][0]) &
        (freqs <= BASE_PARAMS['freq_range'][1])
    )
    x_subband = freqs[freq_mask]
    x_new = np.logspace(
        np.log10(BASE_PARAMS['freq_range'][0]),
        np.log10(BASE_PARAMS['freq_range'][1]),
        2000,
    )
    detector = PeakDetector(x_subband, x_new)
    return freq_mask, x_subband, x_new, detector


def compute_peak_records(audio, sample_rate):
    chunk_size, n_fft = compute_audio_params(sample_rate)
    freq_mask, x_subband, x_new, detector = build_frequency_context(sample_rate, n_fft)
    records = []

    for start_sample in range(0, len(audio), chunk_size):
        raw_chunk = audio[start_sample:start_sample + chunk_size]
        chunk = raw_chunk
        if len(chunk) < chunk_size:
            chunk = np.pad(chunk, (0, chunk_size - len(chunk)))

        volume = compute_volume_db(chunk)
        peaks = compute_peaks(chunk, n_fft, freq_mask, x_subband, x_new, detector)
        pitch = select_main_pitch(peaks, volume)

        start_time = start_sample / sample_rate
        end_time = min(start_sample + chunk_size, len(audio)) / sample_rate
        current_time = (start_time + end_time) / 2
        records.append({
            'time': current_time,
            'start_time': start_time,
            'end_time': end_time,
            'volume': volume,
            'peaks': peaks,
            'pitch': pitch,
            'smooth_pitch': None,
            'segment_pitch': None,
        })

    return records, chunk_size, n_fft


def compute_volume_db(chunk):
    rms = np.sqrt(np.mean(chunk ** 2))
    return float(librosa.amplitude_to_db([rms], ref=BASE_PARAMS['ref_value'])[0])


def compute_peaks(chunk, n_fft, freq_mask, x_subband, x_new, detector):
    if len(chunk) < n_fft:
        chunk = np.pad(chunk, (0, n_fft - len(chunk)))

    magnitude = np.abs(librosa.stft(chunk, n_fft=n_fft, center=False))
    db_spectrum = librosa.amplitude_to_db(magnitude, ref=BASE_PARAMS['ref_value']).max(axis=1)
    db_subband = db_spectrum[freq_mask]

    try:
        smooth_interp = interp1d(
            x_subband,
            db_subband,
            kind='cubic',
            bounds_error=False,
            fill_value=-120,
        )
        raw_interp = interp1d(
            x_subband,
            db_subband,
            kind='nearest',
            bounds_error=False,
            fill_value=-120,
        )
        interp_data = {
            'smooth': smooth_interp(x_new),
            'raw': raw_interp(x_new),
        }
        return detector.detect_peaks(interp_data, db_subband)
    except Exception as exc:
        print(f"warning: peak detection failed: {exc}", file=sys.stderr)
        return []


def select_main_pitch(peaks, volume):
    if volume < PEAK_LAYER_PARAMS['volume_threshold'] or not peaks:
        return None

    for index, (freq, db) in enumerate(peaks):
        if index == len(peaks) - 1:
            return freq
        current = db + MELODY_LAYER_PARAMS['peak_db_offset']
        next_peak = peaks[index + 1][1] + MELODY_LAYER_PARAMS['peak_db_offset']
        if current > MELODY_LAYER_PARAMS['main_peak_threshold'] * next_peak:
            return freq
    return None


def smooth_pitch_records(records, window_size, max_gap_seconds, pitch_change_cents):
    half_window = max(window_size // 2, 0)
    raw_pitches = [record['pitch'] for record in records]

    for index, record in enumerate(records):
        if raw_pitches[index] is None:
            continue
        start = max(0, index - half_window)
        end = min(len(records), index + half_window + 1)
        values = [pitch for pitch in raw_pitches[start:end] if pitch is not None]
        if values:
            record['smooth_pitch'] = float(np.median(values))

    for record in records:
        record['segment_pitch'] = record['smooth_pitch']

    max_gap_frames = max(1, int(round(max_gap_seconds / frame_duration(records))))
    index = 0
    while index < len(records):
        if records[index]['segment_pitch'] is not None:
            index += 1
            continue

        gap_start = index
        while index < len(records) and records[index]['segment_pitch'] is None:
            index += 1
        gap_end = index
        gap_length = gap_end - gap_start
        before = records[gap_start - 1]['segment_pitch'] if gap_start > 0 else None
        after = records[gap_end]['segment_pitch'] if gap_end < len(records) else None

        if (
            gap_length <= max_gap_frames and
            before is not None and
            after is not None and
            abs(frequency_deviation_cents(before, after)) <= pitch_change_cents
        ):
            fill_pitch = float(np.median([before, after]))
            for fill_index in range(gap_start, gap_end):
                records[fill_index]['segment_pitch'] = fill_pitch


def frame_duration(records):
    if not records:
        return 0.001
    return max(records[0]['end_time'] - records[0]['start_time'], 0.001)


def detect_note_segments(records, pitch_change_cents, min_note_duration):
    segments = []
    current = None

    for record in records:
        pitch = record['segment_pitch']
        if pitch is None:
            close_segment(segments, current, min_note_duration)
            current = None
            continue

        if current is None:
            current = new_segment(record, pitch)
            continue

        median_pitch = float(np.median(current['pitches']))
        if abs(frequency_deviation_cents(pitch, median_pitch)) > pitch_change_cents:
            close_segment(segments, current, min_note_duration)
            current = new_segment(record, pitch)
        else:
            current['end_time'] = record['end_time']
            current['pitches'].append(pitch)

    close_segment(segments, current, min_note_duration)
    return segments


def new_segment(record, pitch):
    return {
        'start_time': record['start_time'],
        'end_time': record['end_time'],
        'pitches': [pitch],
    }


def close_segment(segments, segment, min_note_duration):
    if not segment:
        return
    duration = segment['end_time'] - segment['start_time']
    if duration < min_note_duration:
        return
    segment['rough_pitch'] = float(np.median(segment['pitches']))
    segments.append(segment)


def analyze_segments(records, segments, middle_ratio, sample_name):
    analyzer = HarmonicAnalyzer()
    rows = []
    middle_ratio = min(max(middle_ratio, 0.0), 1.0)

    for index, segment in enumerate(segments, start=1):
        duration = segment['end_time'] - segment['start_time']
        margin = duration * (1 - middle_ratio) / 2
        analysis_start = segment['start_time'] + margin
        analysis_end = segment['end_time'] - margin
        analysis_duration = analysis_end - analysis_start

        analysis = analyzer.analyze(records, analysis_start, analysis_end)
        h1 = analysis['results'][0] if analysis['results'] else {}
        rows.append({
            'sample_name': sample_name,
            'note': index,
            'note_start': segment['start_time'],
            'note_end': segment['end_time'],
            'analysis_start': analysis_start,
            'analysis_end': analysis_end,
            'analysis_duration': analysis_duration,
            'rough_pitch': segment['rough_pitch'],
            'base_freq': analysis.get('base_freq'),
            'h1_mean': h1.get('mean_freq'),
            'h1_count': h1.get('sample_count', 0),
        })

    return rows


def get_output_headers():
    return [
        'sample_name',
        'note',
        'note_start_s',
        'note_end_s',
        'analysis_start_s',
        'analysis_end_s',
        'analysis_duration_s',
        'rough_pitch_hz',
        'base_hz',
        'h1_mean_hz',
        'note_name',
        'h1_sample_count',
    ]


def row_to_output_values(row):
    return [
        row['sample_name'],
        row['note'],
        rounded_optional(row['note_start']),
        rounded_optional(row['note_end']),
        rounded_optional(row['analysis_start']),
        rounded_optional(row['analysis_end']),
        rounded_optional(row['analysis_duration']),
        rounded_optional(row['rough_pitch']),
        rounded_optional(row['base_freq']),
        rounded_optional(row['h1_mean']),
        frequency_to_note_name(row['h1_mean']),
        row['h1_count'],
    ]


def analyze_audio_file(audio_path, args):
    audio, sample_rate = librosa.load(str(audio_path), sr=None, mono=True)
    records, _, _ = compute_peak_records(audio, sample_rate)
    smooth_pitch_records(
        records,
        window_size=args.smooth_window,
        max_gap_seconds=args.max_gap,
        pitch_change_cents=args.pitch_change_cents,
    )
    sample_ranges = detect_sample_ranges(
        records,
        silence_db=args.sample_silence_db,
        min_silence_seconds=args.sample_min_silence,
    )
    sample_groups = []
    for start_index, end_index in sample_ranges:
        sample_records = records[start_index:end_index]
        if not sample_records:
            continue

        segments = detect_note_segments(
            sample_records,
            pitch_change_cents=args.pitch_change_cents,
            min_note_duration=args.min_note_duration,
        )
        if not segments:
            continue

        sample_groups.append((sample_records, segments))

    rows = []
    for sample_index, (sample_records, segments) in enumerate(sample_groups, start=1):
        sample_name = build_sample_name(audio_path, sample_index, len(sample_groups))
        rows.extend(analyze_segments(sample_records, segments, args.middle_ratio, sample_name))

    return rows


def detect_sample_ranges(records, silence_db=-55.0, min_silence_seconds=0.2):
    if not records:
        return []

    boundaries = []
    index = 0
    while index < len(records):
        if records[index]['volume'] >= silence_db:
            index += 1
            continue

        silence_start = index
        while index < len(records) and records[index]['volume'] < silence_db:
            index += 1
        silence_end = index

        if silence_start == 0 or silence_end == len(records):
            continue

        silence_duration = (
            records[silence_end - 1]['end_time'] -
            records[silence_start]['start_time']
        )
        if silence_duration >= min_silence_seconds:
            boundaries.append((silence_start + silence_end) // 2)

    ranges = []
    start = 0
    for boundary in boundaries:
        if boundary > start:
            ranges.append((start, boundary))
        start = boundary
    if start < len(records):
        ranges.append((start, len(records)))

    return ranges or [(0, len(records))]


def build_sample_name(audio_path, sample_index, sample_count):
    stem = audio_path.stem
    if sample_count <= 1:
        return stem
    return f"{stem}_{sample_index}"


def write_xlsx(output_path, rows):
    table = [get_output_headers()]
    table.extend(row_to_output_values(row) for row in rows)
    worksheet_xml = build_worksheet_xml(table)
    workbook_xml = build_workbook_xml()
    rels_xml = build_root_rels_xml()
    workbook_rels_xml = build_workbook_rels_xml()
    content_types_xml = build_content_types_xml()

    with zipfile.ZipFile(output_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', content_types_xml)
        archive.writestr('_rels/.rels', rels_xml)
        archive.writestr('xl/workbook.xml', workbook_xml)
        archive.writestr('xl/_rels/workbook.xml.rels', workbook_rels_xml)
        archive.writestr('xl/worksheets/sheet1.xml', worksheet_xml)


def build_worksheet_xml(table):
    rows_xml = []
    for row_index, row in enumerate(table, start=1):
        cells = []
        for col_index, value in enumerate(row, start=1):
            cell_ref = f"{column_name(col_index)}{row_index}"
            cells.append(build_cell_xml(cell_ref, value))
        rows_xml.append(f'<row r="{row_index}">{"".join(cells)}</row>')

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>'
        f'{"".join(rows_xml)}'
        '</sheetData>'
        '</worksheet>'
    )


def build_cell_xml(cell_ref, value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{cell_ref}"><v>{value}</v></c>'
    text = escape("" if value is None else str(value))
    return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def column_name(index):
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def build_workbook_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="pitch_analysis" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )


def build_root_rels_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        '</Relationships>'
    )


def build_workbook_rels_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )


def build_content_types_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )


def rounded_optional(value, decimals=3):
    if value is None:
        return ""
    return round(float(value), decimals)


def frequency_to_note_name(freq):
    if freq is None or freq <= 0:
        return ""

    midi_note = int(round(69 + 12 * math.log2(freq / 440.0)))
    note_name = NOTE_NAMES_SHARP[midi_note % 12]
    octave = midi_note // 12 - 1
    return f"{note_name}{octave}"


def frequency_deviation_cents(freq, target_freq):
    if freq <= 0 or target_freq <= 0:
        return 0
    return 1200 * math.log2(freq / target_freq)


def main():
    args = parse_args()
    audio_dir = Path(args.audio_dir)
    audio_files = iter_audio_files(audio_dir)
    if not audio_files:
        raise SystemExit(f"No audio files found in: {audio_dir}")

    all_rows = []
    for audio_path in audio_files:
        try:
            all_rows.extend(analyze_audio_file(audio_path, args))
        except Exception as exc:
            print(f"warning: failed to analyze {audio_path.name}: {exc}", file=sys.stderr)

    output_path = audio_dir / OUTPUT_FILE_NAME
    write_xlsx(output_path, all_rows)
    print(f"# analyzed_files={len(audio_files)} rows={len(all_rows)} output={output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
