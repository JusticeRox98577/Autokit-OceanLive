# Validation record

Recorded December 5, 2026, America/Los_Angeles.

## Supplied sample

- Package: `cn.manstep.phonemirrorBox`.
- Manifest version: `2024.04.29.1049`; version code `2112232222`.
- Bytes: `9,884,424`.
- SHA-256: `fdb3f6b909698fa4f19dbf4987d83e951421c8e881c3bf3d7b7cdd453e8b2794`.
- Both supplied local APK copies were byte-for-byte identical.
- Vehicle photos show installed AutoKit `2025.11.14.1011`; that installed APK was not extracted.

## Static analysis

JADX 1.5.6 produced readable code for the update check, downloader callbacks, settings fragment, HTTP helper, and APK installer helper. It reported two errors in `Main1Activity.onCreate` and a USB read method; neither was the traced APK installer callback.

The initial static report is [UPDATE-ANALYSIS.txt](UPDATE-ANALYSIS.txt). It records the initial pass before subsequent emulator work. Source line references there refer to the JADX output; the supplied `research/autokit_code*.txt` files were generated with another decompiler and have different formatting.

## Emulator observations

A disposable Android 17 emulator ran the supplied AutoKit APK. The emulator was configured to use a local HTTP proxy. This is a test transport for the same cleartext endpoints; it is not evidence that the actual car has adopted a DHCP DNS override.

1. The standalone launcher implementation was installed with ADB for an initial UI test.
2. Its app grid displayed installed applications, and its Android settings button opened `com.android.settings/.homepage.SettingsHomepageActivity`.
3. The standalone launcher was removed from the emulator before testing delivery through AutoKit.
4. AutoKit checked the local `/a/upgrade/checkApp` endpoint and displayed the local launcher test notes.
5. Selecting Upgrade fetched the launcher from `/a/upgrade/down`.
6. Android's installer requested permission to install unknown apps from AutoKit.
7. Enabling that permission and returning displayed **Install this app? Ocean Android Home**.
8. The emulator disappeared after a tool interruption before final installation was completed. A claim of completed AutoKit installation would therefore be unsupported.

## Actual vehicle network

The router reservation forms and a later client-list screenshot showed:

- `lear-fisker-4g`: `192.168.0.217`.
- `FiskerOcean`: `192.168.0.85`.

The first address responded to ICMP from the Windows host. The second did not; that does not identify its role or prove it was offline. The services were listening at `192.168.0.117` on HTTP 80 and DNS TCP/UDP 53. Windows used a Private network profile and had enabled Python inbound TCP/UDP allow rules.

The HTTP health endpoint, update metadata, and normal DNS forwarding to the router worked locally. At the last inspected logs, no car AutoKit update request had arrived. Later DNS auditing was added to distinguish target overrides, selected-client ordinary DNS, and update-host queries forwarded from other sources. No vehicle installation has been observed.

## Automated checks

The repository includes tests for HTTP metadata/APK matching, package separation, unsupported endpoints, request size rejection, both-car DNS scope, ordinary forwarding, upstream failure, UDP/TCP wire replies, and syntax compatibility. Local test results and GitHub Actions results should be used as service validation, not vehicle validation.

macOS was not available in the original local workspace. The portable runner uses standard Python subprocess and socket APIs. The CI workflow includes macOS so its actual service-test result can be checked after publishing; full Mac-to-car routing still requires a live test.
