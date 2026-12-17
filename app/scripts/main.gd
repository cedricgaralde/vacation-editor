extends Control
## Vacation Editor's main window: Trips on the left; the selected Trip, its notes and its Runs on the right.
## Every action is an engine command (EngineClient); Runs that are queued or being made are polled for progress.
##
## Testing: godot --path app -- --screenshot=out.png [--select=0] [--open=new|settings|privacy|setup|review|player]

const STEPS := 8
const LOOK_LUT := 4                    # the Look list's "Custom LUT file…" item
const LUT_ITEM := "Custom LUT file (.cube)…"
const STATE_LABEL := {"queued": "Waiting", "running": "Making", "review": "Ready for review", "done": "Done",
	"failed": "Failed", "cancelled": "Cancelled"}

var eng: EngineClient
var info: Dictionary = {}
var trips: Array = []
var runs: Array = []
var trip_id := ""
var _poll_tick := 0

# widgets
var trip_list: VBoxContainer
var trip_group := ButtonGroup.new()
var detail: VBoxContainer
var empty_note: Label
var header_status: Label
var trip_name: LineEdit
var trip_meta: Label
var trip_status: HBoxContainer
var notes_edit: TextEdit
var music_label: Label
var runs_box: VBoxContainer
var alert_dialog: AcceptDialog
var confirm_dialog: ConfirmationDialog
var new_dialog: ConfirmationDialog
var settings_dialog: AcceptDialog
var privacy_dialog: AcceptDialog
var folder_dialog: FileDialog
var music_dialog: FileDialog
var lut_dialog: FileDialog
var nv := {}          # new-vlog dialog controls
var st := {}          # settings dialog controls
var _folder_purpose := ""
var player: PlayerView
var review: ReviewView
var review_run := ""
var setup: SetupView
var setup_ready := true
var setup_btn: Button


func _ready() -> void:
	theme = AppTheme.build()
	eng = EngineClient.new()
	add_child(eng)
	_build()
	if not eng.available():
		empty_note.text = "The editing engine wasn't found.\nExpected Python at %s\nand the engine at %s" % [eng.python, eng.engine]
		return
	var r := eng.run_now(PackedStringArray(["info"]))
	if r.ok:
		info = r.data
		_update_header()
	var ss := eng.run_now(PackedStringArray(["setup", "status"]))
	if ss.ok:
		setup_ready = ss.data.ready
		setup.show_status(ss.data)
		if not ss.data.ready or not ss.data.gpu.ok:      # first launch (or no usable GPU): say so up front
			setup.open()
		_update_header()
	var s := eng.run_now(PackedStringArray(["settings"]))
	refresh_trips(true)
	var poll := Timer.new()
	poll.wait_time = 1.5
	poll.autostart = true
	poll.timeout.connect(_poll)
	add_child(poll)
	if s.ok and not s.data.get("privacy_seen", false):
		privacy_dialog.popup_centered(Vector2i(620, 0))
	_test_mode.call_deferred()


