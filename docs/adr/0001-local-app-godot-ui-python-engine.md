# A local desktop app: Godot UI, Python engine, nothing hosted

The vlog editor becomes an app other people install and run on their own computer: a Godot (GDScript) window for the UI, driving the existing Python pipeline through a small JSON "engine" command that owns all state (Trips, Runs, the queue, the user's Claude key in the OS keychain). Nothing is hosted: footage never leaves the user's machine, and the only outside calls are to Anthropic with the user's own API key (or their Claude Code login).

## Considered Options

- **Hosted, on our GPUs or cloud GPUs started per Run** (users bring their own API key). Rejected: one trip is ~44 GB of footage to upload, every Run costs us GPU time, and we would be holding strangers' API keys and transcripts of their private conversations.
- **Hosted UI talking to a local helper.** Rejected: accounts, a server and a site-to-localhost connection, all to add nothing the local app can't do.
- **A browser UI at localhost.** It was the simpler option and plays MP4 everywhere, but Godot was chosen for a native, custom-designed window that will also suit a drag-and-drop plan editor later. Godot 4 only plays Ogg Theora, so in-app MP4 playback comes from an FFmpeg GDExtension.

## Consequences

- Users need an NVIDIA GPU (the pipeline uses CUDA decode and GPU Whisper): v1 targets Windows and Linux; Mac (Apple Silicon) needs a non-CUDA path and comes later.
- Godot never touches files, keys or processes beyond the engine: the pipeline and `make_vlog.sh` keep working on their own.
- Licensing shapes the build: the app is MIT; in-app MP4 playback uses GDE GoZen compiled against a decode-only, LGPL FFmpeg, and app builds encode with NVIDIA's `h264_nvenc` instead of GPL `libx264`, so both FFmpegs the app carries are LGPL: a decode-only one inside the player, and BtbN's LGPL build (with NVENC) for the pipeline, which also rules out GPL-only filters such as `boxblur` and `eq`. (`make_vlog.sh` may still use x264 locally.) Godot is pinned to 4.7.2.
- Installers carry the UI, Python, the pipeline and FFmpeg (~300 MB), but not NVIDIA's CUDA libraries or the Whisper model (~4.5 GB, beyond GitHub's 2 GiB per release file): the app downloads those once on first launch, pinned by checksum.
