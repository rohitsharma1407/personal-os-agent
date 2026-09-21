"""
Comprehensive unit tests for PersonalAIAgent.

Run with:
    python -m unittest discover -s tests -v
"""
import json
import logging
import os
import re
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# ── imports under test ────────────────────────────────────────────────────────
from agent.model_adapter import OpenAICompatibleAdapter
from agent.tool_schema import validate_arguments, TOOLS, TOOL_METADATA, get_tool_definition
from devices import device_registry
from devices import phone_node
from memory import shared_memory
import security.permissions as permissions_module


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Tool schema tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestToolSchema(unittest.TestCase):

    def test_all_tools_have_function_wrapper(self):
        for tool in TOOLS:
            self.assertEqual(tool["type"], "function")
            self.assertIn("function", tool)
            self.assertIn("name", tool["function"])

    def test_all_tools_have_metadata(self):
        for tool in TOOLS:
            name = tool["function"]["name"]
            self.assertIn(name, TOOL_METADATA, f"{name} missing from TOOL_METADATA")

    def test_validate_no_args_tool(self):
        self.assertTrue(validate_arguments("get_system_diagnosis", {}))

    def test_validate_open_phone_app_required(self):
        self.assertTrue(validate_arguments("open_phone_app", {"app_name": "youtube"}))

    def test_validate_open_phone_app_with_optional(self):
        self.assertTrue(validate_arguments("open_phone_app", {"app_name": "youtube", "search_text": "cats"}))

    def test_validate_rejects_unknown_arg(self):
        with self.assertRaises(ValueError):
            validate_arguments("open_phone_app", {"app_name": "youtube", "x": 1})

    def test_validate_rejects_missing_required(self):
        with self.assertRaises(ValueError):
            validate_arguments("open_phone_app", {})

    def test_validate_rejects_unknown_tool(self):
        with self.assertRaises(ValueError):
            validate_arguments("rm_rf_everything", {})

    def test_validate_rejects_non_string_arg(self):
        with self.assertRaises(ValueError):
            validate_arguments("open_phone_app", {"app_name": 123})

    def test_validate_rejects_too_long_string(self):
        with self.assertRaises(ValueError):
            validate_arguments("open_phone_app", {"app_name": "x" * 501})

    def test_get_tool_definition_returns_none_for_unknown(self):
        self.assertIsNone(get_tool_definition("does_not_exist"))

    def test_new_tools_present(self):
        names = {t["function"]["name"] for t in TOOLS}
        for expected in (
            "get_laptop_info", "get_phone_info", "get_phone_battery",
            "list_devices", "get_phone_storage", "open_laptop_app",
        ):
            self.assertIn(expected, names)

    def test_open_laptop_app_requires_app_name(self):
        self.assertTrue(validate_arguments("open_laptop_app", {"app_name": "chrome"}))
        with self.assertRaises(ValueError):
            validate_arguments("open_laptop_app", {})
        with self.assertRaises(ValueError):
            validate_arguments("open_laptop_app", {"app_name": "chrome", "extra": "x"})


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Device registry tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestDeviceRegistry(unittest.TestCase):

    def setUp(self):
        # Save originals
        self._orig_laptop = device_registry.DEVICES["laptop"].copy()
        self._orig_phone = device_registry.DEVICES["phone"].copy()

    def tearDown(self):
        device_registry.DEVICES["laptop"] = self._orig_laptop
        device_registry.DEVICES["phone"] = self._orig_phone
        # Remove any test devices
        for key in list(device_registry.DEVICES):
            if key not in ("laptop", "phone"):
                del device_registry.DEVICES[key]

    def test_get_device_returns_copy(self):
        d = device_registry.get_device("laptop")
        d["capabilities"].append("__test__")
        self.assertNotIn("__test__", device_registry.get_device("laptop")["capabilities"])

    def test_update_status(self):
        device_registry.update_device("phone", status="offline")
        self.assertEqual(device_registry.get_device("phone")["status"], "offline")

    def test_update_sets_last_seen(self):
        device_registry.update_device("laptop", status="online")
        self.assertIsNotNone(device_registry.get_device("laptop")["last_seen"])

    def test_update_invalid_status_raises(self):
        with self.assertRaises(ValueError):
            device_registry.update_device("laptop", status="flying")

    def test_update_unknown_device_raises(self):
        with self.assertRaises(KeyError):
            device_registry.update_device("spaceship", status="online")

    def test_register_new_device(self):
        device_registry.register_device("tablet", "android", name="Test Tablet")
        d = device_registry.get_device("tablet")
        self.assertEqual(d["type"], "android")
        self.assertEqual(d["name"], "Test Tablet")

    def test_register_duplicate_raises(self):
        with self.assertRaises(ValueError):
            device_registry.register_device("laptop", "windows")

    def test_register_invalid_type_raises(self):
        with self.assertRaises(ValueError):
            device_registry.register_device("robot", "toaster")

    def test_remove_custom_device(self):
        device_registry.register_device("temp_device", "android")
        device_registry.remove_device("temp_device")
        self.assertIsNone(device_registry.get_device("temp_device"))

    def test_remove_builtin_raises(self):
        with self.assertRaises(ValueError):
            device_registry.remove_device("laptop")

    def test_list_devices_includes_both(self):
        ids = {d["id"] for d in device_registry.list_devices()}
        self.assertIn("laptop", ids)
        self.assertIn("phone", ids)

    def test_supports_capability(self):
        self.assertTrue(device_registry.supports("laptop", "system_diagnosis"))
        self.assertFalse(device_registry.supports("laptop", "fly_to_moon"))
        self.assertFalse(device_registry.supports("nonexistent", "anything"))


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Android phone node tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestPhoneNode(unittest.TestCase):

    def test_adb_missing_returns_unavailable(self):
        with patch.object(phone_node, "_run_adb", return_value=("", "adb is not installed or not on PATH.", 1)):
            result = phone_node.get_connected_devices()
        self.assertFalse(result["connected"])
        self.assertEqual(result["status"], "unavailable")

    def test_adb_error_returns_error_status(self):
        with patch.object(phone_node, "_run_adb", return_value=("", "some other error", 1)):
            result = phone_node.get_connected_devices()
        self.assertFalse(result["connected"])
        self.assertEqual(result["status"], "error")

    def test_no_devices_returns_offline(self):
        with patch.object(phone_node, "_run_adb", return_value=("List of devices attached\n", "", 0)):
            result = phone_node.get_connected_devices()
        self.assertFalse(result["connected"])
        self.assertEqual(result["status"], "offline")

    def test_authorized_device_detected(self):
        adb_output = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            result = phone_node.get_connected_devices()
        self.assertTrue(result["connected"])
        self.assertIn("ABC123", result["devices"])

    def test_unauthorized_device_detected(self):
        adb_output = "List of devices attached\nABC123\tunauthorized\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            result = phone_node.get_connected_devices()
        self.assertFalse(result["connected"])
        self.assertEqual(result["status"], "unauthorized")

    def test_open_unknown_app_fails(self):
        result = phone_node.open_app("nonexistent_app_xyz")
        self.assertFalse(result["success"])

    def test_open_app_no_device(self):
        with patch.object(phone_node, "_first_device", return_value=None):
            result = phone_node.open_app("spotify")
        self.assertFalse(result["success"])
        self.assertIn("No authorized phone", result["message"])

    def test_is_known_app(self):
        self.assertTrue(phone_node.is_known_app("spotify"))
        self.assertTrue(phone_node.is_known_app("YOUTUBE"))
        self.assertFalse(phone_node.is_known_app("unknown_app_xyz"))

    def test_send_text_empty_rejected(self):
        result = phone_node.send_text("")
        self.assertFalse(result["success"])

    def test_send_text_too_long_rejected(self):
        result = phone_node.send_text("x" * 501)
        self.assertFalse(result["success"])

    def test_send_text_unsafe_chars_rejected(self):
        result = phone_node.send_text("hello; rm -rf /")
        self.assertFalse(result["success"])

    def test_send_text_no_device(self):
        with patch.object(phone_node, "_first_device", return_value=None):
            result = phone_node.send_text("hello world")
        self.assertFalse(result["success"])

    def test_send_text_success(self):
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=("", "", 0)):
                result = phone_node.send_text("hello world")
        self.assertTrue(result["success"])

    def test_get_device_info_no_device(self):
        with patch.object(phone_node, "_first_device", return_value=None):
            result = phone_node.get_device_info()
        self.assertFalse(result["success"])

    def test_get_battery_no_device(self):
        with patch.object(phone_node, "_first_device", return_value=None):
            result = phone_node.get_battery_info()
        self.assertFalse(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Shared memory tests (SQLite)
# ═══════════════════════════════════════════════════════════════════════════════

class TestSharedMemory(unittest.TestCase):

    def setUp(self):
        """Point shared_memory at a fresh temp DB for each test."""
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_db = shared_memory.DB_FILE
        shared_memory.DB_FILE = os.path.join(self._tmp.name, "test.db")
        shared_memory._init_db()

    def tearDown(self):
        shared_memory.DB_FILE = self._orig_db
        self._tmp.cleanup()

    def test_round_trip_device_state(self):
        shared_memory.update_device_state("phone", {"status": "offline"})
        state = shared_memory.get_device_state("phone")
        self.assertEqual(state["status"], "offline")

    def test_unknown_device_returns_none(self):
        self.assertIsNone(shared_memory.get_device_state("ghost"))

    def test_record_and_retrieve_task(self):
        shared_memory.record_task(
            "phone", "open spotify",
            {"success": True, "verified": True, "message": "done"},
        )
        tasks = shared_memory.get_recent_tasks(1)
        self.assertEqual(len(tasks), 1)
        self.assertTrue(tasks[0]["verified"])
        self.assertEqual(tasks[0]["device"], "phone")

    def test_clear_memory(self):
        shared_memory.record_task("laptop", "test", {"success": True})
        shared_memory.clear_memory()
        self.assertEqual(shared_memory.get_recent_tasks(), [])

    def test_get_recent_tasks_limit(self):
        for i in range(5):
            shared_memory.record_task("laptop", f"task{i}", {"success": True})
        tasks = shared_memory.get_recent_tasks(3)
        self.assertEqual(len(tasks), 3)

    def test_invalid_limit_raises(self):
        with self.assertRaises(ValueError):
            shared_memory.get_recent_tasks(-1)

    def test_zero_limit_returns_empty(self):
        shared_memory.record_task("laptop", "t", {"success": True})
        self.assertEqual(shared_memory.get_recent_tasks(0), [])

    def test_state_overwrite(self):
        shared_memory.update_device_state("phone", {"status": "online"})
        shared_memory.update_device_state("phone", {"status": "offline"})
        self.assertEqual(shared_memory.get_device_state("phone")["status"], "offline")

    def test_task_order_is_chronological(self):
        for i in range(3):
            shared_memory.record_task("laptop", f"task{i}", {"success": True})
        tasks = shared_memory.get_recent_tasks(3)
        instructions = [t["instruction"] for t in tasks]
        self.assertEqual(instructions, ["task0", "task1", "task2"])

    def test_conversation_round_trip(self):
        shared_memory.save_conversation_turn("sess1", "user", "hello")
        shared_memory.save_conversation_turn("sess1", "assistant", "hi there")
        history = shared_memory.load_conversation_history("sess1")
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["content"], "hi there")

    def test_conversation_session_isolation(self):
        shared_memory.save_conversation_turn("sessA", "user", "msg A")
        shared_memory.save_conversation_turn("sessB", "user", "msg B")
        self.assertEqual(len(shared_memory.load_conversation_history("sessA")), 1)
        self.assertEqual(len(shared_memory.load_conversation_history("sessB")), 1)

    def test_clear_conversation_history(self):
        shared_memory.save_conversation_turn("sess1", "user", "hello")
        shared_memory.clear_conversation_history("sess1")
        self.assertEqual(shared_memory.load_conversation_history("sess1"), [])

    def test_concurrent_task_writes_are_serialized(self):
        from concurrent.futures import ThreadPoolExecutor

        def write_task(index):
            return shared_memory.record_task(
                "laptop", f"task{index}", {"success": False}
            )

        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(write_task, range(20)))
        self.assertEqual(len(shared_memory.get_recent_tasks(50)), 20)

    def test_corrupt_database_is_quarantined_before_recovery(self):
        with open(shared_memory.DB_FILE, "wb") as database:
            database.write(b"not a sqlite database")
        shared_memory._init_db()
        shared_memory.record_task("laptop", "after recovery", {"success": False})
        self.assertEqual(
            shared_memory.get_recent_tasks(1)[0]["instruction"], "after recovery"
        )
        quarantined = [
            name for name in os.listdir(self._tmp.name)
            if name.startswith("test.db.corrupt-")
        ]
        self.assertEqual(len(quarantined), 1)

    def test_invalid_role_raises(self):
        with self.assertRaises(ValueError):
            shared_memory.save_conversation_turn("sess1", "hacker", "payload")

    def test_clear_memory_clears_conversations(self):
        shared_memory.save_conversation_turn("sess1", "user", "hello")
        shared_memory.clear_memory()
        self.assertEqual(shared_memory.load_conversation_history("sess1"), [])


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Model adapter tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestModelAdapter(unittest.TestCase):

    def _make_adapter(self):
        class Completions:
            def create(self, **kwargs):
                return kwargs

        class FakeClient:
            chat = type("Chat", (), {"completions": Completions()})()

        return OpenAICompatibleAdapter(client=FakeClient(), model="test-model")

    def test_complete_passes_model(self):
        adapter = self._make_adapter()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(result["model"], "test-model")

    def test_complete_passes_tools(self):
        adapter = self._make_adapter()
        result = adapter.complete([{"role": "user", "content": "hi"}], TOOLS)
        self.assertEqual(result["tools"], TOOLS)

    def test_complete_no_tools_omits_key(self):
        adapter = self._make_adapter()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertNotIn("tools", result)

    def test_runtime_error_on_api_failure(self):
        class FailingCompletions:
            def create(self, **kwargs):
                raise Exception("network error")

        class FailingClient:
            chat = type("Chat", (), {"completions": FailingCompletions()})()

        adapter = OpenAICompatibleAdapter(client=FailingClient(), model="test")
        with self.assertRaises(RuntimeError):
            adapter.complete([{"role": "user", "content": "hi"}])

    def test_timeout_error_is_sanitized(self):
        class TimeoutCompletions:
            def create(self, **kwargs):
                raise TimeoutError("secret-api-key-value")

        class TimeoutClient:
            chat = type("Chat", (), {"completions": TimeoutCompletions()})()

        adapter = OpenAICompatibleAdapter(client=TimeoutClient(), model="test")
        with self.assertRaisesRegex(RuntimeError, "timed out") as raised:
            adapter.complete([{"role": "user", "content": "private prompt"}])
        self.assertNotIn("secret-api-key-value", str(raised.exception))

    def test_invalid_model_response_is_rejected_before_use(self):
        from agent.model_adapter import ModelResponseError, validate_model_response
        with self.assertRaises(ModelResponseError):
            validate_model_response(type("Response", (), {"choices": []})())