# ---------- layout ----------
func _build() -> void:
	var bg := Panel.new()
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	bg.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.BG, 0))
	add_child(bg)
	var root := VBoxContainer.new()
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.add_theme_constant_override("separation", 0)
	add_child(root)

	# header
	var head := PanelContainer.new()
	head.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 0, 18, 12))
	root.add_child(head)
	var hb := HBoxContainer.new()
	head.add_child(hb)
	var title := Label.new()
	title.text = "Vacation Editor"
	title.add_theme_font_size_override("font_size", 20)
	hb.add_child(title)
	hb.add_child(_spacer())
	header_status = _muted("")
	hb.add_child(header_status)
	setup_btn = _button("Finish setup", func() -> void: setup.open(), true)
	setup_btn.visible = false
	hb.add_child(setup_btn)
	hb.add_child(_button("Settings", func() -> void: _open_settings()))

	var split := HSplitContainer.new()
	split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	split.split_offset = 300
	root.add_child(split)

	# left: trips
	var left := PanelContainer.new()
	left.custom_minimum_size.x = 280
	left.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 0, 14, 14))
	split.add_child(left)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 10)
	left.add_child(lv)
	lv.add_child(_heading("Trips"))
	var tl_scroll := ScrollContainer.new()
	tl_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tl_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	lv.add_child(tl_scroll)
	trip_list = VBoxContainer.new()
	trip_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	trip_list.add_theme_constant_override("separation", 6)
	tl_scroll.add_child(trip_list)
	lv.add_child(_button("Add a trip…", func() -> void: _pick_folder("add"), true))

	# right: the selected trip
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	split.add_child(scroll)
	var pad := MarginContainer.new()
	pad.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for side in ["left", "right", "top", "bottom"]:
		pad.add_theme_constant_override("margin_" + side, 26)
	scroll.add_child(pad)
	var right := VBoxContainer.new()
	right.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pad.add_child(right)
	empty_note = _muted("Add a trip: pick the folder that holds its clips (subfolders such as one per day are fine).\nThe footage stays where it is and is only ever read.")
	empty_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	right.add_child(empty_note)
	detail = VBoxContainer.new()
	detail.add_theme_constant_override("separation", 14)
	detail.visible = false
	right.add_child(detail)
	_build_detail()
	review = ReviewView.new()
	review.visible = false
	add_child(review)
	review.back.connect(func() -> void: review.visible = false)
	review.render.connect(func() -> void:
		_act("render", review_run)
		review.visible = false)
	review.replan.connect(func() -> void:
		_confirm("Make a new plan for this vlog? Claude plans the edit again from the same analysis (the footage isn't looked at again). If you changed the plan by hand, your version is kept as a backup.",
			func() -> void:
				_act("replan", review_run)
				review.visible = false))
	player = PlayerView.new()
	player.visible = false
	add_child(player)
	setup = SetupView.new()
	setup.eng = eng
	setup.visible = false
	add_child(setup)
	setup.ready_changed.connect(func(ok: bool) -> void:
		setup_ready = ok
		_update_header())
	_build_dialogs()


func _build_detail() -> void:
	trip_name = LineEdit.new()
	trip_name.add_theme_font_size_override("font_size", 26)
	trip_name.add_theme_stylebox_override("normal", AppTheme.box(Color(0, 0, 0, 0), 6, 0, 2))
	trip_name.add_theme_stylebox_override("focus", AppTheme.box(Color(0, 0, 0, 0), 6, 0, 2, AppTheme.LINE))
	trip_name.text_submitted.connect(func(t: String) -> void: _update_trip(["--name", t]))
	trip_name.focus_exited.connect(func() -> void:
		var t: Variant = _trip()
		if t and trip_name.text != t.name:
			_update_trip(["--name", trip_name.text]))
	detail.add_child(trip_name)
	trip_meta = _muted("")
	detail.add_child(trip_meta)
	trip_status = HBoxContainer.new()
	detail.add_child(trip_status)

	var card := _card()
	detail.add_child(card)
	var cv := card.get_child(0) as VBoxContainer
	cv.add_child(_heading("Trip notes"))
	cv.add_child(_muted("Places, people and what happened. The planner treats them as facts, and place labels only use names written here."))
	notes_edit = TextEdit.new()
	notes_edit.custom_minimum_size.y = 110
	notes_edit.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	notes_edit.placeholder_text = "e.g. Day 1: Zhujiajiao water town. Day 3: Universal Beijing with Ana and Paolo…"
	cv.add_child(notes_edit)
	var nb := HBoxContainer.new()
	cv.add_child(nb)
	nb.add_child(_button("Save notes", func() -> void: _update_trip(["--notes", notes_edit.text], "Notes saved.")))
	nb.add_child(_spacer())
	music_label = _muted("")
	nb.add_child(music_label)
	nb.add_child(_button("Change music…", func() -> void: music_dialog.popup_centered_ratio(0.7)))

	var rh := HBoxContainer.new()
	detail.add_child(rh)
	rh.add_child(_heading("Vlogs"))
	rh.add_child(_spacer())
	rh.add_child(_button("New vlog…", func() -> void: _open_new_vlog(), true))
	runs_box = VBoxContainer.new()
	runs_box.add_theme_constant_override("separation", 10)
	detail.add_child(runs_box)

	var danger := HBoxContainer.new()
	detail.add_child(danger)
	danger.add_child(_spacer())
	danger.add_child(_button("Delete this trip's analysis…", func() -> void:
		_confirm("Delete the transcripts, contact sheets and plans made for this trip? Finished vlogs in your Videos folder are kept; making a new vlog analyses the footage again.",
			func() -> void: eng.run(PackedStringArray(["trips", "delete-analysis", trip_id]), _after_action.bind("Analysis deleted.")))))
	danger.add_child(_button("Remove trip…", func() -> void:
		_confirm("Remove this trip from Vacation Editor? Its footage and finished vlogs are not touched.",
			func() -> void: eng.run(PackedStringArray(["trips", "remove", trip_id]), func(r: Dictionary) -> void:
				if _ok(r):
					trip_id = ""
					refresh_trips()))))


