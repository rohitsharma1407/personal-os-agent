"""Device agent package manifest: version, identity, platform, capabilities."""
import re

AGENT_PACKAGE_VERSION = "0.1.0"
_SUPPORTED_PLATFORMS = {"windows", "android"}
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def build_manifest(device_id, platform, capabilities=None):
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id must be a non-empty string.")
    if platform not in _SUPPORTED_PLATFORMS:
        raise ValueError(f"platform must be one of: {', '.join(sorted(_SUPPORTED_PLATFORMS))}")

    manifest = {
        "device_id": device_id,
        "platform": platform,
        "package_version": AGENT_PACKAGE_VERSION,
        "capabilities": list(capabilities or []),
    }
    validate_manifest(manifest)
    return manifest


def validate_manifest(manifest):
    required = {"device_id", "platform", "package_version", "capabilities"}
    missing = required - manifest.keys()
    if missing:
        raise ValueError(f"manifest is missing required fields: {sorted(missing)}")
    if manifest["platform"] not in _SUPPORTED_PLATFORMS:
        raise ValueError(f"unsupported platform: {manifest['platform']}")
    if not _SEMVER_RE.match(manifest["package_version"]):
        raise ValueError(f"package_version must be a semantic version: {manifest['package_version']}")
    if not isinstance(manifest["capabilities"], list):
        raise ValueError("capabilities must be a list")
    return True