# ═══════════════════════════════════════════════════════════════════════════════
# 6. Tool router tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestToolRouter(unittest.TestCase):

    def test_unknown_tool_returns_error(self):
        from agent.tool_router import execute_tool
        result = execute_tool("rm_rf_everything", {})
        self.assertFalse(result["success"])
        self.assertIn("not allowed", result["error"])

    def test_invalid_args_returns_error(self):
        from agent.tool_router import execute_tool
        result = execute_tool("open_phone_app", {"bad_arg": "value"})
        self.assertFalse(result["success"])

    def test_missing_required_arg_returns_error(self):
        from agent.tool_router import execute_tool
        result = execute_tool("open_phone_app", {})
        self.assertFalse(result["success"])

    def test_serialize_tool_result_handles_non_serializable(self):
        from agent.tool_router import serialize_tool_result
        import datetime
        result = serialize_tool_result({"ts": datetime.datetime.now()})
        self.assertIsInstance(result, str)
        parsed = json.loads(result)
        self.assertIn("ts", parsed)

    def test_list_devices_tool_executes(self):
        from agent.tool_router import execute_tool
        result = execute_tool("list_devices", {})
        self.assertTrue(result["success"])
        self.assertIn("devices", result["result"])

    def test_false_tool_result_is_failure(self):
        from agent import tool_router
        with patch.dict(
            tool_router.TOOL_FUNCTIONS,
            {"list_devices": lambda: {"success": False, "message": "unavailable"}},
        ):
            result = tool_router.execute_tool("list_devices", {})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["message"], "unavailable")
        self.assertEqual(result["error"], "unavailable")

    def test_tool_exception_is_failure(self):
        from agent import tool_router
        with patch.dict(
            tool_router.TOOL_FUNCTIONS,
            {"list_devices": lambda: (_ for _ in ()).throw(RuntimeError("boom"))},
        ):
            result = tool_router.execute_tool("list_devices", {})
        self.assertFalse(result["success"])
        self.assertIn("boom", result["error"])

    def test_malformed_tool_result_is_failure(self):
        from agent import tool_router
        with patch.dict(
            tool_router.TOOL_FUNCTIONS,
            {"list_devices": lambda: ["not", "an", "object"]},
        ):
            result = tool_router.execute_tool("list_devices", {})
        self.assertFalse(result["success"])
        self.assertIn("malformed", result["error"])

    def test_audit_logs_success_from_nested_result(self):
        from agent import tool_router
        records = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record)
        tool_router._audit_log.addHandler(handler)
        try:
            with patch.dict(
                tool_router.TOOL_FUNCTIONS,
                {"list_devices": lambda: {"success": True, "message": "ok"}},
            ):
                tool_router.execute_tool("list_devices", {})
        finally:
            tool_router._audit_log.removeHandler(handler)
        self.assertTrue(records)
        self.assertEqual(
            re.search(r"success=(True|False)", records[0].getMessage())
            .group(1),
            "True",
        )

    def test_audit_logs_failure_from_nested_result(self):
        from agent import tool_router
        records = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record)
        tool_router._audit_log.addHandler(handler)
        try:
            with patch.dict(
                tool_router.TOOL_FUNCTIONS,
                {"list_devices": lambda: {"success": False, "message": "unavailable"}},
            ):
                tool_router.execute_tool("list_devices", {})
        finally:
            tool_router._audit_log.removeHandler(handler)
        self.assertTrue(records)
        self.assertEqual(
            re.search(r"success=(True|False)", records[0].getMessage())
            .group(1),
            "False",
        )

    def test_audit_logs_failure_from_exception(self):
        from agent import tool_router
        records = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record)
        tool_router._audit_log.addHandler(handler)
        try:
            with patch.dict(
                tool_router.TOOL_FUNCTIONS,
                {"list_devices": lambda: (_ for _ in ()).throw(RuntimeError("boom"))},
            ):
                tool_router.execute_tool("list_devices", {})
        finally:
            tool_router._audit_log.removeHandler(handler)
        self.assertTrue(records)
        self.assertEqual(
            re.search(r"success=(True|False)", records[0].getMessage())
            .group(1),
            "False",
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Permission / security tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestPermissions(unittest.TestCase):

    def setUp(self):
        self._orig = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = True

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig

    def test_non_interactive_denies(self):
        result = permissions_module.request_confirmation("test action", "LOW")
        self.assertFalse(result)

    def test_interactive_yes(self):
        permissions_module.NON_INTERACTIVE = False
        with patch("builtins.input", return_value="y"):
            result = permissions_module.request_confirmation("test action", "LOW")
        self.assertTrue(result)

    def test_interactive_no(self):
        permissions_module.NON_INTERACTIVE = False
        with patch("builtins.input", return_value="n"):
            result = permissions_module.request_confirmation("test action", "LOW")
        self.assertFalse(result)

    def test_interactive_default_no(self):
        permissions_module.NON_INTERACTIVE = False
        with patch("builtins.input", return_value=""):
            result = permissions_module.request_confirmation("test action", "HIGH")
        self.assertFalse(result)


# ═══════════════════════════════════════════════════════════════════════════════
# 8. Planner tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestPlanner(unittest.TestCase):

    def setUp(self):
        self._orig = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = True

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig

    def test_phone_task_no_adb(self):
        from planner.task_planner import run_phone_task
        with patch.object(phone_node, "_run_adb", return_value=("", "adb is not installed or not on PATH.", 1)):
            with tempfile.TemporaryDirectory() as d:
                with patch.object(shared_memory, "DB_FILE", os.path.join(d, "m.db")):
                    shared_memory._init_db()
                    result = run_phone_task("spotify")
        self.assertFalse(result["success"])

    def test_phone_task_unknown_app(self):
        from planner.task_planner import run_phone_task
        adb_output = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            with tempfile.TemporaryDirectory() as d:
                with patch.object(shared_memory, "DB_FILE", os.path.join(d, "m.db")):
                    shared_memory._init_db()
                    result = run_phone_task("unknown_app_xyz_123")
        self.assertFalse(result["success"])
        self.assertIn("not a recognized", result["message"])

    def test_phone_task_denied_by_user(self):
        from planner.task_planner import run_phone_task
        adb_output = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            with tempfile.TemporaryDirectory() as d:
                with patch.object(shared_memory, "DB_FILE", os.path.join(d, "m.db")):
                    shared_memory._init_db()
                    result = run_phone_task("spotify")
        self.assertFalse(result["success"])
        self.assertIn("denied", result["message"])

    def test_laptop_task_denied_by_user(self):
        from planner.task_planner import run_laptop_task
        with tempfile.TemporaryDirectory() as d:
            with patch.object(shared_memory, "DB_FILE", os.path.join(d, "m.db")):
                shared_memory._init_db()
                result = run_laptop_task("open_task_manager")
        self.assertFalse(result["success"])
        self.assertIn("denied", result["message"])


# ═══════════════════════════════════════════════════════════════════════════════
# 9. Security boundary tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestSecurityBoundaries(unittest.TestCase):

    def test_tool_router_rejects_shell_injection_tool(self):
        from agent.tool_router import execute_tool
        result = execute_tool("shell_exec", {"cmd": "rm -rf /"})
        self.assertFalse(result["success"])

    def test_tool_router_rejects_file_delete_tool(self):
        from agent.tool_router import execute_tool
        result = execute_tool("delete_file", {"path": "/etc/passwd"})
        self.assertFalse(result["success"])

    def test_send_text_blocks_shell_metacharacters(self):
        for payload in ["hello; rm -rf /", "$(whoami)", "`id`", "hello && evil"]:
            with patch.object(phone_node, "_first_device", return_value="ABC123"):
                with patch.object(phone_node, "_run_adb") as run_adb:
                    result = phone_node.send_text(payload)
            run_adb.assert_not_called()
            self.assertFalse(result["success"], f"Should have blocked: {payload!r}")

    def test_send_text_accepts_unicode_without_command_string(self):
        calls = []

        def fake_adb(args, timeout=15):
            calls.append(args)
            return ("", "", 0)

        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", side_effect=fake_adb):
                result = phone_node.send_text("日本語")
        self.assertTrue(result["success"])
        self.assertIn("日本語", calls[0])
        self.assertNotIn("am broadcast", calls[0])

    def test_laptop_node_blocks_unlisted_action(self):
        from devices.laptop_node import execute_safe_action
        result = execute_safe_action("delete_all_files")
        self.assertFalse(result["success"])
        self.assertIn("not allowlisted", result["message"])

    def test_registry_does_not_accept_invalid_type(self):
        with self.assertRaises(ValueError):
            device_registry.register_device("evil_device", "unrestricted_shell")


# ═══════════════════════════════════════════════════════════════════════════════
# 10. get_phone_storage tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestPhoneStorage(unittest.TestCase):

    def test_no_device_returns_failure(self):
        with patch.object(phone_node, "_first_device", return_value=None):
            result = phone_node.get_storage_info()
        self.assertFalse(result["success"])

    def test_adb_error_returns_failure(self):
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=("", "permission denied", 1)):
                result = phone_node.get_storage_info()
        self.assertFalse(result["success"])
        self.assertIn("permission denied", result["message"])

    def test_parses_sdcard_entry(self):
        df_output = (
            "Filesystem      Size  Used Avail Use% Mounted on\n"
            "/dev/fuse        56G   20G   36G  36% /sdcard\n"
            "tmpfs           1.8G  1.2M  1.8G   1% /dev\n"
        )
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=(df_output, "", 0)):
                result = phone_node.get_storage_info()
        self.assertTrue(result["success"])
        mounts = [e["mount"] for e in result["storage"]]
        self.assertIn("/sdcard", mounts)

    def test_no_matching_mounts_returns_raw(self):
        df_output = "Filesystem  Size  Used Avail Use% Mounted on\ntmpfs  1G  0  1G  0% /tmp\n"
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=(df_output, "", 0)):
                result = phone_node.get_storage_info()
        self.assertTrue(result["success"])
        self.assertEqual(result["storage"], [])
        self.assertIn("raw", result)


