param([string]$HubInstance='USB\ROOT_HUB30\5&23f8e3f5&0&0',[int]$Port=6)
$src = @"
using System; using System.Runtime.InteropServices; using Microsoft.Win32.SafeHandles;
public static class UsbQ {
  [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)]
  public static extern SafeFileHandle CreateFile(string n, uint a, uint s, IntPtr sa, uint c, uint f, IntPtr t);
  [DllImport("kernel32.dll", SetLastError=true)]
  public static extern bool DeviceIoControl(SafeFileHandle h, uint code, byte[] inb, int inl, byte[] outb, int outl, out int ret, IntPtr ov);
  public static byte[] Io(SafeFileHandle h, uint code, byte[] inb, int outl){
    byte[] o = new byte[outl]; int r;
    if(!DeviceIoControl(h, code, inb, inb.Length, o, outl, out r, IntPtr.Zero)) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
    Array.Resize(ref o, r); return o; }
}
"@
Add-Type -TypeDefinition $src
$path = '\\?\' + ($HubInstance -replace '\\','#') + '#{f18a0e88-c30c-11d0-8815-00a0c906bed8}'
$h = [UsbQ]::CreateFile($path, 0x40000000, 2, [IntPtr]::Zero, 3, 0, [IntPtr]::Zero)
if($h.IsInvalid){ throw "nao abriu hub $path" }

# Connection info EX
$in = New-Object byte[] 512; [BitConverter]::GetBytes([uint32]$Port).CopyTo($in,0)
$ci = [UsbQ]::Io($h, 0x220448, $in, 512)
$speedNames = @{0='Low';1='Full';2='High';3='Super'}
$bcdUSB = [BitConverter]::ToUInt16($ci,4+2)
"bcdUSB=0x{0:X4} VID=0x{1:X4} PID=0x{2:X4} bcdDevice=0x{3:X4} Speed={4} OpenPipes={5}" -f $bcdUSB,[BitConverter]::ToUInt16($ci,4+8),[BitConverter]::ToUInt16($ci,4+10),[BitConverter]::ToUInt16($ci,4+12),$speedNames[[int]$ci[23]],[BitConverter]::ToUInt32($ci,4+18+1+1+1+2)
# V2 flags
$in2 = New-Object byte[] 16; [BitConverter]::GetBytes([uint32]$Port).CopyTo($in2,0); [BitConverter]::GetBytes([uint32]16).CopyTo($in2,4); [BitConverter]::GetBytes([uint32]7).CopyTo($in2,8)
try { $v2 = [UsbQ]::Io($h, 0x22045C, $in2, 16); $f=[BitConverter]::ToUInt32($v2,12)
  "V2: SupportedProtocols=0x{0:X} OperatingAtSuperSpeed={1} SuperSpeedCapable={2} SS+Operating={3} SS+Capable={4}" -f [BitConverter]::ToUInt32($v2,8),[bool]($f -band 1),[bool]($f -band 2),[bool]($f -band 4),[bool]($f -band 8) } catch { "V2 falhou: $_" }

function Get-Desc([int]$type,[int]$index,[int]$len){
  $b = New-Object byte[] (12+$len)
  [BitConverter]::GetBytes([uint32]$Port).CopyTo($b,0)
  $b[4]=0x80; $b[5]=6
  [BitConverter]::GetBytes([uint16](($type -shl 8) -bor $index)).CopyTo($b,6)
  [BitConverter]::GetBytes([uint16]$len).CopyTo($b,10)
  $r = [UsbQ]::Io($h, 0x220410, $b, 12+$len); return ,($r[12..($r.Length-1)])
}
$hdr = Get-Desc 2 0 9; $total=[BitConverter]::ToUInt16([byte[]]$hdr,2)
$cfg = [byte[]](Get-Desc 2 0 $total)
[IO.File]::WriteAllBytes((Join-Path $PSScriptRoot 'config_desc.bin'), $cfg)
"Config total=$total bytes salvos em config_desc.bin"
foreach($si in 1..3){ try { $s=[byte[]](Get-Desc 3 $si 255); if($s.Length -gt 2){ "String[$si] = " + [Text.Encoding]::Unicode.GetString($s,2,$s[0]-2) } } catch {} }
$h.Close()
