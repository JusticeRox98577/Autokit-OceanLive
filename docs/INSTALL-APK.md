# Install Nova through AutoKit, without MTP

## Start here

**If your car has no Manual proxy setting:** open **Install-Nova-DNS.command** (Mac) or **Install-Nova-DNS.cmd** (Windows). Enter the car IP address from your router's client list. The helper runs the local HTTP/DNS services; you still configure your router/hotspot's DHCP DNS to the laptop address it shows. The car must acquire that DNS setting through DHCP. No car proxy/DNS menu is needed. See [DNS mode](#dns-mode) below for the command-line equivalent.

There are two separate steps: configure the **network side** so AutoKit reaches your laptop, then tap **AutoKit → Settings → Recheck updates** on the car and confirm installation. The webpage displays setup and progress; it does not push Nova onto the car by itself.

Download the repository ZIP and extract it. Python 3.9 or newer is needed; the other runtime dependency is included.

The following launchers select **proxy mode**, only for cars that expose Manual proxy controls:

- **Mac:** open `Install-Nova.command`, or run `python3 install_apk.py --nova --mode proxy` in Terminal.
- **Windows:** open `Install-Nova.cmd`, or run `python install_apk.py --nova --mode proxy`.

The helper downloads the current **Nova ICC** release, opens a status page, and waits for AutoKit. No Android SDK, ADB driver, MTP connection, or car-IP entry is needed for this mode.

1. Put the car and laptop on the same Wi-Fi, or connect the car to the laptop's hotspot.
2. In the car's Wi-Fi network settings, select **Manual proxy**. Enter the laptop IP shown on the status page and port **8080**. If several laptop addresses are shown, use the address belonging to the network the car joined.
3. Open **AutoKit → Settings → Recheck updates**. Select the local Nova offer, then **Install → Open** on Android's installer.
4. When finished, put the car's Wi-Fi proxy back to **None** and close the helper with Ctrl+C.

This requires the car's manual Wi-Fi proxy setting to be reachable. Its exact menu availability on the target 2.6 ICC has not been verified. If that setting is absent, use the DNS mode below. The helper does not claim to remotely change the car's Wi-Fi configuration.

## Laptop hotspot: no home-router edits

The laptop can provide the car's Wi-Fi network. The proxy mode above works on that network without reconfiguring the home router or the hotspot's DNS.

- Windows: enable **Settings → Network & internet → Mobile hotspot**, then join it from the car. [Microsoft instructions](https://support.microsoft.com/en-gb/windows/experience/connectivity-networking/use-your-windows-device-as-a-mobile-hotspot).
- Mac: **System Settings → General → Sharing → Internet Sharing** can share a connection such as Ethernet over Wi-Fi. [Apple instructions](https://support.apple.com/en-in/guide/mac-help/mchlp1540/27/mac/27).

Keep an internet connection available for the laptop. A hotspot alone does not redirect requests; the car still needs the Manual proxy setting above, or a working DNS override. The helper does not create the hotspot or silently change OS Internet Sharing settings.

## Install a different APK

Select a local standalone/universal APK:

```sh
python3 install_apk.py --apk "/path/to/app.apk" --mode proxy
```

Or download one from a URL:

```sh
python3 install_apk.py --apk-url "https://example.com/app.apk" --mode proxy
```

An expected checksum can be supplied with `--sha256 HEX_DIGEST`. The Nova preset uses the ICC release API's published size and SHA-256 automatically. The selected APK is served byte for byte; it is not repacked, re-signed, or given a new manifest version.

Run `python3 install_apk.py` without arguments for source/mode prompts. The supplied launchers select Nova and proxy mode directly.

## What is automated

- Fetching the current `app-icc` Nova release, rather than the newer-Android box build.
- Downloading or copying the APK into a temporary serving directory.
- Reading its manifest without an Android SDK and recognizing obvious Android/CPU incompatibility.
- Preparing AutoKit's update metadata and the matching MD5 for its download flow.
- Running the laptop HTTP service/proxy and opening a live status page.
- Discovering the first private-network AutoKit client automatically, then locking the session to that IP.
- Sending the APK to AutoKit's installer flow without MTP.
- Passing ordinary HTTP and HTTPS proxy traffic through; HTTPS is tunneled unchanged, without certificates or decryption.
- Cleaning up temporary files and services when the helper stops.

Users still connect Wi-Fi, set the car's proxy, and tap AutoKit/Android installation controls. The status page reports **APK sent** when transmission finishes; Android provides no installation-success callback to this helper.

## Optional explicit addresses

If interface auto-discovery needs an override:

```sh
python3 install_apk.py --nova --mode proxy --bind LAPTOP_IP --car-ip CAR_IP
```

Repeat `--car-ip` for multiple selected car clients. Without it, proxy mode accepts private-network traffic while waiting and claims the first AutoKit update check. Keep the temporary helper on the intended local network. Port 8080 can be changed with `--http-port` if another application uses it.

## DNS mode

If the car's Wi-Fi proxy setting is unavailable, the helper can run the original DNS approach:

```sh
sudo python3 install_apk.py --nova --mode dns --bind LAPTOP_IP --upstream EXISTING_DNS_IP --car-ip CAR_IP
```

On Windows use `python` and allow Python through the private-network firewall as needed. DNS mode uses TCP/UDP 53 and HTTP 80; macOS may require sudo. Configure this network's DHCP DNS to use the laptop, then reconnect the car. Restore the original DNS before closing the helper.

Built-in laptop hotspot software may already occupy DNS port 53. The helper reports that conflict rather than modifying the OS's DNS proxy or Internet Sharing configuration. A hotspot with no custom DNS setup is not automatically a working DNS-mode installation network. Proxy mode avoids this DNS conflict.

## Status and troubleshooting

| What the page shows | Next step |
| --- | --- |
| Waiting for AutoKit | Confirm the car uses the shown proxy host/port, then press Recheck updates |
| HTTPS proxy traffic, no AutoKit offer | Connectivity is reaching the helper; confirm AutoKit checked for updates. A newer HTTPS-only updater is not intercepted by this helper |
| AutoKit checked; offering the package | Select the local app offer on the car |
| Sending APK | Keep the helper and Wi-Fi running |
| APK sent | Confirm Install/Open on the car's Android installer |
| Transfer interrupted | Check connectivity and retry the update check |
| Another client claimed the session | Restart with `--car-ip` to select the intended car explicitly |
| App rejected by Android | Check the app's compatibility or its signing identity if updating an existing installation |

AutoKit's advertised update version is chosen to appear newer than its client version. That metadata does not change the actual APK's identity, version or signing certificate. Android still decides whether an existing app can be updated.

The native Fisker OTA installer and `fisker-ota.zip` are not used. This helper offers ordinary app APKs through AutoKit on AutoKit-equipped cars. It is not an installation route for stock 2.2 cars without AutoKit.

## Current verification

The Nova ICC download, its published checksum, and manifest inspection were exercised against the live release service on December 8, 2026. Automated tests cover AutoKit metadata/download delivery, proxy forwarding and HTTPS tunneling, car discovery, APK compatibility handling, and unchanged source bytes.

The earlier supplied 2024 AutoKit build reached Android's installer through a local HTTP proxy in an emulator. Actual installation through the newer AutoKit build photographed on a 2.6 car, and accessibility of its manual Wi-Fi proxy setting, remain unverified. See the repository validation record for that distinction.
