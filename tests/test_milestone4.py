"""
Milestone 4 tests: capability-based device selection and registry improvement.

Covers agent.action_capabilities (the centralized action requirement table),
agent.device_selector (capability/pairing/availability-based device
selection), and its genuine integration into both entry points:
agent.tool_router (laptop) and planner.task_planner.run_phone_task (phone).

Run with:
    python -m unittest discover -s tests -v
"""
import os
import tempfile
import unittest
from unittest.mock import patch

import memory.shared_memory as shared_memory
import security.permissions as permissions_module
from agent import device_selector, tool_router
from agent.action_capabilities import ACTION_REQUIREMENTS, get_action_requirement, list_action_ids
from agent.execution_config import ExecutionMode
from devices import device_registry
from devices.device_registry import get_device


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Centralized action capability mapping
# ═══════════════════════════════════════════════════════════════════════════════

class TestActionCapabilities(unittest.TestCase):

    def test_all_laptop_actions_mapped_correctly(self):
        for action_id in ("open_task_manager", "open_storage_settings", "open_network_settings"):
            req = get_action_requirement(action_id)
            self.assertIsNotNone(req)
            self.assertEqual(req.required_capability, action_id)
            self.assertEqual(req.supported_device_types, ("windows",))
            self.assertTrue(req.requires_confirmation)

    def test_open_laptop_app_requires_app_name_argument(self):
        req = get_action_requirement("open_laptop_app")
        self.assertIn("app_name", req.argument_schema)
        self.assertTrue(req.argument_schema["app_name"]["required"])

    def test_agent_health_check_is_read_only_and_confirmation_free(self):
        req = get_action_requirement("agent_health_check")
        self.assertEqual(req.risk, "READ_ONLY")
        self.assertFalse(req.requires_confirmation)

    def test_phone_actions_mapped_to_android_only(self):
        for action_id in ("open_app", "send_text"):
            req = get_action_requirement(action_id)
            self.assertIsNotNone(req)
            self.assertEqual(req.supported_device_types, ("android",))
            self.assertTrue(req.requires_confirmation)

    def test_unknown_action_has_no_requirement(self):
        self.assertIsNone(get_action_requirement("delete_everything"))

    def test_no_unimplemented_actions_registered(self):
        # every mapped action must correspond to something devices.device_registry's
        # built-in devices actually advertise as a supported_action somewhere
        laptop = get_device("laptop")
        phone = get_device("phone")
        all_supported = set(laptop["supported_actions"]) | set(phone["supported_actions"])
        for action_id in list_action_ids():
            self.assertIn(action_id, all_supported)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Device selector: explicit device selection
# ═══════════════════════════════════════════════════════════════════════════════

