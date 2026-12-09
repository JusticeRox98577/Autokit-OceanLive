# AutoKit OceanLive

An experimental way to install a separate Android launcher on a Fisker Ocean using AutoKit's existing HTTP update workflow. The goal is to open Android apps and settings beyond FiskerHome. Root access is not required or implemented.

This repository contains the launcher APK and source, local HTTP and DNS responders, Windows/macOS startup tools, tests, and the supplied AutoKit research scripts and decompiler excerpts.

## Easy Nova installer — no MTP

**No proxy settings on the car?** Use **Install-Nova-DNS.command** on Mac or **Install-Nova-DNS.cmd** on Windows. Configure the router/hotspot DHCP DNS to the laptop address the helper shows. After the car acquires that DNS setting, tap **AutoKit → Settings → Recheck updates** and confirm installation on the car. The laptop webpage is a setup/status page, not a remote-install button.

**For cars that expose Manual proxy controls:** open **Install-Nova.command** on Mac or **Install-Nova.cmd** on Windows. The helper fetches Nova, opens a status page, and discovers AutoKit when the car checks in.

```sh
python3 install_apk.py --nova --mode proxy
```

Connect the car and laptop to the same network (a laptop hotspot also works as the network), set the car's Wi-Fi **Manual proxy** to the laptop address and **8080**, then use **AutoKit → Recheck updates → Install → Open**. Set the proxy back to None afterward. This mode makes no home-router changes.

The car must expose that manual proxy setting; the exact menu on the target ICC remains unverified. DNS mode is available when a controlled DNS setup is preferred. The helper cannot automatically redirect traffic merely by sharing Wi-Fi.

[Installation guide: Nova, another APK, laptop hotspot, and DNS fallback](docs/INSTALL-APK.md).

## Current status — December 5, 2026

| Check | Result |
| --- | --- |
| Launcher APK build and Android signature verification | Passed |
| Launcher app grid and Android settings button | Worked in an Android 17 emulator |
| Supplied AutoKit accepting local update metadata | Worked in the emulator |
| AutoKit downloading a separate launcher APK and opening Android's installer | Worked in the emulator |
| Allowing installs from AutoKit | Android's standard permission screen opened and was enabled in the emulator |
| Final installation through AutoKit | Not confirmed; the emulator session ended at the install confirmation screen |
| Installation on the actual Fisker | Not verified |
| macOS execution | Source is portable; cross-platform CI records platform test results |

The supplied APK identifies itself as **AutoKit 2024.04.29.1049**. The car's photos show **2025.11.14.1011**. Both local copies supplied for analysis had the same SHA-256. The installed 2025 build may behave differently.

The last local vehicle test had not produced an AutoKit HTTP request at the responder. A router screenshot showed the expected IPs and MACs, but that alone does not establish that the infotainment system is using this DNS service. Hostnames do not prove which device runs AutoKit.

## What the launcher does

**Ocean Android Home** is a separate app with package name `com.justicemw.oceanandroidhome`.

- Displays accessible installed apps and opens their explicit launcher activities.
- Opens Android settings when that settings activity is exposed.
- Lists other accessible home activities and opens the selected one explicitly.
- Offers Android's standard Home selection settings.
- Registers as an optional home app; it does not automatically select itself as the default.
- Requests no Android permissions and runs no network service or background service.

An ordinary Android Home intent still opens the selected default launcher, which can be FiskerHome. The **Other home screens** button uses explicit activities instead. A separate stock Android home screen might not be installed at all; this APK supplies an alternative app launcher.

## How the update test works

```mermaid
sequenceDiagram
    participant Car as Car / AutoKit
    participant DNS as Test computer DNS
    participant HTTP as Test computer HTTP
    participant Installer as Android package installer
    Car->>DNS: api.paplink.cn lookup
    DNS-->>Car: Test computer IPv4, only for selected car IPs
    Car->>HTTP: POST /a/upgrade/checkApp
    HTTP-->>Car: Version, MD5, size, notes, test token
    Car->>HTTP: POST /a/upgrade/down
    HTTP-->>Car: Separate Ocean Android Home APK
    Car->>Installer: Open downloaded APK
    Installer-->>Car: Installation policy / user approval
```

The test responder does not modify AutoKit. It offers the separate launcher through the existing download/install path. Android still controls installation, app permissions, and signing rules.

The original APK contains several update paths. The settings screen's fresh-download callback goes directly to the installer without repeating its cached-file checks. Other prompts compare the file's MD5 with the server-provided `id`. This responder returns a matching MD5. These observations do not establish a signing bypass or root access.

The test metadata advertises version `2026.12.05.0001`, matching the launcher manifest. The update notes identify it as a local launcher installation test, with `forced: 0`.

### DNS scope

Only requests for `api.paplink.cn` from selected car IP addresses get the local override. Other DNS requests go to the existing upstream DNS resolver, normally the router. Non-A queries for the selected update hostname receive empty successful replies to keep this test on IPv4.

