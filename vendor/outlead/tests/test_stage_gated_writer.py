"""Offline checks for El Grande's Qwen paragraph gates."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from enrichment import llm_writer


SOURCE = ("Baker Roofing provides residential roof repair and roof replacement. "
          "The company serves homes throughout Manistee County and operates a local crew. "
          "Services include emergency storm repair, roof inspections, shingle replacement, "
          "and gutter repair. It also works on historic homes and new construction projects "
          "across several nearby townships. Business inquiries are handled through its website. "
          "The company owns an imaginary fleet of 19 trucks.")
LEAD = {
    "place_key": "test-roofing",
    "name": "Baker Roofing",
    "category": "Roofing contractor",
    "address": "Manistee County",
    "website": "https://example.test",
    "fit_reason": "Local roofing company",
}
SECTIONS = {
    "greeting": "Hello Baker Roofing team,",
    "business_intro": (
        "This is Matthew DeVall, Operator with All By DeVoll. We are a mobile mechanic "
        "service based in Manistee County. We also provide low-cost cleanouts, scheduled "
        "business trash pickup, scrap metal removal, construction debris removal, mobile "
        "mechanic service and vehicle maintenance, and commercial snow plowing."
    ),
    "research_intro": (
        "After reviewing your website, we believe your business could benefit from "
        "the following service options:"
    ),
    "tailored_benefit": (
        "For roofing contractors, scheduled business trash pickup could help keep "
        "roofing job sites clear and make routine cleanup easier when useful."
    ),
    "invitation": (
        "If you would like more information or a quote for these services, contact us "
        "by email at contact@allbydevoll.test or our website at https://allbydevoll.test."
    ),
    "closing": "Thank you for your time. Have a blessed day.",
}


def qwen_result(operation, source_text="{}"):
    section = operation.removeprefix("write_outreach_")
    if section != "tailored_benefit":
        return {"text": SECTIONS[section]}
    packet = __import__("json").loads(source_text)
    labels = {
        "cleanouts": "low-cost cleanouts",
        "routine_trash": "scheduled business trash pickup",
        "scrap_metal": "scrap metal removal",
        "construction_debris": "construction debris removal",
        "vehicle_maintenance": "mobile mechanic vehicle maintenance",
        "snow_removal": "commercial snow plowing",
    }
    services = [labels[item["id"]]
                for item in packet["controller_selected_service_recommendations"]]
    joined = " and ".join(services)
    return {"text": (
        f"For roofing contractors, {joined} could help keep roofing operations "
        "organized and support the work described on your website when useful."
    )}


class WriterStageGateTests(unittest.TestCase):
    def setUp(self):
        self.contact_patch = patch.dict(llm_writer.OUTREACH_IDENTITY, {
            "phone": "(231) 555-0100",
            "email": "contact@allbydevoll.test",
            "website": "allbydevoll.test",
        })
        self.contact_patch.start()

    def tearDown(self):
        self.contact_patch.stop()

    def test_sections_run_sequentially_and_save_only_after_all_pass(self):
        calls = []
        packets = []

        def fake_complete_json(**kwargs):
            calls.append(kwargs["operation"])
            packets.append(kwargs["source_text"])
            return qwen_result(kwargs["operation"], kwargs["source_text"])

        with patch.object(llm_writer, "complete_json", side_effect=fake_complete_json):
            output = llm_writer.compose_emails(LEAD, SOURCE)

        self.assertIsNotNone(output)
        self.assertEqual(len(calls), 3)  # Qwen supplies only the researched-benefit slot
        self.assertEqual(calls, ["write_outreach_tailored_benefit"] * 3)
        self.assertNotIn("imaginary fleet of 19 trucks", packets[0])
        draft = __import__("json").loads(output)
        self.assertTrue(llm_writer.validate_saved_draft(LEAD, draft, SOURCE))
        self.assertEqual(len(draft["steps"]), 3)
        self.assertEqual(draft["steps"][0]["sections"]["greeting"],
                         "Hello Baker Roofing,")
        self.assertIn("All By DeVoll", draft["steps"][0]["sections"]["business_intro"])
        self.assertIn("mobile mechanic", draft["steps"][0]["sections"]["business_intro"].lower())
        self.assertIn("After reviewing your website",
                      draft["steps"][0]["sections"]["research_intro"])
        self.assertEqual(draft["steps"][0]["sections"]["closing"],
                         "Thank you for your time. Have a blessed day.")
        invitation = draft["steps"][0]["sections"]["invitation"]
        self.assertIn("(231) 555-0100", invitation)
        self.assertIn("contact@allbydevoll.test", invitation)
        self.assertIn("https://allbydevoll.test", invitation)
        self.assertEqual(draft["steps"][0]["sections"]["tailored_benefit"],
                         SECTIONS["tailored_benefit"])
        self.assertIn("routine_trash", draft["steps"][0]["service_ids"])

    def test_phone_is_optional_and_email_website_remain_in_invitation(self):
        with patch.dict(llm_writer.OUTREACH_IDENTITY, {"phone": ""}):
            with patch.object(
                    llm_writer, "complete_json",
                    side_effect=lambda **kwargs: qwen_result(kwargs["operation"], kwargs["source_text"])):
                output = llm_writer.compose_emails(LEAD, SOURCE)

            self.assertIsNotNone(output)
            draft = __import__("json").loads(output)
            invitation = draft["steps"][0]["sections"]["invitation"]
            self.assertNotIn("phone", invitation.lower())
            self.assertIn("contact@allbydevoll.test", invitation)
            self.assertIn("https://allbydevoll.test", invitation)
            self.assertTrue(llm_writer.validate_saved_draft(LEAD, draft, SOURCE))

    def test_invalid_benefit_retries_with_exact_gate_feedback(self):
        calls = []
        prompts = []

        def fake_complete_json(**kwargs):
            calls.append(kwargs["operation"])
            prompts.append(kwargs["system_prompt"])
            return {"text": "The business may benefit."}

        failure = {}
        with patch.object(llm_writer, "complete_json", side_effect=fake_complete_json):
            output = llm_writer.compose_emails(LEAD, SOURCE, diagnostics=failure)

        self.assertIsNone(output)
        self.assertEqual(calls, ["write_outreach_tailored_benefit"] * 3)
        self.assertNotIn("REWRITE THE PARAGRAPH", prompts[0])
        self.assertIn("REWRITE THE PARAGRAPH", prompts[1])
        self.assertEqual(failure["section"], "tailored_benefit")
        self.assertIn("word count", failure["reason"])
        self.assertEqual(failure["attempt"], 3)

    def test_property_holding_company_gets_operations_based_service_fits(self):
        lead = {**LEAD, "name": "Tommy General Company",
                "category": "Holding company",
                "fit_reason": "Portfolio company with commercial property operations"}
        site = ("Tommy General Company is a holding company with a portfolio of operating "
                "businesses and commercial properties. The company owns and manages facilities "
                "used by its subsidiaries, including shared offices and service locations. "
                "Its website lists its business divisions, leadership, and contact details. "
                "The company describes its long-term ownership of local operating businesses.")
        research = llm_writer._make_research(lead, site)
        self.assertIsNotNone(research)
        ids = [item["service_id"] for item in research["service_matches"]]
        self.assertIn("routine_trash", ids)
        self.assertIn("snow_removal", ids)
        self.assertTrue(all("possible fit" in item["reason"] or
                            "If " in item["reason"]
                            for item in research["service_matches"]))

    def test_industrial_site_maps_operations_to_scrap_without_claiming_need(self):
        lead = {**LEAD, "category": "Metal fabrication and manufacturing"}
        site = ("The company manufactures metal components and operates a fabrication "
                "shop with welding, machining, and production capabilities. Its team builds "
                "custom steel assemblies for industrial customers. The website describes "
                "its services, capabilities, and local facility. Contact the company for "
                "information about its fabrication work.")
        research = llm_writer._make_research(lead, site)
        self.assertIsNotNone(research)
        scrap = next(item for item in research["service_matches"]
                     if item["service_id"] == "scrap_metal")
        self.assertIn("possible fit", scrap["reason"])
        self.assertNotIn("needs scrap", scrap["reason"].lower())

    def test_long_collapsed_site_text_is_split_into_verified_quotes(self):
        lead = {**LEAD, "name": "Tommy General Company",
                "category": "Holding company"}
        site = ("Tommy General Company is a holding company with operating businesses "
                "and commercial properties " * 18).strip()
        research = llm_writer._make_research(lead, site)
        self.assertIsNotNone(research)
        quotes = [fact["quote"] for fact in research["facts"]]
        self.assertTrue(quotes)
        self.assertTrue(all(len(quote) <= 300 for quote in quotes))
        self.assertTrue(all(quote in " ".join(site.split()) for quote in quotes))
        self.assertIn("snow_removal",
                      [item["service_id"] for item in research["service_matches"]])

    def test_short_readable_site_text_uses_business_category(self):
        lead = {**LEAD, "name": "Tommy General Company",
                "category": "Holding company"}
        site = "Tommy General Company"
        research = llm_writer._make_research(lead, site)
        self.assertIsNotNone(research)
        self.assertEqual(research["facts"][0]["quote"], site)
        self.assertIn("routine_trash",
                      [item["service_id"] for item in research["service_matches"]])

    def test_unclassified_readable_business_is_not_rejected(self):
        lead = {**LEAD, "category": "Local organization", "fit_reason": "Unknown"}
        neutral = ("The organization shares information about its history, current leadership, "
                   "and general values. Its website explains how visitors can find opening "
                   "details, contact information, and recent announcements. The organization "
                   "does not identify an operational category in the available public text.")
        research = llm_writer._make_research(lead, neutral)
        self.assertIsNotNone(research)
        ids = [item["service_id"] for item in research["service_matches"]]
        self.assertEqual(ids, ["routine_trash", "cleanouts", "snow_removal"])
        self.assertTrue(all("If " in item["reason"] for item in research["service_matches"]))


if __name__ == "__main__":
    unittest.main()