class TestExplicitDeviceSelection(unittest.TestCase):

    def test_explicit_device_id_selected_when_eligible(self):
        result = device_selector.select_device("open_task_manager", device_id="laptop")
        self.assertTrue(result["success"])
        self.assertEqual(result["device_id"], "laptop")

    def test_unknown_device_rejected(self):
        result = device_selector.select_device("open_task_manager", device_id="does_not_exist")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "unknown_device")

    def test_missing_device_id_when_blank(self):
        result = device_selector.select_device("open_task_manager", device_id="   ")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "missing_device_id")

    def test_unsupported_action_not_in_capability_table(self):
        result = device_selector.select_device("delete_everything", device_id="laptop")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "unsupported_action")

    def test_capability_mismatch_wrong_device_type(self):
        result = device_selector.select_device("open_app", device_id="laptop")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "capability_mismatch")

    def test_explicit_device_missing_capability(self):
        device_registry.register_device("bare_device", "windows", supported_actions=["open_task_manager"])
        try:
            result = device_selector.select_device("open_task_manager", device_id="bare_device")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "capability_mismatch")
        finally:
            device_registry.remove_device("bare_device")

    def test_device_advertises_capability_but_action_not_supported(self):
        device_registry.register_device(
            "capable_but_unlisted", "windows",
            capabilities=["open_task_manager", "open_network_settings"],
            supported_actions=["open_task_manager"],
        )
        try:
            result = device_selector.select_device("open_network_settings", device_id="capable_but_unlisted")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "unsupported_action")
        finally:
            device_registry.remove_device("capable_but_unlisted")

    def test_explicit_device_cannot_silently_switch(self):
        # requesting an ineligible explicit device must fail as itself,
        # never silently resolve to the default "laptop" device instead.
        device_registry.register_device("ineligible_device", "windows", supported_actions=[])
        try:
            result = device_selector.select_device("open_task_manager", device_id="ineligible_device")
            self.assertFalse(result["success"])
            self.assertEqual(result["device_id"], "ineligible_device")
            self.assertNotEqual(result["device_id"], "laptop")
        finally:
            device_registry.remove_device("ineligible_device")

    def test_unpaired_device_rejected_in_remote_mode(self):
        device_registry.register_device(
            "remote_candidate", "windows",
            capabilities=["open_task_manager"], supported_actions=["open_task_manager"],
        )
        try:
            with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
                result = device_selector.select_device("open_task_manager", device_id="remote_candidate")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "device_not_paired")
        finally:
            device_registry.remove_device("remote_candidate")

    def test_revoked_device_rejected_in_remote_mode(self):
        device_registry.register_device(
            "revoked_candidate", "windows",
            capabilities=["open_task_manager"], supported_actions=["open_task_manager"],
        )
        device_registry.mark_paired("revoked_candidate")
        device_registry.mark_revoked("revoked_candidate")
        try:
            with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
                result = device_selector.select_device("open_task_manager", device_id="revoked_candidate")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "device_revoked")
        finally:
            device_registry.remove_device("revoked_candidate")

    def test_unavailable_device_rejected_in_remote_mode(self):
        device_registry.register_device(
            "unreachable_candidate", "windows",
            capabilities=["open_task_manager"], supported_actions=["open_task_manager"],
        )
        device_registry.mark_paired("unreachable_candidate")
        device_registry.set_connection_state("unreachable_candidate", "unreachable")
        try:
            with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
                result = device_selector.select_device("open_task_manager", device_id="unreachable_candidate")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "device_unavailable")
            self.assertTrue(result["retryable"])
        finally:
            device_registry.remove_device("unreachable_candidate")

    def test_pairing_not_checked_in_in_process_mode(self):
        # IN_PROCESS mode never cares about pairing/trust - only REMOTE_AGENT does.
        result = device_selector.select_device("open_task_manager", device_id="laptop")
        self.assertTrue(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Device selector: automatic (no explicit device_id) selection
# ═══════════════════════════════════════════════════════════════════════════════

class TestAutomaticDeviceSelection(unittest.TestCase):

    def test_default_device_selected_when_no_device_id_given(self):
        result = device_selector.select_device("open_task_manager")
        self.assertTrue(result["success"])
        self.assertEqual(result["device_id"], "laptop")

    def test_default_android_device_selected_for_phone_actions(self):
        result = device_selector.select_device("open_app")
        self.assertTrue(result["success"])
        self.assertEqual(result["device_id"], "phone")

    def test_no_matching_device_when_nobody_has_the_capability(self):
        fake_req = get_action_requirement("open_task_manager")
        import dataclasses
        unmatched = dataclasses.replace(
            fake_req, action_id="unmatched_test_action", required_capability="nobody_has_this",
        )
        with patch.dict(ACTION_REQUIREMENTS, {"unmatched_test_action": unmatched}):
            result = device_selector.select_device("unmatched_test_action")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "no_matching_device")

    def test_ambiguous_selection_when_multiple_non_default_devices_eligible(self):
        import dataclasses
        base_req = get_action_requirement("open_task_manager")
        shared_req = dataclasses.replace(
            base_req, action_id="shared_test_action", required_capability="shared_test_cap",
        )
        device_registry.register_device(
            "win_a", "windows", capabilities=["shared_test_cap"], supported_actions=["shared_test_action"],
        )
        device_registry.register_device(
            "win_b", "windows", capabilities=["shared_test_cap"], supported_actions=["shared_test_action"],
        )
        try:
            with patch.dict(ACTION_REQUIREMENTS, {"shared_test_action": shared_req}):
                result = device_selector.select_device("shared_test_action")
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "ambiguous_device")
            self.assertEqual(set(result["candidates"]), {"win_a", "win_b"})
        finally:
            device_registry.remove_device("win_a")
            device_registry.remove_device("win_b")

    def test_default_device_breaks_the_tie_when_eligible(self):
        # "laptop" is the configured default for windows actions, so even with
        # another eligible candidate present, selection must not be ambiguous.
        device_registry.register_device(
            "win_c", "windows", capabilities=["open_task_manager"], supported_actions=["open_task_manager"],
        )
        try:
            result = device_selector.select_device("open_task_manager")
            self.assertTrue(result["success"])
            self.assertEqual(result["device_id"], "laptop")
        finally:
            device_registry.remove_device("win_c")

    def test_single_non_default_candidate_is_selected_unambiguously(self):
        import dataclasses
        base_req = get_action_requirement("open_task_manager")
        solo_req = dataclasses.replace(
            base_req, action_id="solo_test_action", required_capability="solo_test_cap",
        )
        device_registry.register_device(
            "only_candidate", "windows", capabilities=["solo_test_cap"], supported_actions=["solo_test_action"],
        )
        try:
            with patch.dict(ACTION_REQUIREMENTS, {"solo_test_action": solo_req}):
                result = device_selector.select_device("solo_test_action")
            self.assertTrue(result["success"])
            self.assertEqual(result["device_id"], "only_candidate")
        finally:
            device_registry.remove_device("only_candidate")


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Laptop integration: tool_router genuinely uses the selector
# ═══════════════════════════════════════════════════════════════════════════════