func _build_dialogs() -> void:
	alert_dialog = AcceptDialog.new()
	alert_dialog.title = "Vacation Editor"
	add_child(alert_dialog)
	confirm_dialog = ConfirmationDialog.new()
	confirm_dialog.title = "Are you sure?"
	add_child(confirm_dialog)

	folder_dialog = FileDialog.new()
	folder_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
	folder_dialog.access = FileDialog.ACCESS_FILESYSTEM
	folder_dialog.use_native_dialog = true
	folder_dialog.dir_selected.connect(_on_folder)
	add_child(folder_dialog)
	music_dialog = FileDialog.new()
	music_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	music_dialog.access = FileDialog.ACCESS_FILESYSTEM
	music_dialog.use_native_dialog = true
	music_dialog.filters = PackedStringArray(["*.mp3, *.m4a, *.wav, *.flac ; Music"])
	music_dialog.file_selected.connect(func(p: String) -> void: _update_trip(["--music", p], "Music changed."))
	add_child(music_dialog)
	lut_dialog = FileDialog.new()
	lut_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	lut_dialog.access = FileDialog.ACCESS_FILESYSTEM
	lut_dialog.use_native_dialog = true
	lut_dialog.filters = PackedStringArray(["*.cube ; 3D LUT"])
	lut_dialog.file_selected.connect(_on_lut)
	lut_dialog.canceled.connect(func() -> void:
		if nv.lut == "":
			nv.look.select(0))
	add_child(lut_dialog)

	# new vlog
	new_dialog = ConfirmationDialog.new()
	new_dialog.title = "New vlog"
	new_dialog.ok_button_text = "Start"
	new_dialog.confirmed.connect(_start_vlog)
	new_dialog.get_ok_button().theme_type_variation = "PrimaryButton"
	add_child(new_dialog)
	var nvb := VBoxContainer.new()
	nvb.add_theme_constant_override("separation", 10)
	new_dialog.add_child(nvb)
	nv.style = _option(nvb, "Style", ["Cinematic — atmospheric, sound bridges, speed ramps", "Classic — fast, punchy, no effects"])
	nv.look = _option(nvb, "Look", ["The style's own", "Warm film", "Teal & orange", "Clean & bright", LUT_ITEM, "No look"])
	nv.lut = ""
	nv.look.item_selected.connect(func(i: int) -> void:
		if i == LOOK_LUT:
			lut_dialog.popup_centered())
	nv.length = _option(nvb, "Length", ["Automatic (4–5 min, shorter for little footage)", "2–3 min", "3–4 min", "4–5 min", "5–6 min"])
	nv.beat = _check(nvb, "Cut on the music's beat", true)
	nv.vertical = _check(nvb, "Use clips filmed upright on a phone", true)
	nv.cards = _check(nvb, "Show chapter cards (each section's name on screen)", false)
	nv.review = _check(nvb, "Stop for review before rendering", true)
	nv.cost = _muted("")
	nv.cost.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	nv.cost.custom_minimum_size.x = 520
	nvb.add_child(nv.cost)

	# settings
	settings_dialog = AcceptDialog.new()
	settings_dialog.title = "Settings"
	settings_dialog.ok_button_text = "Close"
	add_child(settings_dialog)
	var sv := VBoxContainer.new()
	sv.add_theme_constant_override("separation", 10)
	settings_dialog.add_child(sv)
	sv.add_child(_heading("Claude"))
	st.mode = _option(sv, "Connect with", ["Automatic (API key if saved, else Claude Code)", "My Anthropic API key", "Claude Code on this computer"])
	st.mode.item_selected.connect(func(i: int) -> void:
		eng.run(PackedStringArray(["settings", "--claude", ["auto", "api", "cli"][i]]), func(_r: Dictionary) -> void: _refresh_info()))
	var kb := HBoxContainer.new()
	sv.add_child(kb)
	st.key = LineEdit.new()
	st.key.secret = true
	st.key.placeholder_text = "sk-ant-…"
	st.key.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	kb.add_child(st.key)
	kb.add_child(_button("Save key", _save_key))
	kb.add_child(_button("Remove key", func() -> void:
		eng.run(PackedStringArray(["key", "delete"]), func(_r: Dictionary) -> void: _refresh_info())))
	st.key_state = _muted("")
	sv.add_child(st.key_state)
	sv.add_child(_muted("The key is kept in your system's keychain and only ever sent to Anthropic."))
	sv.add_child(_heading("Rendering"))
	st.encoder = _option(sv, "Encoder", ["NVIDIA (fast)", "x264 (slower, CPU)"])
	st.encoder.item_selected.connect(func(i: int) -> void:
		eng.run(PackedStringArray(["settings", "--encoder", ["nvenc", "x264"][i]])))
	var vb := HBoxContainer.new()
	sv.add_child(vb)
	st.videos = _muted("")
	st.videos.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_child(st.videos)
	vb.add_child(_button("Change…", func() -> void: _pick_folder("videos")))

	# privacy (first launch)
	privacy_dialog = AcceptDialog.new()
	privacy_dialog.title = "Before you start"
	privacy_dialog.ok_button_text = "Got it"
	privacy_dialog.dialog_autowrap = true
	privacy_dialog.dialog_text = ("Vacation Editor works on this computer. Your footage is only ever read, and it never leaves your computer.\n\n"
		+ "The only thing sent anywhere is what Claude needs to plan the edit: small contact sheets of your clips, "
		+ "transcripts of what's said in them, and your trip notes. They go to Anthropic, through your own API key "
		+ "or your Claude Code login, and nowhere else. There's no tracking or analytics.\n\n"
		+ "Transcripts can contain private conversations. Each trip has a \"Delete this trip's analysis\" button that clears them.")
	privacy_dialog.confirmed.connect(func() -> void: eng.run(PackedStringArray(["settings", "--privacy-seen"])))
	privacy_dialog.get_ok_button().theme_type_variation = "PrimaryButton"
	add_child(privacy_dialog)