# ═══════════════════════════════════════════════════════════════════════════════
# 11. open_laptop_app tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestOpenLaptopApp(unittest.TestCase):

    def test_unknown_app_rejected(self):
        from tools.safe_actions import open_laptop_app
        result = open_laptop_app("malware.exe")
        self.assertFalse(result["success"])
        self.assertIn("not an allowlisted", result["message"])

    def test_known_app_launches(self):
        from tools.safe_actions import open_laptop_app
        with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
            result = open_laptop_app("notepad")
        self.assertTrue(result["success"])
        mock_popen.assert_called_once()

    def test_case_insensitive(self):
        from tools.safe_actions import open_laptop_app
        with patch("tools.safe_actions.subprocess.Popen"):
            result = open_laptop_app("NOTEPAD")
        self.assertTrue(result["success"])

    def test_file_not_found_returns_failure(self):
        from tools.safe_actions import open_laptop_app
        with patch("tools.safe_actions.subprocess.Popen", side_effect=FileNotFoundError):
            result = open_laptop_app("notepad")
        self.assertFalse(result["success"])

    def test_list_laptop_apps_returns_list(self):
        from tools.safe_actions import list_laptop_apps
        apps = list_laptop_apps()
        self.assertIsInstance(apps, list)
        self.assertIn("chrome", apps)
        self.assertIn("notepad", apps)


