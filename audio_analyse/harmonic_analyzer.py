# harmonic_analyzer.py
import math
from collections import defaultdict

import numpy as np

from config import HARMONIC_ANALYSIS_PARAMS


class HarmonicAnalyzer:
    """Analyze stable harmonic frequencies from peak history."""

    def __init__(self, params=None):
        self.params = dict(HARMONIC_ANALYSIS_PARAMS)
        if params:
            self.params.update(params)

    def analyze(self, peak_history, start_time, end_time):
        if end_time <= start_time:
            raise ValueError("End time must be greater than start time")

        buckets = defaultdict(list)
        frame_count = 0
        accepted_frame_count = 0
        records = []

        for record in peak_history:
            current_time = record.get('time', 0)
            if current_time < start_time or current_time > end_time:
                continue

            frame_count += 1
            if record.get('volume', -np.inf) < self.params['min_volume_db']:
                continue

            records.append(record)

        base_freq = self._estimate_base_frequency(records)
        if not base_freq:
            results = self._summarize_buckets(buckets)
            return {
                'start_time': start_time,
                'end_time': end_time,
                'frame_count': frame_count,
                'accepted_frame_count': accepted_frame_count,
                'base_freq': None,
                'results': results,
            }

        for record in records:
            matches = self._match_frame_peaks(record.get('peaks', []), base_freq)
            if not matches:
                continue

            accepted_frame_count += 1
            for harmonic, match in matches.items():
                buckets[harmonic].append(match)

        results = self._summarize_buckets(buckets)
        return {
            'start_time': start_time,
            'end_time': end_time,
            'frame_count': frame_count,
            'accepted_frame_count': accepted_frame_count,
            'base_freq': base_freq,
            'results': results,
        }

    def _estimate_base_frequency(self, records):
        clusters = self._cluster_peak_frequencies(records)
        if not clusters:
            return None

        stable_clusters = [
            cluster for cluster in clusters
            if cluster['frame_count'] >= self.params['min_samples']
        ]
        if not stable_clusters:
            return None

        max_support = max(cluster['frame_count'] for cluster in stable_clusters)
        support_threshold = max(
            self.params['min_samples'],
            int(np.ceil(max_support * self.params['base_support_ratio']))
        )
        base_candidates = [
            cluster for cluster in stable_clusters
            if cluster['frame_count'] >= support_threshold
        ]
        if not base_candidates:
            base_candidates = stable_clusters

        base_cluster = min(base_candidates, key=lambda cluster: cluster['mean_freq'])
        return base_cluster['mean_freq']

    def _cluster_peak_frequencies(self, records):
        clusters = []
        for frame_index, record in enumerate(records):
            for freq, db in self._get_valid_peaks(record.get('peaks', [])):
                self._add_peak_to_cluster(clusters, freq, db, frame_index)

        summaries = []
        for cluster in clusters:
            freqs = np.array(cluster['freqs'], dtype=float)
            summaries.append({
                'mean_freq': float(np.mean(self._trim_values(freqs))),
                'frame_count': len(cluster['frames']),
                'sample_count': len(cluster['freqs']),
                'mean_db': float(np.mean(cluster['dbs'])),
            })
        return summaries

    def _add_peak_to_cluster(self, clusters, freq, db, frame_index):
        best_cluster = None
        best_cents = None
        for cluster in clusters:
            center = float(np.median(cluster['freqs']))
            cents = abs(self._frequency_deviation_cents(freq, center))
            if cents > self.params['cents_tolerance']:
                continue
            if best_cents is None or cents < best_cents:
                best_cents = cents
                best_cluster = cluster

        if best_cluster is None:
            clusters.append({
                'freqs': [freq],
                'dbs': [db],
                'frames': {frame_index},
            })
            return

        best_cluster['freqs'].append(freq)
        best_cluster['dbs'].append(db)
        best_cluster['frames'].add(frame_index)

    def _match_frame_peaks(self, peaks, base_freq):
        valid_peaks = self._get_valid_peaks(peaks)
        if not valid_peaks:
            return {}

        return self._match_against_f0(valid_peaks, base_freq)

    def _get_valid_peaks(self, peaks):
        valid_peaks = [
            (float(freq), float(db))
            for freq, db in peaks
            if freq and freq > 0 and np.isfinite(freq)
        ]
        return sorted(valid_peaks, key=lambda peak: peak[0])

    def _match_against_f0(self, peaks, f0):
        matches = {}
        for harmonic in range(1, self.params['max_harmonic'] + 1):
            target_freq = f0 * harmonic
            best_peak = None
            best_abs_cents = None

            for freq, db in peaks:
                cents = self._frequency_deviation_cents(freq, target_freq)
                abs_cents = abs(cents)
                if abs_cents > self.params['cents_tolerance']:
                    continue
                if best_abs_cents is None or abs_cents < best_abs_cents:
                    best_abs_cents = abs_cents
                    best_peak = {
                        'freq': freq,
                        'db': db,
                        'cents': cents,
                    }

            if best_peak:
                matches[harmonic] = best_peak

        return matches

    def _summarize_buckets(self, buckets):
        base_mean = None
        summaries = []

        for harmonic in range(1, self.params['max_harmonic'] + 1):
            samples = buckets.get(harmonic, [])
            freqs = np.array([sample['freq'] for sample in samples], dtype=float)
            if len(freqs) == 0:
                summary = {
                    'harmonic': harmonic,
                    'mean_freq': None,
                    'std_freq': None,
                    'sample_count': 0,
                    'ratio': None,
                    'deviation_cents': None,
                    'is_reliable': False,
                }
            else:
                trimmed = self._trim_values(freqs)
                mean_freq = float(np.mean(trimmed))
                std_freq = float(np.std(trimmed))
                if harmonic == 1:
                    base_mean = mean_freq
                summary = {
                    'harmonic': harmonic,
                    'mean_freq': mean_freq,
                    'std_freq': std_freq,
                    'sample_count': int(len(freqs)),
                    'ratio': None,
                    'deviation_cents': None,
                    'is_reliable': len(freqs) >= self.params['min_samples'],
                }
            summaries.append(summary)

        if base_mean:
            for summary in summaries:
                mean_freq = summary['mean_freq']
                harmonic = summary['harmonic']
                if mean_freq:
                    summary['ratio'] = mean_freq / base_mean
                    summary['deviation_cents'] = self._frequency_deviation_cents(
                        mean_freq,
                        base_mean * harmonic
                    )

        return summaries

    def _trim_values(self, values):
        trim_ratio = self.params['trim_ratio']
        if trim_ratio <= 0 or len(values) < 3:
            return values

        sorted_values = np.sort(values)
        trim_count = int(len(sorted_values) * trim_ratio)
        if trim_count == 0 or trim_count * 2 >= len(sorted_values):
            return sorted_values
        return sorted_values[trim_count:-trim_count]

    @staticmethod
    def _frequency_deviation_cents(freq, target_freq):
        if freq <= 0 or target_freq <= 0:
            return 0
        return 1200 * math.log2(freq / target_freq)