# ---------- data ----------
func refresh_trips(select_first := false) -> void:
	eng.run(PackedStringArray(["trips", "list"]), func(r: Dictionary) -> void:
		if not _ok(r):
			return
		trips = r.data
		for c in trip_list.get_children():
			c.queue_free()
		if trip_id == "" and select_first and not trips.is_empty():
			trip_id = trips[0].id
		var found := false
		for t in trips:
			var badge := "" if t.status == "ok" else ("  ⚠" if t.status == "changed" else "  ✕")
			var b := Button.new()
			b.theme_type_variation = "TripButton"
			b.toggle_mode = true
			b.button_group = trip_group
			b.alignment = HORIZONTAL_ALIGNMENT_LEFT
			b.text = "%s%s\n%d clips · %s GB" % [t.name, badge, t.clip_count, t.size_gb]
			b.button_pressed = t.id == trip_id
			var tid: String = t.id
			b.pressed.connect(func() -> void: _select_trip(tid))
			trip_list.add_child(b)
			found = found or t.id == trip_id
		if found:
			_show_trip()
		else:
			trip_id = ""
			detail.visible = false
			empty_note.visible = true)


func refresh_runs() -> void:
	if trip_id == "":
		return
	eng.run(PackedStringArray(["runs", "list", "--trip", trip_id]), func(r: Dictionary) -> void:
		if _ok(r, false):
			runs = r.data
			_show_runs())


