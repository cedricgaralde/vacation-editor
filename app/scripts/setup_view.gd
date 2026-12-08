class_name SetupView
extends Control
## First launch: checks the NVIDIA GPU and downloads what is too big for the installer (NVIDIA's CUDA libraries
## and the Whisper speech model, ~4.5 GB, once). The download runs in the engine's background process, so it
## carries on if this screen is closed and resumes if it was interrupted. Browsing trips and watching vlogs work
## meanwhile; making a vlog waits until it's done.

signal closed
signal ready_changed(ready: bool)

var eng: EngineClient
var status: Dictionary = {}
var _gpu: Label
var _what: Label
var _bar: ProgressBar
var _line: Label
var _err: Label
var _go: Button
var _later: Button
var _timer: Timer
var _t := 0.0
var _done := 0.0
var _rate := 0.0


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var bg := Panel.new()
	bg.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	bg.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.BG, 0))
	add_child(bg)
	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(center)
	var card := PanelContainer.new()
	card.custom_minimum_size.x = 640
	card.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 12, 32, 28))
	center.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 16)
	card.add_child(v)

	var title := Label.new()
	title.text = "Setting up Vacation Editor"
	title.add_theme_font_size_override("font_size", 24)
	v.add_child(title)
	_gpu = Label.new()
	_gpu.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(_gpu)
	_what = _muted("")
	_what.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(_what)
	_bar = ProgressBar.new()
	_bar.custom_minimum_size.y = 10
	_bar.show_percentage = false
	_bar.max_value = 1.0
	v.add_child(_bar)
	_line = _muted("")
	v.add_child(_line)
	_err = Label.new()
	_err.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_err.add_theme_color_override("font_color", AppTheme.DANGER)
	_err.visible = false
	v.add_child(_err)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	row.alignment = BoxContainer.ALIGNMENT_END
	v.add_child(row)
	_later = Button.new()
	_later.text = "Later"
	_later.tooltip_text = "Look around first: trips and finished vlogs work without the download."
	_later.pressed.connect(close)
	row.add_child(_later)
	_go = Button.new()
	_go.theme_type_variation = "PrimaryButton"
	_go.pressed.connect(_on_go)
	row.add_child(_go)

	_timer = Timer.new()
	_timer.wait_time = 1.0
	_timer.timeout.connect(_refresh)
	add_child(_timer)


func open() -> void:
	visible = true
	_timer.start()
	_refresh()


func close() -> void:
	visible = false
	_timer.stop()
	closed.emit()


## the engine's answer to `setup status`, also given by main.gd at launch
func show_status(s: Dictionary) -> void:
	status = s
	var g: Dictionary = s.gpu
	if g.ok:
		_gpu.text = "✓  %s  ·  driver %s" % [g.name, g.driver]
		_gpu.add_theme_color_override("font_color", AppTheme.OK)
	else:
		_gpu.text = "✕  " + str(g.message)
		_gpu.add_theme_color_override("font_color", AppTheme.DANGER)

	var p: Dictionary = s.get("progress", {})
	var state: String = p.get("state", "")
	if s.ready:
		_what.text = "Everything is downloaded." + ("" if g.ok else " Making vlogs still needs a working NVIDIA GPU (above).")
		_bar.value = 1.0
		_line.text = ""
		_err.visible = false
		_go.text = "Start"
		_go.disabled = false
		_later.visible = false
		_timer.stop()
		ready_changed.emit(true)
		return
	var parts := []
	var sources := []
	if not s.cuda:
		parts.append("NVIDIA's CUDA libraries (for fast speech recognition)")
		sources.append("PyPI")
	if not s.whisper:
		parts.append("the Whisper speech model")
		sources.append("Hugging Face")
	_what.text = ("Some parts are too big for the installer, so they're downloaded once: %s, %s in all. They come from %s, are checked against fixed checksums, and stay on this computer.\n\nUntil then you can look around, add trips and watch finished vlogs; making a vlog waits for this." % [
		" and ".join(parts), _gb(s.download_bytes), " and ".join(sources)])
	_later.visible = true
	_err.visible = false
	match state:
		"running":
			var total := float(p.get("total", 1))
			var done := float(p.get("done", 0))
			_bar.value = done / max(total, 1.0)
			_line.text = "%s  ·  %s of %s%s" % [p.get("item", ""), _gb(done), _gb(total), _speed(done, total)]
			_go.text = "Pause"
			_later.text = "Continue in the background"
		"failed", "paused":
			var total := float(p.get("total", 1))
			_bar.value = float(p.get("done", 0)) / max(total, 1.0)
			_line.text = "Paused at %s of %s" % [_gb(float(p.get("done", 0))), _gb(total)] if state == "paused" else ""
			if state == "failed":
				_err.text = str(p.get("message", "The download stopped."))
				_err.visible = true
			_go.text = "Resume download"
			_later.text = "Later"
		_:
			_bar.value = 0.0
			_line.text = "Needs %s of free space; there's %s." % [_gb(s.disk_needed), _gb(s.disk_free)]
			_go.text = "Download (%s)" % _gb(s.download_bytes)
			_later.text = "Later"
	_go.disabled = false


func _on_go() -> void:
	if status.get("ready", false):
		close()
		return
	var running: bool = status.get("progress", {}).get("state", "") == "running"
	_go.disabled = true
	eng.run(PackedStringArray(["setup", "cancel" if running else "start"]), func(r: Dictionary) -> void:
		_go.disabled = false
		if r.ok:
			show_status(r.data)
			if not running:
				_timer.start()
		else:
			_err.text = str(r.error)
			_err.visible = true)


func _refresh() -> void:
	eng.run(PackedStringArray(["setup", "status"]), func(r: Dictionary) -> void:
		if r.ok:
			show_status(r.data))


func _speed(done: float, total: float) -> String:
	var now := Time.get_ticks_msec() / 1000.0
	if now - _t >= 0.9:
		if _t > 0 and done >= _done:
			var r := (done - _done) / (now - _t)
			_rate = r if _rate == 0.0 else _rate * 0.7 + r * 0.3
		_t = now
		_done = done
	if _rate < 1e5:
		return ""
	var left := int((total - done) / _rate)
	return "  ·  %.0f MB/s  ·  about %s left" % [_rate / 1e6, ("%d min" % ceili(left / 60.0)) if left >= 60 else "a minute"]


func _gb(b: float) -> String:
	return "%.1f GB" % (b / 1e9)


func _muted(text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", AppTheme.MUTED)
	return l
