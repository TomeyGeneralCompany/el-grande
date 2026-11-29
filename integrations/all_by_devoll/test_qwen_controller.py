"""Stage-gating, checkpoint, and schema checks for the local Qwen controller."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import qwen_controller as controller


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "controller.sqlite3"
        self.db_patch = patch.object(controller, "DB_PATH", self.db)
        self.db_patch.start()
        controller.init_db()

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()

    def test_reads_chunks_then_writes_one_paragraph_per_gate(self):
        schema = {"type": "object", "properties": {"body": {
            "type": "string", "minLength": 1}}, "required": ["body"],
            "additionalProperties": False}
        request = controller.TaskRequest(
            task_id="test:chunk-gates", service="outlead", operation="draft",
            system_prompt="Write only from the provided source.",
            source_text="A" * (controller.READ_CHUNK_CHARS + 1),
            output_schema=schema, paragraph_plan={"/body": {
                "count": 2, "min_words": 1, "max_words": 10}})
        calls = []

        def fake_infer(system, user, active_schema, max_tokens):
            calls.append((system, user, active_schema, max_tokens))
            if "READ stage" in system:
                return {"notes": "Source fact from current chunk."}
            return {"value": "A verified short paragraph."}

        with patch.object(controller, "_infer", side_effect=fake_infer):
            result = controller.QwenController().run(request)

        self.assertEqual(result["stage"], "COMPLETE")
        self.assertEqual(result["result"]["body"],
                         "A verified short paragraph.\n\nA verified short paragraph.")
        self.assertEqual(len(calls), 4)
        self.assertEqual(sum("READ stage" in call[0] for call in calls), 2)
        self.assertEqual(sum("WRITE stage" in call[0] for call in calls), 2)

    def test_rejects_output_schema_violation(self):
        schema = {"type": "object", "properties": {"answer": {
            "type": "string", "minLength": 3}}, "required": ["answer"],
            "additionalProperties": False}
        request = controller.TaskRequest(
            task_id="test:schema", service="el_grande", operation="estimate",
            system_prompt="", source_text="", output_schema=schema)
        def invalid_infer(system, user, active_schema, max_tokens):
            self.assertFalse(controller._valid_value({"value": "x"}, active_schema))
            raise controller.ControllerError("active stage schema rejected output")

        with patch.object(controller, "_infer", side_effect=invalid_infer):
            with self.assertRaises(controller.ControllerError):
                controller.QwenController().run(request)
        state = controller.QwenController().status(request.task_id)
        self.assertEqual(state["stage"], "WRITE")
        self.assertEqual(state["unit_cursor"], 0)


if __name__ == "__main__":
    unittest.main()
