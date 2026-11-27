# usb-probe

Read-only tools to see what a USB capture card offers. They do not install or change drivers.

1. Find the card's hub and port: Device Manager → the card's composite device → Details →
   "Parent" (the hub instance id) and "Location information" (`Port_#000N`).
2. Dump the descriptors (Windows PowerShell; no admin needed):

   ```powershell
   .\uvcdump.ps1 -HubInstance 'USB\ROOT_HUB30\5&23f8e3f5&0&0' -Port 6
   ```

   It prints the link speed (look at `OperatingAtSuperSpeed` in the V2 line; the legacy `Speed`
   field cannot show SuperSpeed) and writes `config_desc.bin` next to the script.
3. Decode the UVC formats:

   ```powershell
   python -I uvcparse.py config_desc.bin
   ```