func _poll() -> void:
	_poll_tick += 1
	var busy := runs.any(func(r: Dictionary) -> bool: return r.state in ["queued", "running"])
	if busy or _poll_tick % 6 == 0:
		refresh_runs()


func _refresh_info() -> void:
	eng.run(PackedStringArray(["info"]), func(r: Dictionary) -> void:
		if r.ok:
			info = r.data
			_update_header()
			_fill_settings())


func _trip() -> Variant:
	for t in trips:
		if t.id == trip_id:
			return t
	return null


# ---------- the selected trip ----------
func _select_trip(id: String) -> void:
	trip_id = id
	_show_trip()


func _show_trip() -> void:
	var t: Variant = _trip()
	if t == null:
		return
	empty_note.visible = false
	detail.visible = true
	trip_name.text = t.name
	trip_meta.text = "%d clips · %s GB · %s" % [t.clip_count, t.size_gb, t.folder]
	notes_edit.text = t.notes
	music_label.text = "Music: " + (t.music.get_file() if t.music != "" else "none")
	for c in trip_status.get_children():
		c.queue_free()
	if t.status == "missing":
		trip_status.add_child(_tag("Footage not found in that folder", AppTheme.DANGER))
		trip_status.add_child(_button("Locate folder…", func() -> void: _pick_folder("locate")))
	elif t.status == "changed":
		trip_status.add_child(_tag("%d clips added, %d gone since this trip was set up" % [t.added, t.removed], AppTheme.ACCENT))
		trip_status.add_child(_button("Use the folder as it is now", func() -> void: _update_trip([], "Clip list updated.")))
	else:
		trip_status.add_child(_tag("All clips found", AppTheme.OK))
	runs = []
	_show_runs()
	refresh_runs()


func _show_runs() -> void:
	for c in runs_box.get_children():
		c.queue_free()
	if runs.is_empty():
		runs_box.add_child(_muted("No vlogs yet. Press “New vlog…” to make one."))
		return
	var ordered := runs.duplicate()
	ordered.reverse()                                       # newest first
	for r in ordered:
		runs_box.add_child(_run_card(r))


