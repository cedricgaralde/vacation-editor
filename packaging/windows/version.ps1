# Reads VERSION from packaging/pins.sh, so the installer and the app agree on it.
$Version = (Select-String -Path "$PSScriptRoot\..\pins.sh" -Pattern '^VERSION="(.+)"').Matches[0].Groups[1].Value