The DHCP DNS change applies to clients that acquire that setting. Other devices may therefore use the test computer as a DNS forwarder, even though they do not receive the update-host override. Restore the original DHCP DNS settings before stopping the services.

The HTTP responder serves the fixed launcher APK and app-update metadata. It does not serve dongle firmware; `/a/upgrade/checkBox` returns 404.

## Network values from this session

These are session-specific examples, not addresses every Ocean should use.

| Device | Reserved / observed IPv4 |
| --- | --- |
| Windows test computer | `192.168.0.117` |
| TP-Link BE6500 router / upstream DNS | `192.168.0.1` |
| `lear-fisker-4g` | `192.168.0.217` |
| `FiskerOcean` | `192.168.0.85` |

The runner defaults to the two car IPs above. Override them with repeated `--car-ip` arguments for another setup. The computer and car must share a LAN that permits client-to-client traffic. A laptop can be physically inside the car while both remain connected to the home router. Joining a different car hotspot is not equivalent.

## Run from a MacBook inside the car

You need Python 3.9 or newer. The required DNS library is included in `vendor/`, so runtime setup does not require pip. Building the Android app is optional because the signed APK is included.

1. Clone this repository or download and extract its ZIP from GitHub.
2. Connect the MacBook and parked car to the same router network.
3. Open Terminal in the repository directory and check Python:

   ```sh
   python3 --version
   ```

4. Start both services. Default ports are HTTP 80 and DNS TCP/UDP 53. macOS may require administrator privileges to bind these ports:

   ```sh
   sudo python3 run_test.py --upstream 192.168.0.1
   ```

   The runner determines the local IPv4 used to reach the router and prints it. To choose it explicitly:

   ```sh
   sudo python3 run_test.py --bind YOUR_MAC_LAN_IP --upstream 192.168.0.1      --car-ip 192.168.0.217 --car-ip 192.168.0.85
   ```

5. If macOS asks about incoming connections, allow Python on this LAN. The script does not change firewall settings.
6. From another device on the LAN, open `http://YOUR_MAC_LAN_IP/`. Confirm the local responder message appears.
7. Follow the router procedure below, using the **Mac's printed IP**, not the Windows computer's `192.168.0.117`.

Keep Terminal open and prevent the MacBook from sleeping during the test. The startup script does not change router configuration, operating-system DNS settings, or anything on the car.

### Switching from the Windows host to the Mac

Start and check the Mac service first. Then change router DHCP Primary DNS from the Windows address to the Mac's address and reconnect the car's Wi-Fi. Keep the Windows service available until the car has renewed its DNS settings. The Mac's address must be reserved or otherwise stable for the test.

For a file/port preflight without starting the services, use:

```sh
sudo python3 run_test.py --upstream 192.168.0.1 --check
```

## Run from Windows

Open PowerShell in the repository:

```powershell
python run_test.py --bind 192.168.0.117 --upstream 192.168.0.1
```

Or use the convenience wrapper, whose defaults match this session:

```powershell
.\START-LOCAL-TEST.ps1
```

If the computer's address differs:

```powershell
.\START-LOCAL-TEST.ps1 -Bind YOUR_PC_LAN_IP -Upstream YOUR_ROUTER_IP -CarIP '192.168.0.217','192.168.0.85'
```

Permit Python inbound on the private LAN when Windows asks. DNS requires both UDP and TCP port 53; HTTP uses TCP port 80. No router port forwarding is needed. Existing Python firewall rules and the Private network profile were confirmed on the original Windows test host; that does not establish firewall access on another computer.

## TP-Link BE6500 setup

