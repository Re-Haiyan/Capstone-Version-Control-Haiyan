"""The served pipeline follows the diagram:

Product reviews -> one XLM-R model (initial label) -> category-specific
interpretation (decides the counted label) -> independent hazard detection
-> final product conclusion.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/sentiment-analysis"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from defaketive_sentiment import category_context as cc  # noqa: E402
from defaketive_sentiment.praise_gate import REVISION, make_reader  # noqa: E402
from defaketive_sentiment.registry import load_model  # noqa: E402

DEFECT_REVIEWS = [
    ("Bluetooth Headset", "pero kapag sa gaming di ko siya recommend kasi mali yung left and right niya", 3),
    ("Bluetooth Earbuds", "3 stars only because it easily looses its connection to the phone when covered by your hand.", 3),
    ("USB Ceiling Fan", "Nasira after 2 days, ayaw na umandar.", 1),
    ("Phone Charger", "Great charger, but it sparked and burned my hand.", 5),
]


class OneXlmrCallPerReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model()

    def test_hazard_detection_never_asks_xlmr(self):
        self.assertEqual(getattr(self.model.tagger.sentiment_label, "revision", None), REVISION)
        self.assertIn(REVISION, self.model.model_version)
        real = self.model.sentiment.analyze
        for title, text, rating in DEFECT_REVIEWS:
            with self.subTest(text=text):
                with mock.patch.object(self.model.sentiment, "analyze", side_effect=real) as spy:
                    self.model.analyze(text, rating, listing={"name": title})
                self.assertEqual(spy.call_count, 1)  # the review-level label only

    def test_hazard_flags_do_not_depend_on_the_sentiment_label(self):
        for title, text, rating in DEFECT_REVIEWS:
            with self.subTest(text=text):
                outputs = []
                for label in ("positive", "neutral", "negative"):
                    fixed = {"label": label, "classifier": {"probabilities": {label: 1.0}}}
                    with mock.patch.object(self.model.sentiment, "analyze", return_value=fixed):
                        a = self.model.analyze(text, rating, listing={"name": title})
                    outputs.append((a["review_tags"], a.get("review_extra_tags"), a["review_evidence"]))
                self.assertEqual(outputs[0], outputs[1])
                self.assertEqual(outputs[1], outputs[2])


class CategoryInterpretationDecides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model()

    def analyze_as(self, initial, text, title):
        fixed = {"label": initial, "classifier": {"probabilities": {initial: 1.0}}}
        with mock.patch.object(self.model.sentiment, "analyze", return_value=fixed):
            return self.model.analyze(text, 3, listing={"name": title})

    def test_category_phrase_sets_counted_label_and_keeps_initial(self):
        a = self.analyze_as("neutral", "Sobrang nipis ng tela, see through.", "Cotton T-shirt")
        self.assertEqual(a["label"], "negative")
        self.assertEqual(a["sentiment"]["label"], "negative")
        self.assertEqual(a["sentiment"]["initial_label"], "neutral")
        self.assertEqual(a["sentiment"]["category_adjusted_from"], "neutral")
        ctx = a["sentiment"]["category_context"]
        self.assertTrue(ctx["used_for_decision"])
        self.assertEqual(ctx["decision_revision"], cc.DECISION_REVISION)

    def test_contrast_and_no_signal_keep_the_initial_label(self):
        for text, title in (("Strong airflow but the fan keeps shutting off while plugged in.", "USB Ceiling Fan"),
                            ("Dumating na po, salamat.", "Cotton T-shirt")):
            with self.subTest(text=text):
                a = self.analyze_as("neutral", text, title)
                self.assertEqual(a["label"], "neutral")
                self.assertNotIn("category_adjusted_from", a["sentiment"])
                self.assertFalse(a["sentiment"]["category_context"]["used_for_decision"])

    def test_rollback_switch_restores_audit_only(self):
        with mock.patch.object(cc, "DECISION_OFF", True):
            a = self.analyze_as("neutral", "Sobrang nipis ng tela, see through.", "Cotton T-shirt")
        self.assertEqual(a["label"], "neutral")
        self.assertFalse(a["sentiment"]["category_context"]["used_for_decision"])


class PraiseGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.read = staticmethod(make_reader())

    def test_plain_praise(self):
        for text in ("No issues so far, works great.", "walang problema, maganda", "Not bad, when plugged",
                     "The quality is commendable, the material of the keyboard looks sturdy enough.",
                     "Isa itong mahusay na wireless microphone para sa araw-araw na paggamit.",
                     "Gumagana sa powerbank magdamag, hindi maingay at walang usok.",
                     "charges my phone quickly"):
            with self.subTest(text=text):
                self.assertEqual(self.read(text), "positive")

    def test_complaints_are_not_praise(self):
        for text in ("pero kapag sa gaming di ko siya recommend kasi mali yung left and right",
                     "3 stars only because the headset is too small, and it easily looses its connection",
                     "so minsan di pala nag charge kasi di masyadong pumasok.",
                     "just a regular slow charging junk..", "Hindi gumagana yung isang side.",
                     "battery drains fast", "Mabilis malowbat.",
                     "Quality: was okay Effectiveness: it clings to my patches :("):
            with self.subTest(text=text):
                self.assertEqual(self.read(text), "neutral")


if __name__ == "__main__":
    unittest.main()
