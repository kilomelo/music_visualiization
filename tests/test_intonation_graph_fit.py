import math
import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio_analyse"))
import intonation_graph_fit as fit  # noqa: E402


def equal_tempered_frequency(note_name, offset_cents=0.0):
    semitone = fit.semitone_from_a4(note_name)
    return 440.0 * 2 ** ((100.0 * semitone + offset_cents) / 1200.0)


def make_row(sample_name, note_index, note_name, offset_cents=0.0):
    return {
        "sample_name": sample_name,
        "note": note_index,
        "note_name": note_name,
        "h1_mean_hz": equal_tempered_frequency(note_name, offset_cents),
    }


class IntonationGraphFitTest(unittest.TestCase):
    def test_note_parser(self):
        cases = {
            "A4": 0,
            "A#4": 1,
            "Bb4": 1,
            "B4": 2,
            "C5": 3,
            "G#4": -1,
            "Ab4": -1,
            "G4": -2,
            "D4": -7,
        }
        for note_name, expected in cases.items():
            with self.subTest(note_name=note_name):
                self.assertEqual(fit.semitone_from_a4(note_name), expected)

    def test_file_level_pair_observation_is_one_row_per_file(self):
        rows = [
            make_row("AD.wav", 1, "A4"),
            make_row("AD.wav", 2, "D4"),
            make_row("AD.wav", 3, "A4"),
            make_row("AD.wav", 4, "D4"),
            make_row("AD.wav", 5, "A4"),
            make_row("AD.wav", 6, "D4"),
        ]

        observations, rejected = fit.build_pair_observations(rows)

        self.assertEqual(rejected, [])
        self.assertEqual(len(observations), 1)
        observation = observations[0]
        self.assertEqual(observation["note_i"], "D4")
        self.assertEqual(observation["note_j"], "A4")
        self.assertEqual(observation["count_i"], 3)
        self.assertEqual(observation["count_j"], 3)
        self.assertEqual(observation["sequence_type"], "jijiji")
        self.assertTrue(observation["alternation_ok"])
        self.assertAlmostEqual(observation["residual_cents"], 0.0, places=6)

    def test_multiple_files_for_same_pair_are_summarized_as_one_edge(self):
        rows = []
        for file_index, residual_cents in enumerate((1.0, 3.0), start=1):
            d4_freq = equal_tempered_frequency("D4")
            a4_freq = d4_freq * 2 ** ((700.0 + residual_cents) / 1200.0)
            rows.extend([
                {"sample_name": f"AD{file_index}", "note": 1, "note_name": "A4", "h1_mean_hz": a4_freq},
                {"sample_name": f"AD{file_index}", "note": 2, "note_name": "D4", "h1_mean_hz": d4_freq},
                {"sample_name": f"AD{file_index}", "note": 3, "note_name": "A4", "h1_mean_hz": a4_freq},
                {"sample_name": f"AD{file_index}", "note": 4, "note_name": "D4", "h1_mean_hz": d4_freq},
            ])

        observations, rejected = fit.build_pair_observations(rows)
        summaries = fit.summarize_pair_observations(
            observations,
            weight_mode="pair_se",
            min_se_cents=1.0,
            default_se_cents=5.0,
        )

        self.assertEqual(rejected, [])
        self.assertEqual(len(observations), 2)
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertEqual(summary["note_i"], "D4")
        self.assertEqual(summary["note_j"], "A4")
        self.assertEqual(summary["n_observations"], 2)
        self.assertAlmostEqual(summary["mean_residual_cents"], 2.0, places=6)
        self.assertAlmostEqual(summary["std_residual_cents"], math.sqrt(2.0), places=6)
        self.assertAlmostEqual(summary["se_residual_cents"], 1.0, places=6)
        self.assertAlmostEqual(summary["weight"], 1.0, places=6)

    def test_graph_connectivity_reports_notes_not_connected_to_anchor(self):
        summaries = [{
            "note_i": "F4",
            "note_j": "G4",
            "mean_residual_cents": 2.0,
            "weight": 1.0,
        }]
        notes = ["F4", "G4"]

        with self.assertRaises(fit.ConnectivityError) as context:
            fit.validate_graph_connected(notes, summaries, "A4")

        self.assertEqual(context.exception.disconnected_notes, ["F4", "G4"])

    def test_wls_sanity_check_estimates_offset_direction(self):
        summaries = [
            {
                "note_i": "G4",
                "note_j": "A4",
                "mean_residual_cents": -5.0,
                "weight": 1.0,
            },
            {
                "note_i": "F4",
                "note_j": "A4",
                "mean_residual_cents": 3.0,
                "weight": 1.0,
            },
        ]

        offsets, standard_errors, _ = fit.solve_weighted_least_squares(summaries, "A4")

        self.assertAlmostEqual(offsets["A4"], 0.0, places=6)
        self.assertAlmostEqual(offsets["G4"], 5.0, places=6)
        self.assertAlmostEqual(offsets["F4"], -3.0, places=6)
        self.assertAlmostEqual(standard_errors["A4"], 0.0, places=6)
        self.assertAlmostEqual(standard_errors["G4"], 1.0, places=6)
        self.assertAlmostEqual(standard_errors["F4"], 1.0, places=6)
        for summary in summaries:
            self.assertIsNotNone(summary["model_predicted_residual_cents"])
            self.assertAlmostEqual(summary["model_residual_error_cents"], 0.0, places=6)

    def test_note_offsets_include_standard_error_and_ci(self):
        rows = fit.build_note_offsets(
            ["G4", "A4"],
            {"G4": 5.0, "A4": 0.0},
            {"G4": 2.0, "A4": 0.0},
            "A4",
        )

        g4_row = next(row for row in rows if row["note_name"] == "G4")
        self.assertAlmostEqual(g4_row["standard_error_cents"], 2.0, places=6)
        self.assertAlmostEqual(g4_row["ci95_low_cents"], 1.08, places=6)
        self.assertAlmostEqual(g4_row["ci95_high_cents"], 8.92, places=6)

    def test_pair_risk_flags(self):
        summaries = [{
            "n_observations": 1,
            "n_files_starting_with_i": 1,
            "n_files_starting_with_j": 0,
            "model_residual_error_cents": -12.5,
        }]

        fit.apply_pair_risk_flags(
            summaries,
            high_error_cents=10.0,
            min_pair_observations=2,
        )

        summary = summaries[0]
        self.assertAlmostEqual(summary["abs_model_residual_error_cents"], 12.5, places=6)
        self.assertTrue(summary["is_high_error_pair"])
        self.assertTrue(summary["is_low_observation_count"])
        self.assertTrue(summary["is_unbalanced_sequence"])

    def test_legacy_file_name_column_is_still_accepted(self):
        rows = [
            {"file_name": "legacy.wav", "note": 1, "note_name": "A4", "h1_mean_hz": equal_tempered_frequency("A4")},
            {"file_name": "legacy.wav", "note": 2, "note_name": "D4", "h1_mean_hz": equal_tempered_frequency("D4")},
        ]

        observations, rejected = fit.build_pair_observations(rows)

        self.assertEqual(rejected, [])
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0]["sample_name"], "legacy.wav")


if __name__ == "__main__":
    unittest.main()
