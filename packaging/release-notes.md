Vacation Editor turns a trip's clips into a finished travel vlog, on your own computer.

**Needs:** an NVIDIA graphics card (driver 525 or newer on Linux, 528 or newer on Windows), about 10 GB of free
space, and either an Anthropic API key or Claude Code.

**Download**
- Windows: `VacationEditor-…-setup.exe`. It isn't signed yet, so Windows SmartScreen may say "Windows protected
  your PC": choose **More info → Run anyway**.
- Linux: `VacationEditor-…-x86_64.AppImage`. Make it executable (`chmod +x`, or Properties → Allow executing)
  and open it.

**First launch:** the app checks your graphics card and downloads NVIDIA's CUDA libraries and the Whisper speech
model once (about 4.5 GB, checked against fixed checksums). You can look around while it downloads.

`SHA256SUMS.txt` lists the checksum of each file.