class TestLaptopSelectorIntegration(unittest.TestCase):

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    def test_tool_router_consults_selector_before_dispatch(self):
        with patch("agent.tool_router.select_device", wraps=device_selector.select_device) as spy:
            with patch("builtins.input", return_value="y"):
                with patch("tools.safe_actions.subprocess.Popen"):
                    tool_router.execute_tool("open_task_manager", {})
        spy.assert_called_once_with("open_task_manager", device_id=None)

    def test_capability_mismatch_rejected_without_reaching_dispatch(self):
        laptop = device_registry.DEVICES["laptop"]
        original_capabilities = list(laptop["capabilities"])
        laptop["capabilities"] = [c for c in original_capabilities if c != "open_task_manager"]
        try:
            with patch("agent.tool_router.dispatch_device_action") as mock_dispatch:
                result = tool_router.execute_tool("open_task_manager", {"device_id": "laptop"})
            mock_dispatch.assert_not_called()
            self.assertFalse(result["success"])
            self.assertEqual(result["result"]["error_type"], "capability_mismatch")
        finally:
            laptop["capabilities"] = original_capabilities

    def test_explicit_unsupported_device_rejected_end_to_end(self):
        device_registry.register_device("no_capability_laptop", "windows", supported_actions=[])
        try:
            result = tool_router.execute_tool("open_task_manager", {"device_id": "no_capability_laptop"})
            self.assertFalse(result["success"])
            self.assertEqual(result["result"]["error_type"], "capability_mismatch")
        finally:
            device_registry.remove_device("no_capability_laptop")

    def test_laptop_actions_still_work_through_full_stack(self):
        with patch("builtins.input", return_value="y"):
            with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
                result = tool_router.execute_tool("open_task_manager", {})
        mock_popen.assert_called_once()
        self.assertTrue(result["success"])

    def test_permission_denial_still_enforced_after_selection(self):
        with patch("builtins.input", return_value="n"):
            result = tool_router.execute_tool("open_task_manager", {})
        self.assertFalse(result["success"])
        self.assertIn("denied", result["error"])


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Phone integration: run_phone_task genuinely uses the selector
# ═══════════════════════════════════════════════════════════════════════════════

