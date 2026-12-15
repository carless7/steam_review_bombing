"""Offline test of radar.goals."""
import importlib.util
import unittest

HAS_PANDAS = importlib.util.find_spec("pandas") is not None
if HAS_PANDAS:
    from radar import goals


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class GoalTests(unittest.TestCase):
    def test_missing_missed_and_met_are_told_apart(self):
        saved = {"detection_summary": {"recall (causal)": 0.79}, "privacy_k_anonymity": {"smallest published class": 5},
                 "labels_agreement": {"reviews": 0}}
        t = goals.goals(saved.get).set_index("metric").state
        self.assertEqual(t["recall"], "NOT MET")
        self.assertEqual(t["smallest published class (k)"], "met")
        self.assertEqual(t["kappa between labelers (topic)"], "PENDING")      # saved, but with no double labels
        kappa = {"topic kappa": 0.6, "second labels confirmed as independent": False}
        state = lambda a: goals.goals({"labels_agreement": a}.get).set_index("metric").state["kappa between labelers (topic)"]
        self.assertEqual(state(kappa), "PENDING")                             # nobody confirmed how they were made
        self.assertEqual(state(kappa | {"second labels confirmed as independent": True}), "done")
        self.assertEqual(t["precision by hand (episodes)"], "PENDING")        # not saved at all


if __name__ == "__main__":
    unittest.main()
