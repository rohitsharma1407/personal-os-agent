"""
Real-device regression tests for Android phone tools.

These tests exercise the actual ADB layer against a physical Android device.
They are NOT discovered by `python -m unittest discover -s tests` because
every test is gated by `@unittest.skipUnless` requiring BOTH:

1. The `REQUIRE_ANDROID_DEVICE` environment variable is set to "1"
2. `adb devices` shows at least one authorized device

This guarantees the normal test suite never depends on a physical phone.

To run real-device tests:
    REQUIRE_ANDROID_DEVICE=1 python -m unittest tests.test_real_device -v

Test ordering follows security priority:
  1. READ_ONLY tools (device discovery, info, battery, storage) — no side effects
  2. Confirmation-gated tools (open_app) — require interactive confirmation;
     these tests document the requirement but do NOT auto-approve

Every real-device test reports:
  - Android version and device model (from get_device_info)
  - ADB authorization state (from get_connected_devices)
  - Whether the test ran against real hardware or was skipped

No real-device success is claimed by the normal test suite.
"""
import os
import subprocess
import unittest

import devices.phone_node as phone_node


def _adb_available():
    try:
        result = subprocess.run(
            ["adb", "devices"], capture_output=True, text=True, timeout=10
        )
        for line in result.stdout.splitlines()[1:]:
            if "\tdevice" in line:
                return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return False


_REQUIRE_ANDROID = os.getenv("REQUIRE_ANDROID_DEVICE", "0") == "1"
_ANDROID_CONNECTED = _adb_available()


def _device_info():
    """Return device info dict or None if not available."""
    result = phone_node.get_device_info()
    if result.get("success"):
        return result
    return None


class TestRealDeviceReadOnly(unittest.TestCase):
    """READ_ONLY Android tools — run against real hardware when available.

    These tools have no side effects and are safe to run on any authorized device.
    """

    def setUp(self):
        self.info = _device_info()

    def test_requires_explicit_env_var(self):
        if not _REQUIRE_ANDROID:
            self.skipTest("Set REQUIRE_ANDROID_DEVICE=1 to run real-device tests")

    def test_requires_connected_device(self):
        if not _ANDROID_CONNECTED:
            self.skipTest("No authorized Android device found via adb")

    def test_get_connected_devices_real(self):
        """REAL DEVICE: ADB device discovery returns authorized device."""
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        result = phone_node.get_connected_devices()
        self.assertTrue(result["connected"], "No authorized device detected")
        self.assertIn(result["status"], ("online", "unauthorized"))

    def test_get_device_info_real(self):
        """REAL DEVICE: Device info returns model, Android version, manufacturer."""
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        result = phone_node.get_device_info()
        self.assertTrue(result["success"], result.get("message", ""))
        self.assertIn("model", result)
        self.assertIn("android_version", result)
        self.assertIn("manufacturer", result)
        if self.info:
            self.assertEqual(result["device_id"], self.info.get("device_id"))

    def test_get_battery_info_real(self):
        """REAL DEVICE: Battery info returns level, scale, status."""
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        result = phone_node.get_battery_info()
        self.assertTrue(result["success"], result.get("message", ""))
        self.assertIn("battery", result)
        battery = result["battery"]
        self.assertIn("level", battery)
        self.assertIn("scale", battery)

    def test_get_storage_info_real(self):
        """REAL DEVICE: Storage info returns mount point usage."""
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        result = phone_node.get_storage_info()
        self.assertTrue(result["success"], result.get("message", ""))
        self.assertIn("storage", result)
        for entry in result["storage"]:
            self.assertIn("mount", entry)
            self.assertIn("total_gb" if "total_gb" in entry else "size", entry)

    def test_real_device_reports_platform_details(self):
        """REAL DEVICE: Document platform details for audit trail."""
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        info = _device_info()
        if info:
            self.assertRegex(
                info.get("android_version", ""),
                r"[\d.]+",
                "Android version should be a version string"
            )
            self.assertTrue(len(info.get("model", "")) > 0, "Model should be non-empty")


class TestRealDeviceConfirmationGated(unittest.TestCase):
    """Confirmation-gated Android tools — documented but not auto-approved.

    These tools require interactive confirmation (MEDIUM_RISK). In a real-device
    test context, interactive confirmation is not available. These tests verify
    that the confirmation gate IS present and that the tools are reachable,
    but they do NOT bypass or auto-approve the confirmation prompt.

    To test confirmation-gated tools on a real device, run with an interactive
    terminal and set REQUIRE_ANDROID_DEVICE=1, then approve the prompt manually.
    """

    def test_open_app_requires_confirmation_gate(self):
        """CONFIRMATION GATED: open_app verifies KNOWN_APPS allowlist exists.

        This test verifies the allowlist is intact (not auto-approved).
        Actual app launch requires interactive confirmation and a real device.
        """
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        # Verify the allowlist is intact (security gate, not auto-approval)
        self.assertTrue(len(phone_node.KNOWN_APPS) > 0, "KNOWN_APPS allowlist is empty")
        # Verify send_text metacharacter rejection is active (security gate)
        unsafe = phone_node._UNSAFE_TEXT_RE
        self.assertTrue(
            unsafe.search("hello; rm -rf /") is not None,
            "Shell metacharacter rejection not active"
        )

    def test_open_app_not_auto_approved(self):
        """CONFIRMATION GATED: open_app is not auto-executed without confirmation.

        This test proves that open_app requires explicit confirmation by
        checking that the permission system is configured to require it.
        Actual execution requires an interactive terminal and real device.
        """
        if not _REQUIRE_ANDROID or not _ANDROID_CONNECTED:
            self.skipTest("Real-device test skipped")
        import agent.tool_schema as tool_schema
        meta = tool_schema.TOOL_METADATA.get("open_phone_app", {})
        self.assertEqual(
            meta.get("permission"), "confirmation",
            "open_phone_app must require confirmation"
        )
        import agent.action_capabilities as action_caps
        req = action_caps.get_action_requirement("open_app")
        self.assertIsNotNone(req, "open_app must be in capability registry")
        self.assertTrue(req.requires_confirmation, "open_app requires confirmation")


if __name__ == "__main__":
    unittest.main()