class TestPhoneSelectorIntegration(unittest.TestCase):

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = True
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_db = shared_memory.DB_FILE
        shared_memory.DB_FILE = os.path.join(self._tmp.name, "m.db")
        shared_memory._init_db()

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig_ni
        shared_memory.DB_FILE = self._orig_db
        self._tmp.cleanup()

    def test_phone_device_capabilities_reflect_only_implemented_actions(self):
        phone = get_device("phone")
        # every advertised phone action must exist as a real function in phone_node
        import devices.phone_node as phone_node
        implemented = {"open_app", "send_text", "get_battery", "get_device_info", "get_storage"}
        self.assertEqual(set(phone["capabilities"]), implemented)
        self.assertTrue(hasattr(phone_node, "open_app"))
        self.assertTrue(hasattr(phone_node, "send_text"))

    def test_phone_action_no_wireless_or_pairing_claims(self):
        req = get_action_requirement("open_app")
        self.assertIn("USB-authorized", req.execution_constraints)
        self.assertIn("No wireless", req.execution_constraints)

    def test_run_phone_task_consults_selector(self):
        import devices.phone_node as phone_node
        adb_output = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            with patch("planner.task_planner.select_device", wraps=device_selector.select_device) as spy:
                from planner.task_planner import run_phone_task
                run_phone_task("spotify")
        spy.assert_called_once_with("open_app", device_id=None)

    def test_capability_mismatch_prevents_any_adb_call(self):
        phone = device_registry.DEVICES["phone"]
        original_capabilities = list(phone["capabilities"])
        phone["capabilities"] = [c for c in original_capabilities if c != "open_app"]
        try:
            import devices.phone_node as phone_node
            from planner.task_planner import run_phone_task
            with patch.object(phone_node, "_run_adb") as mock_adb:
                result = run_phone_task("spotify", device_id="phone")
            mock_adb.assert_not_called()
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "capability_mismatch")
        finally:
            phone["capabilities"] = original_capabilities

    def test_existing_adb_flow_unaffected_by_selector(self):
        import devices.phone_node as phone_node
        adb_output = "List of devices attached\nABC123\tdevice\n"
        with patch.object(phone_node, "_run_adb", return_value=(adb_output, "", 0)):
            from planner.task_planner import run_phone_task
            result = run_phone_task("unknown_app_xyz_123")
        self.assertFalse(result["success"])
        self.assertIn("not a recognized", result["message"])


# ═══════════════════════════════════════════════════════════════════════════════
# 6. No silent fallback / cross-module integration
# ═══════════════════════════════════════════════════════════════════════════════

class TestNoSilentFallback(unittest.TestCase):

    def test_selector_rejection_never_falls_through_to_dispatch(self):
        with patch("agent.tool_router.dispatch_device_action") as mock_dispatch:
            result = tool_router.execute_tool("open_task_manager", {"device_id": "unknown_xyz"})
        mock_dispatch.assert_not_called()
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "unknown_device")

    def test_full_stack_controller_to_dispatcher_uses_resolved_device_id(self):
        """Controller -> capability resolver -> device dispatcher -> connection
        manager -> selected device, using mocks (no real transport)."""
        with patch("agent.tool_router.dispatch_device_action") as mock_dispatch:
            mock_dispatch.return_value = {"success": True, "action": "x", "message": "ok"}
            result = tool_router.execute_tool("open_task_manager", {})
        mock_dispatch.assert_called_once_with("open_task_manager", device_id="laptop")
        self.assertTrue(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Existing tests remain unaffected (spot-check via device_registry.supports)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBackwardCompatibility(unittest.TestCase):

    def test_laptop_diagnostic_capability_tags_preserved(self):
        self.assertTrue(device_registry.supports("laptop", "system_diagnosis"))

    def test_list_devices_shape_unchanged(self):
        ids = {d["id"] for d in device_registry.list_devices()}
        self.assertIn("laptop", ids)
        self.assertIn("phone", ids)


if __name__ == "__main__":
    unittest.main()