# ═══════════════════════════════════════════════════════════════════════════════
# 12. Unicode send_text tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestSendTextUnicode(unittest.TestCase):

    def test_ascii_uses_fast_path(self):
        calls = []
        def fake_adb(args, timeout=15):
            calls.append(args)
            return ("", "", 0)
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", side_effect=fake_adb):
                result = phone_node.send_text("hello world")
        self.assertTrue(result["success"])
        # Fast path: single call with 'input text'
        self.assertEqual(len(calls), 1)
        self.assertIn("input", calls[0])

    def test_unicode_uses_clipboard_path(self):
        calls = []
        def fake_adb(args, timeout=15):
            calls.append(args)
            return ("", "", 0)
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", side_effect=fake_adb):
                result = phone_node.send_text("नमस्ते")
        self.assertTrue(result["success"])
        # Clipboard path: broadcast + keyevent = 2 calls
        self.assertGreaterEqual(len(calls), 2)

    def test_unicode_fallback_on_broadcast_failure(self):
        call_count = [0]
        def fake_adb(args, timeout=15):
            call_count[0] += 1
            if call_count[0] == 1:
                return ("", "broadcast failed", 1)  # broadcast fails
            return ("", "", 0)  # fallback succeeds
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", side_effect=fake_adb):
                result = phone_node.send_text("日本語")
        self.assertTrue(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 13. Permission session expiry tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestPermissionSession(unittest.TestCase):

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        self._orig_expiry = permissions_module.SESSION_EXPIRY_SECONDS
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.SESSION_EXPIRY_SECONDS = self._orig_expiry
        permissions_module.clear_session()

    def test_approved_action_cached_within_expiry(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 300
        with patch("builtins.input", return_value="y"):
            first = permissions_module.request_confirmation("open notepad", "LOW")
        # Second call should use cache — input should NOT be called again
        with patch("builtins.input", side_effect=AssertionError("should not prompt")):
            second = permissions_module.request_confirmation("open notepad", "LOW")
        self.assertTrue(first)
        self.assertTrue(second)

    def test_denied_action_not_cached(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 300
        with patch("builtins.input", return_value="n"):
            first = permissions_module.request_confirmation("open notepad", "LOW")
        # Denied actions must always re-prompt
        with patch("builtins.input", return_value="y"):
            second = permissions_module.request_confirmation("open notepad", "LOW")
        self.assertFalse(first)
        self.assertTrue(second)

    def test_expired_session_re_prompts(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 300
        import time
        with patch("builtins.input", return_value="y"):
            permissions_module.request_confirmation("open notepad", "LOW")
        # Manually expire the session entry
        permissions_module._session["open notepad"] = time.monotonic() - 400
        with patch("builtins.input", return_value="y") as mock_input:
            permissions_module.request_confirmation("open notepad", "LOW")
        mock_input.assert_called_once()

    def test_zero_expiry_always_prompts(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 0
        call_count = [0]
        def counting_input(prompt=""):
            call_count[0] += 1
            return "y"
        with patch("builtins.input", side_effect=counting_input):
            permissions_module.request_confirmation("open notepad", "LOW")
            permissions_module.request_confirmation("open notepad", "LOW")
        self.assertEqual(call_count[0], 2)

    def test_clear_session_forces_re_prompt(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 300
        with patch("builtins.input", return_value="y"):
            permissions_module.request_confirmation("open notepad", "LOW")
        permissions_module.clear_session()
        with patch("builtins.input", return_value="y") as mock_input:
            permissions_module.request_confirmation("open notepad", "LOW")
        mock_input.assert_called_once()

    def test_permission_cache_is_scoped_to_permission_key(self):
        permissions_module.SESSION_EXPIRY_SECONDS = 300
        with patch("builtins.input", side_effect=["y", "n"]) as mock_input:
            first = permissions_module.request_confirmation(
                "Open Laptop App", "LOW", "laptop-app-notepad"
            )
            second = permissions_module.request_confirmation(
                "Open Laptop App", "LOW", "laptop-app-chrome"
            )
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(mock_input.call_count, 2)

    def test_executor_uses_target_specific_permission_key(self):
        from tools.executor import execute_action
        with patch("tools.executor.build_permission_key") as mock_key:
            mock_key.return_value = "scoped-key-123"
            with patch("tools.executor.request_confirmation", return_value=True):
                with patch("tools.safe_actions.subprocess.Popen"):
                    execute_action("open_task_manager", permission_key=None)
        mock_key.assert_called_once()
        call_kwargs = mock_key.call_args
        self.assertEqual(call_kwargs[0][0], "windows")
        self.assertEqual(call_kwargs[0][1], "open_task_manager")
        self.assertIsInstance(call_kwargs[0][2], dict)

    def test_executor_denied_action_not_cached(self):
        from tools.executor import execute_action
        with patch("tools.executor.build_permission_key", return_value="key"):
            with patch("tools.executor.request_confirmation", return_value=False):
                result = execute_action("open_task_manager", permission_key="my-key")
        self.assertFalse(result["success"])
        self.assertIn("denied", result["message"])


# ═══════════════════════════════════════════════════════════════════════════════
# 14. Ollama adapter tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestOllamaAdapter(unittest.TestCase):

    def _make_ollama(self):
        from agent.model_adapter import OllamaAdapter

        class Completions:
            def create(self, **kwargs):
                return kwargs

        class FakeClient:
            chat = type("Chat", (), {"completions": Completions()})()

        adapter = OllamaAdapter.__new__(OllamaAdapter)
        adapter.model = "llama3"
        adapter.base_url = "http://localhost:11434/v1"
        adapter._client = FakeClient()
        return adapter

    def test_complete_passes_model(self):
        adapter = self._make_ollama()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(result["model"], "llama3")

    def test_complete_passes_tools(self):
        adapter = self._make_ollama()
        result = adapter.complete([{"role": "user", "content": "hi"}], TOOLS)
        self.assertEqual(result["tools"], TOOLS)

    def test_complete_no_tools_omits_key(self):
        adapter = self._make_ollama()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertNotIn("tools", result)

    def test_runtime_error_on_failure(self):
        from agent.model_adapter import OllamaAdapter

        class FailingCompletions:
            def create(self, **kwargs):
                raise Exception("connection refused")

        class FailingClient:
            chat = type("Chat", (), {"completions": FailingCompletions()})()

        adapter = OllamaAdapter.__new__(OllamaAdapter)
        adapter.model = "llama3"
        adapter._client = FailingClient()
        with self.assertRaises(RuntimeError):
            adapter.complete([{"role": "user", "content": "hi"}])

    def test_create_model_adapter_selects_ollama(self):
        from agent.model_adapter import create_model_adapter, OllamaAdapter
        with patch.dict("os.environ", {"MODEL_PROVIDER": "ollama"}):
            with patch("agent.model_adapter.OllamaAdapter.__init__", return_value=None) as mock_init:
                try:
                    create_model_adapter()
                except Exception:
                    pass
                mock_init.assert_called_once()

    def test_timeout_error_is_sanitized(self):
        from agent.model_adapter import OllamaAdapter

        class TimeoutCompletions:
            def create(self, **kwargs):
                raise TimeoutError("ollama-secret-key")

        class TimeoutClient:
            chat = type("Chat", (), {"completions": TimeoutCompletions()})()

        adapter = OllamaAdapter.__new__(OllamaAdapter)
        adapter.model = "llama3"
        adapter._client = TimeoutClient()
        with self.assertRaisesRegex(RuntimeError, "timed out") as raised:
            adapter.complete([{"role": "user", "content": "hi"}])
        self.assertNotIn("ollama-secret-key", str(raised.exception))


# ═══════════════════════════════════════════════════════════════════════════════
# 15. Gemini adapter tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestGeminiAdapter(unittest.TestCase):

    def _make_gemini(self):
        from agent.model_adapter import GeminiAdapter

        class Completions:
            def create(self, **kwargs):
                return kwargs

        class FakeClient:
            chat = type("Chat", (), {"completions": Completions()})()

        adapter = GeminiAdapter.__new__(GeminiAdapter)
        adapter.model = "gemini-1.5-flash"
        adapter.client = FakeClient()
        return adapter

    def test_complete_passes_model(self):
        adapter = self._make_gemini()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(result["model"], "gemini-1.5-flash")

    def test_complete_passes_tools(self):
        adapter = self._make_gemini()
        result = adapter.complete([{"role": "user", "content": "hi"}], TOOLS)
        self.assertEqual(result["tools"], TOOLS)

    def test_complete_no_tools_omits_key(self):
        adapter = self._make_gemini()
        result = adapter.complete([{"role": "user", "content": "hi"}])
        self.assertNotIn("tools", result)

    def test_runtime_error_on_failure(self):
        from agent.model_adapter import GeminiAdapter

        class FailingCompletions:
            def create(self, **kwargs):
                raise Exception("quota exceeded")

        class FailingClient:
            chat = type("Chat", (), {"completions": FailingCompletions()})()

        adapter = GeminiAdapter.__new__(GeminiAdapter)
        adapter.model = "gemini-1.5-flash"
        adapter.client = FailingClient()
        with self.assertRaises(RuntimeError):
            adapter.complete([{"role": "user", "content": "hi"}])

    def test_create_model_adapter_selects_gemini(self):
        from agent.model_adapter import create_model_adapter, GeminiAdapter
        with patch.dict("os.environ", {"MODEL_PROVIDER": "gemini"}):
            with patch("agent.model_adapter.GeminiAdapter.__init__", return_value=None) as mock_init:
                try:
                    create_model_adapter()
                except Exception:
                    pass
                mock_init.assert_called_once()

    def test_missing_api_key_raises(self):
        from agent.model_adapter import GeminiAdapter
        with self.assertRaises(RuntimeError):
            GeminiAdapter(api_key=None, model="gemini-1.5-flash")

    def test_timeout_error_is_sanitized(self):
        from agent.model_adapter import GeminiAdapter

        class TimeoutCompletions:
            def create(self, **kwargs):
                raise TimeoutError("gemini-secret-key")

        class TimeoutClient:
            chat = type("Chat", (), {"completions": TimeoutCompletions()})()

        adapter = GeminiAdapter.__new__(GeminiAdapter)
        adapter.model = "gemini-1.5-flash"
        adapter.client = TimeoutClient()
        with self.assertRaisesRegex(RuntimeError, "timed out") as raised:
            adapter.complete([{"role": "user", "content": "hi"}])
        self.assertNotIn("gemini-secret-key", str(raised.exception))


# ═══════════════════════════════════════════════════════════════════════════════
# 16. compare_storage tool tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCompareStorage(unittest.TestCase):

    def test_returns_laptop_drives(self):
        from agent.tool_router import compare_storage
        result = compare_storage()
        self.assertTrue(result["success"])
        self.assertIsInstance(result["laptop"], list)
        self.assertGreater(len(result["laptop"]), 0)

    def test_phone_error_when_no_device(self):
        from agent.tool_router import compare_storage
        with patch.object(phone_node, "_first_device", return_value=None):
            result = compare_storage()
        self.assertTrue(result["success"])
        self.assertIsNone(result["phone"])
        self.assertIsNotNone(result["phone_error"])

    def test_phone_storage_included_when_connected(self):
        from agent.tool_router import compare_storage
        df_output = (
            "Filesystem  Size  Used Avail Use% Mounted on\n"
            "/dev/fuse   56G   20G   36G  36% /sdcard\n"
        )
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=(df_output, "", 0)):
                result = compare_storage()
        self.assertTrue(result["success"])
        self.assertIsNotNone(result["phone"])
        self.assertIsNone(result["phone_error"])


# ═══════════════════════════════════════════════════════════════════════════════
# 17. Integration tests (mocked ADB + mocked model)
# ═══════════════════════════════════════════════════════════════════════════════

class TestIntegration(unittest.TestCase):
    """End-to-end flow tests with all external calls mocked."""

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = True
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_db = shared_memory.DB_FILE
        shared_memory.DB_FILE = os.path.join(self._tmp.name, "integ.db")
        shared_memory._init_db()

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig_ni
        shared_memory.DB_FILE = self._orig_db
        self._tmp.cleanup()

    def test_phone_task_full_flow_no_adb(self):
        """Full planner flow: ADB missing -> structured failure -> task recorded."""
        from planner.task_planner import run_phone_task
        with patch.object(phone_node, "_run_adb",
                          return_value=("", "adb is not installed or not on PATH.", 1)):
            result = run_phone_task("youtube")
        self.assertFalse(result["success"])
        tasks = shared_memory.get_recent_tasks(1)
        self.assertEqual(len(tasks), 1)
        self.assertFalse(tasks[0]["success"])

    def test_tool_router_get_phone_devices_no_adb(self):
        """Tool router -> phone_node -> structured unavailable response."""
        from agent.tool_router import execute_tool
        with patch.object(phone_node, "_run_adb",
                          return_value=("", "adb is not installed or not on PATH.", 1)):
            result = execute_tool("get_phone_devices", {})
        self.assertFalse(result["success"])
        self.assertFalse(result["result"]["connected"])

    def test_tool_router_list_devices_returns_both(self):
        from agent.tool_router import execute_tool
        result = execute_tool("list_devices", {})
        self.assertTrue(result["success"])
        ids = {d["id"] for d in result["result"]["devices"]}
        self.assertIn("laptop", ids)
        self.assertIn("phone", ids)

    def test_tool_router_compare_storage_executes(self):
        from agent.tool_router import execute_tool
        with patch.object(phone_node, "_first_device", return_value=None):
            result = execute_tool("compare_storage", {})
        self.assertTrue(result["success"])
        self.assertIn("laptop", result["result"])

    def test_conversation_history_persisted_across_instances(self):
        """Two AgentConversation instances sharing a session_id share history."""
        from agent.conversation import AgentConversation

        class FakeChoice:
            class message:
                tool_calls = None
                content = "pong"

        class FakeResponse:
            choices = [FakeChoice()]

        class FakeAdapter:
            def complete(self, messages, tools=None):
                return FakeResponse()

        sid = "test-session-persist"

        # First instance — send a message
        with patch("agent.conversation.AIBrain") as MockBrain:
            instance = MockBrain.return_value
            instance.system_prompt = "sys"
            instance.adapter = FakeAdapter()
            conv1 = AgentConversation.__new__(AgentConversation)
            conv1.brain = instance
            conv1.session_id = sid
            conv1.history = [{"role": "system", "content": "sys"}]
            shared_memory.save_conversation_turn(sid, "system", "sys")
            conv1.run("ping")

        # Second instance — load same session
        history = shared_memory.load_conversation_history(sid)
        roles = [h["role"] for h in history]
        self.assertIn("user", roles)
        self.assertIn("assistant", roles)


# ═══════════════════════════════════════════════════════════════════════════════
# 18. get_task_history tool tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetTaskHistory(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_db = shared_memory.DB_FILE
        shared_memory.DB_FILE = os.path.join(self._tmp.name, "test.db")
        shared_memory._init_db()

    def tearDown(self):
        shared_memory.DB_FILE = self._orig_db
        self._tmp.cleanup()

    def test_returns_empty_when_no_tasks(self):
        from agent.tool_router import get_task_history
        result = get_task_history()
        self.assertTrue(result["success"])
        self.assertEqual(result["tasks"], [])

    def test_returns_recorded_tasks(self):
        from agent.tool_router import get_task_history
        shared_memory.record_task("phone", "open spotify", {"success": True})
        shared_memory.record_task("laptop", "open notepad", {"success": True})
        result = get_task_history()
        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 2)

    def test_limit_parameter(self):
        from agent.tool_router import get_task_history
        for i in range(5):
            shared_memory.record_task("laptop", f"task{i}", {"success": True})
        result = get_task_history(limit="3")
        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 3)

    def test_invalid_limit_returns_error(self):
        from agent.tool_router import get_task_history
        result = get_task_history(limit="abc")
        self.assertFalse(result["success"])

    def test_out_of_range_limit_returns_error(self):
        from agent.tool_router import get_task_history
        result = get_task_history(limit="0")
        self.assertFalse(result["success"])
        result2 = get_task_history(limit="51")
        self.assertFalse(result2["success"])

    def test_tool_router_executes_get_task_history(self):
        from agent.tool_router import execute_tool
        result = execute_tool("get_task_history", {})
        self.assertTrue(result["success"])
        self.assertIn("tasks", result["result"])

    def test_tool_router_get_task_history_with_limit(self):
        from agent.tool_router import execute_tool
        result = execute_tool("get_task_history", {"limit": "5"})
        self.assertTrue(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 19. open_storage_settings / open_network_settings tool tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestSettingsTools(unittest.TestCase):

    def setUp(self):
        self._orig = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig
        permissions_module.clear_session()

    def test_open_storage_settings_approved(self):
        from agent.tool_router import execute_tool
        with patch("builtins.input", return_value="y"):
            with patch("tools.safe_actions.subprocess.Popen"):
                result = execute_tool("open_storage_settings", {})
        self.assertTrue(result["success"])
        self.assertTrue(result["result"]["success"])

    def test_open_network_settings_approved(self):
        from agent.tool_router import execute_tool
        with patch("builtins.input", return_value="y"):
            with patch("tools.safe_actions.subprocess.Popen"):
                result = execute_tool("open_network_settings", {})
        self.assertTrue(result["success"])
        self.assertTrue(result["result"]["success"])

    def test_open_storage_settings_denied(self):
        from agent.tool_router import execute_tool
        permissions_module.clear_session()
        with patch("builtins.input", return_value="n"):
            result = execute_tool("open_storage_settings", {})
        self.assertFalse(result["success"])
        self.assertFalse(result["result"]["success"])

    def test_open_network_settings_denied(self):
        from agent.tool_router import execute_tool
        permissions_module.clear_session()
        with patch("builtins.input", return_value="n"):
            result = execute_tool("open_network_settings", {})
        self.assertFalse(result["success"])
        self.assertFalse(result["result"]["success"])

    def test_schema_has_settings_tools(self):
        from agent.tool_schema import TOOLS
        names = {t["function"]["name"] for t in TOOLS}
        self.assertIn("open_storage_settings", names)
        self.assertIn("open_network_settings", names)


# ═══════════════════════════════════════════════════════════════════════════════
# 20. Per-device capability refresh tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestDeviceCapabilityRefresh(unittest.TestCase):

    def setUp(self):
        self._orig_status = device_registry.DEVICES["phone"]["status"]
        device_registry.DEVICES["phone"]["status"] = "unknown"

    def tearDown(self):
        device_registry.DEVICES["phone"]["status"] = self._orig_status

    def test_get_phone_devices_updates_registry_offline(self):
        from agent.tool_router import execute_tool
        with patch.object(phone_node, "_run_adb",
                          return_value=("List of devices attached\n", "", 0)):
            execute_tool("get_phone_devices", {})
        self.assertEqual(device_registry.get_device("phone")["status"], "offline")

    def test_get_phone_devices_updates_registry_online(self):
        from agent.tool_router import execute_tool
        adb_out = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_out, "", 0)):
            execute_tool("get_phone_devices", {})
        self.assertEqual(device_registry.get_device("phone")["status"], "online")

    def test_get_phone_info_updates_registry_on_success(self):
        from agent.tool_router import execute_tool
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=("Pixel 7", "", 0)):
                execute_tool("get_phone_info", {})
        self.assertEqual(device_registry.get_device("phone")["status"], "online")

    def test_get_phone_battery_updates_registry_on_success(self):
        from agent.tool_router import execute_tool
        battery_out = "Current Battery Service state:\n  level: 85\n  status: 2\n"
        with patch.object(phone_node, "_first_device", return_value="ABC123"):
            with patch.object(phone_node, "_run_adb", return_value=(battery_out, "", 0)):
                execute_tool("get_phone_battery", {})
        self.assertEqual(device_registry.get_device("phone")["status"], "online")

    def test_log_files_are_writable_after_permission_hardening(self):
        import logging
        from agent import tool_router
        from security import permissions as perm_module
        for logger in (tool_router._audit_log, perm_module._perm_log):
            self.assertTrue(logger.handlers, "Logger has no file handler")
            handler = logger.handlers[0]
            self.assertIsInstance(handler, logging.FileHandler)
            self.assertTrue(os.path.exists(handler.baseFilename))

    def test_log_permission_hardening_uses_posix_check(self):
        import agent.tool_router as tr
        import inspect
        source = inspect.getsource(tr)
        self.assertIn('os.name == "posix"', source)
        self.assertIn("0o600", source)

    def test_permissions_log_uses_posix_check(self):
        import security.permissions as perm_module
        import inspect
        source = inspect.getsource(perm_module)
        self.assertIn('os.name == "posix"', source)
        self.assertIn("0o600", source)


if __name__ == "__main__":
    unittest.main()
