import unittest
from gemini_quota import parse_usage
def wrap(groups):return {"command":{"data":{"groups":groups}}}
def group(name,*buckets):return {"name":name,"buckets":list(buckets)}
class GeminiQuotaTest(unittest.TestCase):
    def test_separate_group_and_exact_threshold(self):
        d=wrap([group("Other Models",{"remaining_fraction":.02}),group("Gemini Models",{"remaining_fraction":.2683112,"window":"weekly","reset_time":"2026-12-29T20:52:17Z"},{"remaining_fraction":.55})])
        q=parse_usage(d);self.assertEqual(q["remaining_pct"],26.8);self.assertFalse(q["ready"]);self.assertEqual(q["window"],"weekly");self.assertEqual(q["reset_at"],"2026-12-29T20:52:17+00:00")
        q=parse_usage(wrap([group("Gemini Models",{"remaining_fraction":.2997})]));self.assertEqual(q["remaining_pct"],30.0);self.assertFalse(q["ready"])
    def test_other_model_does_not_block_gemini(self):
        self.assertTrue(parse_usage(wrap([group("Claude",{"remaining_fraction":.01}),group("Gemini Models",{"remaining_fraction":.45})]))["ready"])
    def test_missing_gemini_fail_closed(self):
        self.assertIsNone(parse_usage(wrap([group("Other",{"remaining_fraction":.9})])))
if __name__=="__main__":unittest.main()
