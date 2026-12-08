class_name PlayerView
extends Control
## Plays a finished vlog inside the app (GDE GoZen: FFmpeg decoding through a GDExtension, since Godot alone
## only plays Ogg Theora). Play/pause, a seek bar, the time, and buttons to open the file in the system's
## own player or show it in its folder. Space toggles play.

signal back

const PLAYBACK_SCRIPT := "res://addons/gde_gozen/video_playback.gd"

var _player: Control = null          # VideoPlayback (from the addon)
var _stage: PanelContainer
var _title: Label
var _play_btn: Button
var _seek: HSlider
var _time: Label
var _path := ""
var _length := 0.0


## true when in-app playback is available (the extension was built and loaded)
static func available() -> bool:
	return ClassDB.class_exists("GoZenVideo") and ResourceLoader.exists(PLAYBACK_SCRIPT)


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var bg := Panel.new()
	bg.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	bg.add_theme_stylebox_override("panel", AppTheme.box(Color("#0b0c0e"), 0))
	add_child(bg)
	var root := VBoxContainer.new()
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.add_theme_constant_override("separation", 0)
	add_child(root)

	var head := PanelContainer.new()
	head.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 0, 18, 12))
	root.add_child(head)
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 12)
	head.add_child(hb)
	hb.add_child(_button("← Back", func() -> void: close()))
	_title = Label.new()
	_title.add_theme_font_size_override("font_size", 18)
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	hb.add_child(_title)
	hb.add_child(_button("Open in video player", func() -> void: OS.shell_open(_path)))
	hb.add_child(_button("Show in folder", func() -> void: OS.shell_show_in_file_manager(_path)))

	_stage = PanelContainer.new()
	_stage.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_stage.add_theme_stylebox_override("panel", AppTheme.box(Color.BLACK, 0, 0, 0))
	root.add_child(_stage)

	var bar := PanelContainer.new()
	bar.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 0, 18, 10))
	root.add_child(bar)
	var cb := HBoxContainer.new()
	cb.add_theme_constant_override("separation", 14)
	bar.add_child(cb)
	_play_btn = _button("Pause", func() -> void: toggle())
	_play_btn.custom_minimum_size.x = 90
	_play_btn.theme_type_variation = "PrimaryButton"
	cb.add_child(_play_btn)
	_seek = HSlider.new()
	_seek.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_seek.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_seek.step = 1
	_seek.drag_ended.connect(func(_changed: bool) -> void: _seek_to(int(_seek.value)))
	_seek.value_changed.connect(func(v: float) -> void:
		if not _seek.has_focus():
			return
		if _player and not _player.is_playing:
			_seek_to(int(v)))
	cb.add_child(_seek)
	_time = Label.new()
	_time.add_theme_color_override("font_color", AppTheme.MUTED)
	_time.custom_minimum_size.x = 110
	cb.add_child(_time)


func open(path: String, title: String) -> void:
	_path = path
	_title.text = title
	_time.text = "Loading…"
	_play_btn.text = "Pause"
	visible = true
	_free_player()
	_player = load(PLAYBACK_SCRIPT).new()
	_player.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_player.enable_audio = true
	_player.connect("video_loaded", _on_loaded)
	_player.connect("frame_changed", _on_frame)
	_player.connect("video_ended", func() -> void: _play_btn.text = "Play")
	_stage.add_child(_player)
	_player.set("path", path)


func toggle() -> void:
	if _player == null:
		return
	if _player.is_playing:
		_player.pause()
		_play_btn.text = "Play"
	else:
		_player.play()
		_play_btn.text = "Pause"


func close() -> void:
	_free_player()
	visible = false
	back.emit()


func _on_loaded() -> void:
	_length = _player.get_video_length_float()
	_seek.max_value = max(1, _player.get_video_frame_count() - 1)
	_player.play()


func _on_frame(frame: int) -> void:
	_seek.set_value_no_signal(frame)
	var fps: float = _player.get_video_framerate()
	var t := frame / fps if fps > 0 else 0.0
	_time.text = "%s / %s" % [_clock(t), _clock(_length)]


func _seek_to(frame: int) -> void:
	if _player:
		_player.seek_frame(frame)


func _free_player() -> void:
	if _player:
		if _player.is_playing:
			_player.pause()
		_player.queue_free()
		_player = null


func _unhandled_key_input(e: InputEvent) -> void:
	if visible and e.is_pressed() and e is InputEventKey and (e as InputEventKey).keycode == KEY_SPACE:
		toggle()
		get_viewport().set_input_as_handled()


func _clock(s: float) -> String:
	return "%d:%02d" % [int(s) / 60, int(s) % 60]


func _button(text: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = text
	b.pressed.connect(cb)
	return b