func _run_card(r: Dictionary) -> Control:
	var card := _card()
	var v := card.get_child(0) as VBoxContainer
	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = r.name
	title.add_theme_font_size_override("font_size", 17)
	top.add_child(title)
	top.add_child(_spacer())
	top.add_child(_tag(STATE_LABEL.get(r.state, r.state), _state_color(r.state)))

	var o: Dictionary = r.options
	var bits := [o.style.capitalize()]
	if o.look == "custom":
		bits.append("%s LUT" % o.get("lut_name", "custom"))
	elif o.look != "":
		bits.append(o.look + " look")
	if o.chapter_cards:
		bits.append("chapter cards")
	if not o.beat:
		bits.append("not on the beat")
	if o.skip_vertical:
		bits.append("no vertical clips")
	if r.get("claude_usd", 0) > 0:
		bits.append("Claude $%.2f" % r.claude_usd)
	v.add_child(_muted(" · ".join(bits)))

	if r.state in ["running", "queued"]:
		var bar := ProgressBar.new()
		bar.max_value = 1.0
		bar.show_percentage = false
		bar.custom_minimum_size.y = 8
		var line := "Waiting in line (%d)" % r.queue_position if r.state == "queued" and r.queue_position else "Starting…"
		var stp: Variant = r.get("step")
		if r.state == "running" and stp != null:
			var frac := 0.0
			var prog: Variant = r.get("progress")
			var detail_txt := ""
			if prog != null and prog.key == stp.key and prog.total > 0:
				frac = float(prog.done) / prog.total
				detail_txt = " · %d/%d" % [prog.done, prog.total]
			bar.value = (stp.index - 1 + frac) / STEPS
			line = "Step %d of %d: %s%s" % [stp.index, STEPS, stp.label, detail_txt]
		v.add_child(bar)
		v.add_child(_muted(line))
	elif r.state == "failed":
		var msg := _muted(r.get("message", "Something went wrong."))
		msg.add_theme_color_override("font_color", AppTheme.DANGER)
		msg.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		v.add_child(msg)
	elif r.state == "done" and r.get("result"):
		var res: Dictionary = r.result
		v.add_child(_muted("%d:%02d long · %d MB · saved to %s" % [int(res.video_s) / 60, int(res.video_s) % 60,
			int(res.size_mb), r.output.get_base_dir()]))
	elif r.state == "review":
		v.add_child(_muted("The edit is planned. Render it as it is, or make a new plan."))

	var acts := HBoxContainer.new()
	acts.add_theme_constant_override("separation", 8)
	v.add_child(acts)
	var id: String = r.id
	match r.state:
		"queued", "running":
			acts.add_child(_button("Cancel", _act.bind("cancel", id)))
		"review":
			acts.add_child(_button("Render", _act.bind("render", id), true))
			acts.add_child(_button("Review the plan", _open_review.bind(id, r.name)))
			acts.add_child(_button("Make a new plan", _act.bind("replan", id)))
		"done":
			acts.add_child(_button("Play", _play.bind(r.output, r.name), true))
			acts.add_child(_button("Show in folder", func() -> void: OS.shell_show_in_file_manager(r.output)))
			acts.add_child(_button("Review the plan", _open_review.bind(id, r.name)))
			acts.add_child(_button("Make a new plan", _act.bind("replan", id)))
		"failed", "cancelled":
			acts.add_child(_button("Try again", _act.bind("retry", id), true))
			acts.add_child(_button("Remove", _act.bind("remove", id)))
	return card


func _play(path: String, title: String) -> void:
	if PlayerView.available():
		player.open(path, title)
	else:                                    # the playback extension isn't built: use the system's player
		OS.shell_open(path)


func _open_review(id: String, run_name: String) -> void:
	review_run = id
	review.loading(run_name)
	review.visible = true
	eng.run(PackedStringArray(["runs", "review", id]), func(r: Dictionary) -> void:
		if review_run != id or not review.visible:
			return
		if r.ok:
			review.show_plan(r.data)
		else:
			review.failed(str(r.error)))


func _act(what: String, id: String) -> void:
	eng.run(PackedStringArray(["runs", what, id]), func(r: Dictionary) -> void:
		if _ok(r):
			refresh_runs())


func _update_trip(args: Array, done_msg := "") -> void:
	var a := PackedStringArray(["trips", "update", trip_id])
	a.append_array(PackedStringArray(args))
	eng.run(a, func(r: Dictionary) -> void:
		if _ok(r):
			refresh_trips()
			if done_msg != "":
				_toast(done_msg))


# ---------- new vlog ----------
func _open_new_vlog() -> void:
	if not setup_ready:                      # the CUDA libraries / Whisper model aren't downloaded yet
		setup.open()
		return
	nv.cost.text = "Estimating the Claude cost…"
	new_dialog.popup_centered(Vector2i(600, 0))
	eng.run(PackedStringArray(["estimate", "--trip", trip_id]), func(r: Dictionary) -> void:
		if not r.ok:
			nv.cost.text = ""
		elif r.data.claude == "api":
			nv.cost.text = "Estimated Claude cost: about $%.2f–%.2f, billed to your API key. The footage is analysed once; new plans later cost less." % [r.data.low_usd, r.data.high_usd]
		else:
			nv.cost.text = "Uses your Claude Code plan on this computer, so there's no per-vlog bill.")