1. Confirm both car reservations are saved and check the live client list after the car reconnects.
2. Record the existing DHCP Primary and Secondary DNS values so they can be restored.
3. Open the router at [192.168.0.1](http://192.168.0.1/) or its configured management address.
4. Go to **Advanced → Network → DHCP Server**.
5. Temporarily set **Primary DNS** to the test computer's current LAN IPv4. Leave Secondary DNS blank if supported; an independent secondary resolver can bypass this test's override.
6. Leave the router's **Internet/WAN DNS** settings unchanged. Ordinary DNS queries forward to the router; changing its upstream DNS back to this computer could create a loop.
7. Save, then disconnect/reconnect the car's Wi-Fi to renew its DHCP settings. Confirm its IP still matches an allowed `--car-ip`.
8. Open AutoKit settings and press **Recheck updates**.
9. Watch the DNS console and `http-test.log`. A matching DNS lookup should say `override`, followed by an HTTP `/a/upgrade/checkApp` request.
10. If offered the clearly labeled local test update, select it. If Android permits installation, allow AutoKit as an app-install source when prompted, then install **Ocean Android Home** and choose **Open**.

The vehicle's installed build or policy may block this sequence. Downloading the APK on a phone installs it on the phone, not on the Fisker.

Reference: [TP-Link BE400 / BE6500 user guide](https://static.tp-link.com/upload/manual/2024/202407/20240725/1910013703_Archer%20BE400%26BE6500_UG_REV1.0.0.pdf), DHCP Server settings.

## Logs and troubleshooting

Logs are local and excluded from Git. Request bodies, vehicle identifiers in the POST body, and authorization headers are not logged. DNS audit entries identify the client and whether the hostname is the update hostname; other domain names are omitted.

| Observation | What to check |
| --- | --- |
| No DNS entries from either car | DHCP DNS assignment, Wi-Fi renewal, current client IP, computer firewall, and client isolation |
| Car logs show other DNS but no update-host lookup | The app may have a cached address, may not have checked yet, or may use another endpoint in the installed build |
| Update-host lookup comes from the router and says `forward` | The router is resolving on behalf of a client; confirm DHCP DNS assignment rather than adding the router to the car allowlist |
| DNS says `override`, no HTTP request | Cached routing, HTTP reachability, app behavior, or a different transport/endpoint |
| HTTP check arrives, no APK download | The client may reject the metadata or not offer/select the update |
| APK downloads, installation is blocked | Android's unknown-source permission or vehicle installation policy |
| AutoKit says already up to date | Check the logs before assuming it contacted this computer |
| FiskerOcean does not answer ping | ICMP failure alone does not establish that the device is offline |
| Port binding error | Incorrect bind IP, another DNS/HTTP server, or missing privileges on macOS |
| Other LAN clients lose DNS | Confirm the service and upstream router are reachable; restore original DHCP DNS before stopping |

A newer installed build may use another hostname, HTTPS, DNS caching, or additional package checks. The analysis of the supplied APK does not prove those behaviors for the installed build.

## Roll back

1. Restore the router's original DHCP DNS values first.
2. Reconnect the car's Wi-Fi to renew its network settings. Other clients that renewed their leases may also need reconnection or DHCP renewal.
3. Once clients no longer depend on the test DNS server, stop it with **Ctrl+C**.
4. Recheck AutoKit over normal connectivity if needed. The local DNS override uses a 10-second TTL; the app may retain its own update metadata or network cache.
5. If you selected Ocean Android Home as default, select FiskerHome in Android Home selection before removing the helper. Otherwise it remains a separate installed app and does not alter the default launcher automatically.

## Build the launcher

Requirements: JDK 17+, Android SDK platform `android-35`, and Build Tools `36.0.0`, or explicit alternatives supported by the script.

```sh
python3 build_launcher.py --sdk /path/to/Android/sdk --java-home /path/to/jdk
```

Windows example:

```powershell
python build_launcher.py --sdk "$env:LOCALAPPDATA\Android\Sdk" --java-home "C:\path\to\jdk"
```

The build compiles Java, produces DEX, packages and aligns the APK, signs it, then runs `apksigner verify` and `aapt dump badging`. It writes `OceanAndroidHome-1.0.apk` at the repository root.

A local `launcher-debug.keystore` is generated if absent and is excluded from Git. Keep your own key if you need to update your own installed build. A new key will not update an installation signed with another key. It cannot sign a replacement AutoKit. The checked-in APK can be used without building.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests exercise real HTTP replies and APK bytes, metadata integrity, refusal to serve dongle endpoints, both car addresses, other-client forwarding, DNS upstream failure, UDP/TCP DNS packets, audit failure handling, and Python 3.9 syntax compatibility. GitHub Actions runs them on Linux, macOS, and Windows with Python 3.11.

These tests do not emulate the car's customized package installer or prove installation on the vehicle. See [validation notes](docs/VALIDATION.md).

## Repository contents

| Path | Contents |
| --- | --- |
| `OceanAndroidHome-1.0.apk` | Signed standalone launcher |
| `launcher/` | Manifest, resources, Java source |
| `build_launcher.py` | Portable Android SDK build script |
| `install_apk.py` | Nova/custom APK helper, automatic car discovery, HTTP proxy/DNS modes, status page |
| `apk_info.py` | Standalone APK manifest and ABI reader |
| `Install-Nova.command`, `Install-Nova.cmd` | Simple Mac/Windows launchers |
| `run_test.py` | Original fixed-launcher HTTP/DNS test supervisor |
| `START-LOCAL-TEST.ps1` | Windows convenience wrapper |
| `dns_responder.py` | Car-IP-scoped update-host DNS override and DNS forwarding |
| `update_responder.py` | Local test metadata and APK delivery |
| `vendor/` | dnslib 0.9.26 runtime and license |
| `tests/` | Service and compatibility tests |
| `research/` | Supplied analysis scripts, code excerpts, URL lists |
| `docs/` | Static findings and validation record |
| `SHA256SUMS` | Included launcher hash; sample hash is in validation notes |

The original third-party AutoKit APK is kept local rather than included here. To rerun the research helpers, put your copy at `research/AutoKit.apk`, install `requirements-research.txt` in a virtual environment, then run the helpers from that directory. The scripts regenerate their corresponding `autokit_code*.txt` files.

The decompiler excerpts are research data from AutoKit, not maintained launcher source. No signing keys, credentials, network traffic logs, or router screenshots are included. The vendored DNS library retains its own license. This project is not an official Fisker or Carlinkit update service.
