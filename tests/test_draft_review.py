"""Focused offline review checks, also discoverable via pytest."""
import unittest

from backend.app.agents.draft_review import review_draft


def clean_draft(linkedin=85, blog=175):
    return {"instagram_post": "Visit Demo Bakery for New Year.",
            "linkedin_post": " ".join(["bakery"] * linkedin),
            "blog_article": " ".join(["neighborhood"] * blog),
            "brand_voice_used": "Friendly"}


class DraftReviewTests(unittest.TestCase):
    def test_bakery_regression(self):
        draft = {"instagram_post": "🎉 New Year's Sale! #HealthSustainability",
                 "linkedin_post": "We're offering a limited-time discount.",
                 "blog_article": "Our commitment to health and sustainability is reflected in our products."}
        model = {"approved": False, "notes": "Invented offers: None. Other material issues:"}
        result = review_draft(draft, model)
        self.assertFalse(result["approved"])
        self.assertEqual(result["model_review"], model)
        self.assertNotIn("Invented offers: None", result["notes"])
        reasons = " ".join(result["revision_reasons"])
        for term in ("Sale", "discount", "health", "sustainability", "80–150", "150–250"):
            self.assertIn(term, reasons)

    def test_conflicting_positive_verdict_is_overruled(self):
        for phrase in ("Get 20% off today", "#NewYearSale", "Free delivery", "#HealthSustainability",
                       "An eco-friendly bakery", "Our healthy cakes", "Sustainable sourcing"):
            with self.subTest(phrase=phrase):
                draft = {**clean_draft(), "instagram_post": phrase}
                result = review_draft(draft, {"approved": True})
                self.assertFalse(result["approved"])
                self.assertTrue(result["revision_reasons"])
                self.assertTrue(result["model_review"]["approved"])

    def test_only_the_confirmed_line_is_allowed(self):
        confirmed = "Get 10% off on January 1."
        draft = {**clean_draft(), "instagram_post": f"Welcome!\n{confirmed}"}
        self.assertTrue(review_draft(draft, {"approved": True}, confirmed)["approved"])
        for changed in ("Get 20% off on January 1.", confirmed + " Free delivery.", confirmed + "\nSale!"):
            draft["instagram_post"] = changed
            self.assertFalse(review_draft(draft, {"approved": True}, confirmed)["approved"])

    def test_word_count_boundaries(self):
        for li, blog, expected in [(80, 150, True), (150, 250, True), (79, 200, False),
                                   (151, 200, False), (100, 149, False), (100, 251, False)]:
            with self.subTest(linkedin=li, blog=blog):
                result = review_draft(clean_draft(li, blog), {"approved": True})
                self.assertEqual(result["approved"], expected)
                self.assertEqual(result["word_counts"], {"linkedin_post": li, "blog_article": blog})

    def test_model_rejection_cannot_be_overridden(self):
        result = review_draft(clean_draft(), {"approved": False, "notes": "Check the topic."})
        self.assertFalse(result["approved"])
        self.assertEqual(result["revision_reasons"], [])
        self.assertEqual(result["notes"], "Check the topic.")

    def test_promotional_goal_does_not_imply_a_sale(self):
        draft = {**clean_draft(), "instagram_post": "New Year promotion. Discover our local bakery. #NewYear2027"}
        result = review_draft(draft, {"approved": True})
        self.assertTrue(result["approved"])
        self.assertFalse(result["external_fact_check_performed"])