func _on_lut(path: String) -> void:
	nv.lut = path
	nv.look.set_item_text(LOOK_LUT, "Custom LUT: " + path.get_file())
	nv.look.select(LOOK_LUT)


func _start_vlog() -> void:
	var a := PackedStringArray(["runs", "create", "--trip", trip_id, "--style", ["cinematic", "classic"][nv.style.selected]])
	var look: String = ["", "film", "teal", "clean", "custom", "none"][nv.look.selected]
	if look == "custom":
		a.append_array(["--lut", nv.lut])
	elif look != "":
		a.append_array(["--look", look])
	var length: String = ["", "2:00–3:00", "3:00–4:00", "4:00–5:00", "5:00–6:00"][nv.length.selected]
	if length != "":
		a.append_array(["--length", length])
	if not nv.beat.button_pressed:
		a.append("--no-beat")
	if not nv.vertical.button_pressed:
		a.append("--skip-vertical")
	if nv.cards.button_pressed:
		a.append("--chapter-cards")
	if not nv.review.button_pressed:
		a.append("--no-review")
	eng.run(a, func(r: Dictionary) -> void:
		if _ok(r):
			refresh_runs())


# ---------- settings ----------
func _open_settings() -> void:
	_fill_settings()
	settings_dialog.popup_centered(Vector2i(620, 0))


func _save_key() -> void:
	var k: String = st.key.text.strip_edges()
	st.key.text = ""
	var done := func(r: Dictionary) -> void:
		if _ok(r):
			_refresh_info()
	eng.run(PackedStringArray(["key", "set"]), done, k)


func _fill_settings() -> void:
	if info.is_empty():
		return
	eng.run(PackedStringArray(["settings"]), func(r: Dictionary) -> void:
		if not r.ok:
			return
		st.mode.selected = ["auto", "api", "cli"].find(r.data.claude)
		st.encoder.selected = ["nvenc", "x264"].find(r.data.encoder)
		st.encoder.get_parent().visible = not info.get("bundled_ffmpeg", false)   # installed: NVENC only
		st.videos.text = "Finished vlogs go to: " + r.data.videos)
	var key_txt := "API key: saved ✓" if info.get("api_key") else "API key: none saved"
	key_txt += "   ·   Claude Code: " + ("found on this computer" if info.get("claude_code") else "not installed")
	st.key_state.text = key_txt


func _update_header() -> void:
	var c: String = {"api": "API key", "cli": "Claude Code"}.get(info.get("claude", ""), "?")
	if info.get("claude") == "cli" and not info.get("claude_code"):
		c = "not connected — open Settings"
	var gpu: String = info.get("nvidia_gpu", "")
	header_status.text = "Claude: %s   ·   %s   " % [c, gpu if gpu != "" else "no NVIDIA GPU found"]
	setup_btn.visible = not setup_ready


# ---------- folders ----------
func _pick_folder(purpose: String) -> void:
	_folder_purpose = purpose
	folder_dialog.title = {"add": "Choose the folder with the trip's clips", "locate": "Where is this trip's footage now?",
		"videos": "Where should finished vlogs go?"}[purpose]
	folder_dialog.popup_centered_ratio(0.7)


func _on_folder(path: String) -> void:
	match _folder_purpose:
		"add":
			eng.run(PackedStringArray(["trips", "add", "--folder", path]), func(r: Dictionary) -> void:
				if _ok(r):
					trip_id = r.data.id
					refresh_trips())
		"locate":
			eng.run(PackedStringArray(["trips", "locate", trip_id, "--folder", path]), func(r: Dictionary) -> void:
				if _ok(r):
					refresh_trips())
		"videos":
			eng.run(PackedStringArray(["settings", "--videos", path]), func(_r: Dictionary) -> void: _fill_settings())


