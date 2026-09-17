# ADB Setup

Install Android Platform Tools and ensure `adb` is on `PATH`. Check the connection with `adb devices`. A device listed as `device` is authorized; `unauthorized`, `offline`, missing ADB, and timeouts are reported separately by the phone node.

The agent does not silently enable debugging, install software, or expose ADB over the network.
