"""Stage-gating, checkpoint, and schema checks for the local Qwen controller."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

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
            source_text="A" * (controller.READ_CHUNK_BYTES + 1),
            output_schema=schema, paragraph_plan={"/body": {
                "count": 2, "min_words": 1, "max_words": 10}})
        calls = []

        def fake_infer(system, user, active_schema, max_tokens):
            calls.append((system, user, active_schema, max_tokens))
            if "READ stage" in system:
                import re
                chunk = user.split("Source chunk ", 1)[1].split("\n", 1)[1]
                quote = chunk[:min(80, len(chunk))]
                return {"facts": [{"quote": quote, "fact": "Source fact from current chunk."}]}
            evidence_ids = active_schema["properties"]["evidence"]["items"].get("enum", [])
            return {"value": "A verified short paragraph.", "evidence": evidence_ids[:1]}

        with patch.object(controller, "_infer", side_effect=fake_infer):
            result = controller.QwenController().run(request)

        self.assertEqual(result["stage"], "COMPLETE")
        self.assertEqual(result["result"]["body"],
                         "A verified short paragraph.\n\nA verified short paragraph.")
        self.assertEqual(len(calls), 4)
        self.assertEqual(sum("READ stage" in call[0] for call in calls), 2)
        self.assertEqual(sum("WRITE stage" in call[0] for call in calls), 2)
        self.assertTrue(all('"quote"' in call[1] for call in calls if "WRITE stage" in call[0]))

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

    def test_exact_quote_gate_keeps_read_cursor_on_bad_evidence(self):
        request = controller.TaskRequest(
            task_id="test:bad-quote", service="el_grande", operation="estimate",
            system_prompt="", source_text="Customer reports a grinding noise.",
            output_schema={"type":"object","properties":{"answer":{"type":"string"}},
                           "required":["answer"],"additionalProperties":False})
        with patch.object(controller, "_infer", return_value={"facts":[{
                "quote":"This is not in the source.","fact":"unsupported"}]}):
            with self.assertRaisesRegex(controller.ControllerError, "exact-source"):
                controller.QwenController().run(request)
        state = controller.QwenController().status(request.task_id)
        self.assertEqual(state["stage"], "READ")
        self.assertEqual(state["read_cursor"], 0)

    def test_evidence_id_gate_keeps_write_cursor_on_unreferenced_output(self):
        schema = {"type":"object","properties":{"answer":{"type":"string"}},
                  "required":["answer"],"additionalProperties":False}
        request = controller.TaskRequest(
            task_id="test:missing-citation", service="el_grande", operation="estimate",
            system_prompt="", source_text="The vehicle makes a grinding noise.", output_schema=schema)
        def fake_infer(system, user, active_schema, max_tokens):
            if "READ stage" in system:
                chunk = user.split("\n", 1)[1]
                return {"facts":[{"quote":chunk,"fact":"Vehicle makes a grinding noise."}]}
            return {"value":"The source describes a grinding noise.","evidence":[]}

        with patch.object(controller, "_infer", side_effect=fake_infer):
            with self.assertRaisesRegex(controller.ControllerError, "evidence gate"):
                controller.QwenController().run(request)
        state = controller.QwenController().status(request.task_id)
        self.assertEqual(state["stage"], "BLOCKED")
        self.assertEqual(state["unit_cursor"], 0)

    def test_paragraph_gate_rejects_multiple_paragraphs_in_one_unit(self):
        request = controller.TaskRequest(
            task_id="test:one-paragraph", service="outlead", operation="draft",
            system_prompt="", source_text="The customer asked about a service visit.",
            output_schema={"type":"object","properties":{"body":{"type":"string"}},
                           "required":["body"],"additionalProperties":False},
            paragraph_plan={"/body":{"count":2,"min_words":1,"max_words":20}})
        def fake_infer(system, user, active_schema, max_tokens):
            if "READ stage" in system:
                quote = user.split("\n", 1)[1]
                return {"facts":[{"quote":quote,"fact":"Customer asked about a service visit."}]}
            evidence_ids = active_schema["properties"]["evidence"]["items"]["enum"]
            return {"value":"First paragraph.\n\nSecond paragraph.","evidence":evidence_ids[:1]}

        with patch.object(controller, "_infer", side_effect=fake_infer):
            with self.assertRaisesRegex(controller.ControllerError, "multiple paragraphs"):
                controller.QwenController().run(request)
        state = controller.QwenController().status(request.task_id)
        self.assertEqual(state["unit_cursor"], 0)

    def test_chunks_respect_utf8_byte_limit_without_losing_characters(self):
        source = "é🙂" * 5000
        chunks = controller._chunks(source)
        self.assertEqual("".join(chunks), source)
        self.assertTrue(all(len(chunk.encode("utf-8")) <= controller.READ_CHUNK_BYTES for chunk in chunks))

    def test_prompt_budget_rejects_overflow_before_network_call(self):
        with patch.object(controller, "NUM_CTX", 512), patch.object(controller.urllib.request, "urlopen") as urlopen:
            with self.assertRaisesRegex(controller.ControllerError, "context budget"):
                controller._infer("system", "x" * 300, {"type":"object"}, 300)
        urlopen.assert_not_called()

    def test_inference_sends_explicit_context_and_predict_limits(self):
        payload = {"message":{"content":"{\"answer\":\"ok\"}"}}
        schema = {"type":"object","properties":{"answer":{"type":"string"}},
                  "required":["answer"],"additionalProperties":False}
        with patch.object(controller, "_ollama_endpoint", return_value="http://127.0.0.1:11434/api/chat"), \
             patch.object(controller.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(payload).encode())) as urlopen:
            self.assertEqual(controller._infer("system", "user", schema, 100), {"answer":"ok"})
        sent = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(sent["options"]["num_ctx"], controller.NUM_CTX)
        self.assertEqual(sent["options"]["num_predict"], 100)
        self.assertEqual(sent["options"]["num_thread"], controller.NUM_THREADS)

    def test_older_ollama_schema_rejection_retries_in_json_mode(self):
        schema = {"type":"object","properties":{"answer":{"type":"string","minLength":2}},
                  "required":["answer"],"additionalProperties":False}
        rejected_schema = HTTPError(
            "http://127.0.0.1:11434/api/chat", 422, "Unprocessable Entity", {},
            io.BytesIO(b'{"error":"invalid format: expected json"}'))
        class Response(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *_):
                self.close()

        response = Response(b'{"message":{"content":"{\\"answer\\":\\"ok\\"}"}}')
        with patch.object(controller, "_ollama_endpoint",
                           return_value="http://127.0.0.1:11434/api/chat"), \
             patch.object(controller.urllib.request, "urlopen",
                          side_effect=[rejected_schema, response]) as urlopen:
            self.assertEqual(controller._infer("system", "user", schema, 100),
                             {"answer": "ok"})

        self.assertEqual(urlopen.call_count, 2)
        first = json.loads(urlopen.call_args_list[0].args[0].data)
        retry = json.loads(urlopen.call_args_list[1].args[0].data)
        self.assertEqual(first["format"], schema)
        self.assertEqual(retry["format"], "json")
        self.assertIn('"minLength":2', retry["messages"][0]["content"])

    def test_noncompatibility_ollama_http_error_exposes_status_and_body(self):
        error = HTTPError(
            "http://127.0.0.1:11434/api/chat", 500, "Server Error", {},
            io.BytesIO(b'{"error":"model runner exited"}'))
        schema = {"type":"object","properties":{"answer":{"type":"string"}},
                  "required":["answer"],"additionalProperties":False}
        with patch.object(controller, "_ollama_endpoint",
                           return_value="http://127.0.0.1:11434/api/chat"), \
             patch.object(controller.urllib.request, "urlopen", side_effect=error):
            with self.assertRaisesRegex(controller.TransientControllerError,
                                         r"HTTP 500.*model runner exited"):
                controller._infer("system", "user", schema, 100)

    def test_anyof_schema_is_supported_for_nullable_fields(self):
        schema = {"type":"object","properties":{"subject":{"anyOf":[
            {"type":"string","minLength":1},{"type":"null"}]}},
            "required":["subject"],"additionalProperties":False}
        controller._validate_schema_shape(schema)
        self.assertTrue(controller._valid_value({"subject": None}, schema))
        self.assertTrue(controller._valid_value({"subject": "hello"}, schema))
        normalized = controller._ollama_schema(schema)
        self.assertEqual(normalized["properties"]["subject"]["type"], ["string", "null"])
        self.assertTrue(controller._valid_value({"subject": None}, normalized))



class ControllerServerSecurityTests(unittest.TestCase):
    def test_defaults_to_loopback_bind(self):
        import importlib
        import os
        import qwen_controller_server as server

        saved = os.environ.pop("EL_GRANDE_CONTROLLER_BIND", None)
        try:
            importlib.reload(server)
            self.assertEqual(server.BIND, "127.0.0.1")
        finally:
            if saved is not None:
                os.environ["EL_GRANDE_CONTROLLER_BIND"] = saved
            importlib.reload(server)

    def test_authorized_requires_valid_bearer_token_and_local_or_private_peer(self):
        import qwen_controller_server as server

        token = "a" * 40
        handler = server.Handler.__new__(server.Handler)
        handler.client_address = ("127.0.0.1", 54321)

        with patch.object(server, "TOKEN", token):
            handler.headers = {"Authorization": "Bearer " + token}
            self.assertTrue(handler._authorized())

            handler.headers = {"Authorization": "Bearer " + ("b" * 40)}
            self.assertFalse(handler._authorized())

            handler.headers = {}
            self.assertFalse(handler._authorized())

            handler.client_address = ("8.8.8.8", 54321)
            handler.headers = {"Authorization": "Bearer " + token}
            self.assertFalse(handler._authorized())

        with patch.object(server, "TOKEN", "short-token"):
            handler.client_address = ("127.0.0.1", 54321)
            handler.headers = {"Authorization": "Bearer short-token"}
            self.assertFalse(handler._authorized())

if __name__ == "__main__":
    unittest.main()