# ---------- small helpers ----------
func _ok(r: Dictionary, show := true) -> bool:
	if not r.ok and show:
		alert_dialog.dialog_text = str(r.error)
		alert_dialog.popup_centered(Vector2i(520, 0))
	return r.ok


func _after_action(r: Dictionary, msg: String) -> void:
	if _ok(r):
		_toast(msg)
		refresh_trips()


func _confirm(text: String, yes: Callable) -> void:
	confirm_dialog.dialog_text = text
	confirm_dialog.dialog_autowrap = true
	for c in confirm_dialog.confirmed.get_connections():
		confirm_dialog.confirmed.disconnect(c.callable)
	confirm_dialog.confirmed.connect(yes, CONNECT_ONE_SHOT)
	confirm_dialog.popup_centered(Vector2i(520, 0))


func _toast(msg: String) -> void:
	var l := _tag(msg, AppTheme.OK)
	l.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_RIGHT, Control.PRESET_MODE_KEEP_SIZE, 24)
	add_child(l)
	get_tree().create_timer(2.5).timeout.connect(l.queue_free)


func _state_color(s: String) -> Color:
	return {"running": AppTheme.ACCENT, "queued": AppTheme.MUTED, "review": AppTheme.BLUE, "done": AppTheme.OK,
		"failed": AppTheme.DANGER, "cancelled": AppTheme.MUTED}.get(s, AppTheme.MUTED)


func _button(text: String, cb: Callable, primary := false) -> Button:
	var b := Button.new()
	b.text = text
	b.pressed.connect(cb)
	if primary:
		b.theme_type_variation = "PrimaryButton"
	return b


func _heading(text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", 17)
	l.add_theme_color_override("font_color", AppTheme.TEXT)
	return l


func _muted(text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", AppTheme.MUTED)
	return l


func _tag(text: String, color: Color) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", AppTheme.box(Color(color, 0.16), 6, 10, 4))
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", color)
	l.add_theme_font_size_override("font_size", 13)
	p.add_child(l)
	return p


func _card() -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 10, 18, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	p.add_child(v)
	return p


func _spacer() -> Control:
	var c := Control.new()
	c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return c


func _option(parent: Control, label: String, items: Array) -> OptionButton:
	var row := HBoxContainer.new()
	parent.add_child(row)
	var l := _muted(label)
	l.custom_minimum_size.x = 120
	row.add_child(l)
	var o := OptionButton.new()
	o.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for it in items:
		o.add_item(it)
	row.add_child(o)
	return o


func _check(parent: Control, label: String, on: bool) -> CheckBox:
	var c := CheckBox.new()
	c.text = label
	c.button_pressed = on
	parent.add_child(c)
	return c


# ---------- test mode: screenshots without a person at the screen ----------
func _test_mode() -> void:
	var shot := ""
	var open := ""
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--screenshot="):
			shot = a.trim_prefix("--screenshot=")
		elif a.begins_with("--open="):
			open = a.trim_prefix("--open=")
	if shot == "":
		return
	privacy_dialog.hide()
	if open != "setup":
		setup.visible = false
	AudioServer.set_bus_mute(0, true)                     # no sound out of someone's speakers during tests
	await get_tree().create_timer(2.0).timeout           # let trips and runs load
	match open:
		"new": _open_new_vlog()
		"settings": _open_settings()
		"privacy": privacy_dialog.popup_centered(Vector2i(620, 0))
		"setup": setup.open()
		"player":
			for r in runs:
				if r.state == "done":
					_play(r.output, r.name)
					break
			await get_tree().create_timer(6.0).timeout
		"review":
			for r in runs:
				if r.state in ["review", "done"]:
					_open_review(r.id, r.name)
					break
			await get_tree().create_timer(5.0).timeout
	await get_tree().create_timer(1.5).timeout
	await RenderingServer.frame_post_draw
	get_viewport().get_texture().get_image().save_png(shot)
	get_tree().quit()
