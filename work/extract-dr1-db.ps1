param([string]$ExePath,[string]$ArchivePath,[string]$PlanPath,[string]$OutputDirectory)
$ErrorActionPreference='Stop'
$exeBytes=[IO.File]::ReadAllBytes($ExePath)
$keyText=[Text.Encoding]::ASCII.GetString($exeBytes,0xbf6420+36,64)
$keyBytes=[byte[]]::new(32)
for($i=0;$i -lt 32;$i++){$keyBytes[$i]=[Convert]::ToByte($keyText.Substring($i*2,2),16)}
$aes=[Security.Cryptography.Aes]::Create();$aes.Key=$keyBytes;$aes.Mode='ECB';$aes.Padding='None'
$archive=[IO.File]::OpenRead($ArchivePath)
try {
 foreach($item in (Get-Content -LiteralPath $PlanPath -Raw | ConvertFrom-Json)) {
  if($item.name -notin @('database.bin','database_1.bin','database_patch.bin','language_eng.lng')){throw 'Unexpected extraction name'}
  $null=$archive.Seek([long]$item.offset,'Begin');$buffer=[byte[]]::new([int]$item.stored)
  $done=0
  while($done -lt $buffer.Length){$n=$archive.Read($buffer,$done,$buffer.Length-$done);if($n -eq 0){throw 'Truncated archive'};$done+=$n}
  $decryptor=$aes.CreateDecryptor()
  try{$plain=$decryptor.TransformFinalBlock($buffer,0,$buffer.Length)}finally{$decryptor.Dispose()}
  [IO.File]::WriteAllBytes((Join-Path $OutputDirectory $item.name),$plain[0..([int]$item.size-1)])
 }
}finally{$archive.Dispose();$aes.Dispose()}
