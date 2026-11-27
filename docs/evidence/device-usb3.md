# Device evidence: `USB3 Video` capture card

Collected on 2026-11-27 on the target PC. Reproduce with `tools/usb-probe/uvcdump.ps1`
(hub IOCTLs, no driver changes) and `tools/usb-probe/uvcparse.py`.

## Identity

| Field | Value |
|---|---|
| Composite device | `USB\VID_345F&PID_2131\20210623`, `bcdUSB 0x0320`, `bcdDevice 0x3100` |
| Product string | `USB3 Video` / `USB3 Digital Audio` |
| Chip (inferred) | MacroSilicon MS2131 family (PID 2131, same descriptor layout as MS2130 sticks). Not confirmed from silicon. |
| Link | SuperSpeed 5 Gbps (`IOCTL_USB_GET_NODE_CONNECTION_INFORMATION_EX_V2`: operating at SuperSpeed = true, SS+ = false). The legacy `Speed` field reports "High"; that field cannot express SuperSpeed, ignore it. |
| Port | `Port_#0006.Hub_#0003`, root hub `USB\ROOT_HUB30` on AMD xHCI `VEN_1022&DEV_149C` (CPU-attached Matisse/Vermeer controller, `PCI(0801)#PCI(0003)`) |

## Interfaces and drivers (all Microsoft inbox, no vendor driver)

| Interface | Class | Driver stack | INF |
|---|---|---|---|
| Composite parent | 00/00 | `usbccgp` | `usb.inf` |
| MI_00 video control + MI_01 video streaming | UVC 0x0E | `ksthunk` → `usbvideo` → `usbccgp`, lower filter `WdmCompanionFilter` | `usbvideo.inf`, 10.0.26100.10021 |
| MI_02/03 audio | UAC1 0x01 | `ksthunk` → `usbaudio` → `usbccgp` | `wdma_usb.inf` |
| MI_04 vendor HID | 0x03 | `HidUsb` → "HID-compliant vendor-defined device" | inbox |

No vendor capture software is installed. (The `ENE ... HAL` packages on this PC belong to the RGB
lighting software, not to this card.)

## Video streaming (interface 1)

- Transport: **bulk** endpoint 0x83, 1024-byte packets, SuperSpeed burst 15.
- Formats: **YUY2** (uncompressed 4:2:2, 16 bpp) and **MJPEG**, 12 frame sizes each.
- 1920x1080 and every smaller size: 60 / 50 / 30 / 20 / 10 fps. 2560x1440: 30 fps max. No 4K output.
- Colour matching descriptor: BT.709 primaries, BT.709 transfer, BT.709 matrix.

Full decode: [usb3-uvc-descriptors.txt](usb3-uvc-descriptors.txt). Raw bytes:
[usb3-config-descriptor.bin](usb3-config-descriptor.bin).

## Bandwidth check

YUY2 1080p60 = 1920 × 1080 × 2 B × 60 = 248.8 MB/s ≈ 2.0 Gbit/s of payload. USB 3 Gen 1 bulk
sustains roughly 3.2–3.6 Gbit/s in practice, so uncompressed 1080p60 fits with headroom on this
port. MJPEG is not needed for bandwidth here.

## Host

| Part | Value | Verdict for 1080p60 |
|---|---|---|
| CPU | Ryzen 7 5700X, 8C/16T | Plenty. YUY2→NV12/BGRA at 1080p60 is < 1 ms per frame on GPU and a few ms on one CPU core. |
| RAM | 32 GB | Plenty. |
| GPU | Radeon RX 9070 XT | Plenty. AMF hardware H.264/HEVC/AV1 encode for recording; FSR/frame generation in PushFPS supported. |
| Display | Samsung, 3840x2160 @ 165 Hz | Fine, but 60 fps content on a fixed 165 Hz refresh judders (165/60 = 2.75). Use FreeSync/VRR. |
| USB | CPU-attached AMD xHCI, SuperSpeed link | Correct port. Avoid the Renesas add-in controller and front-panel hubs for comparison runs. |
| OS | Windows 11 Pro Insider 26320 | Insider builds change media stacks between flights; record the build number with every measurement. |
| Frame Server | `EnableFrameServerMode` not set (Windows default) | One of the variables to measure. |

Conclusion: the PC is more than enough for 1080p60 capture, display and recording at the same time.
