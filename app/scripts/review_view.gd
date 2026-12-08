class_name ReviewView
extends Control
## The review screen: the edit plan as the vlog will play — each section in order, each cut with a frame from
## its middle, its length, what it's for (establishing / speech / b-roll), what you'll hear (speech, sound
## leading in or trailing over, music under a speed ramp) and anything written on screen.
## Render or make a new plan from here.

signal back
signal render
signal replan

const CARD_W := 236
const THUMB := Vector2(220, 124)
const ROLE := {"establish": "Establishing shot", "a-roll": "Talking", "b-roll": "B-roll"}

var _body: VBoxContainer
var _title: Label
var _stats: Label
var _render_btn: Button
var _replan_btn: Button
var _notes_btn: Button
var _notes: Label
var _status: Label


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var bg := Panel.new()
	bg.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	bg.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.BG, 0))
	add_child(bg)
	var root := VBoxContainer.new()
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.add_theme_constant_override("separation", 0)
	add_child(root)

	var head := PanelContainer.new()
	head.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 0, 18, 12))
	root.add_child(head)
	var hv := VBoxContainer.new()
	head.add_child(hv)
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 12)
	hv.add_child(hb)
	var b := Button.new()
	b.text = "← Back"
	b.pressed.connect(func() -> void: back.emit())
	hb.add_child(b)
	var tv := VBoxContainer.new()
	tv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tv.add_theme_constant_override("separation", 0)
	hb.add_child(tv)
	_title = Label.new()
	_title.add_theme_font_size_override("font_size", 20)
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	tv.add_child(_title)
	_stats = _muted("")
	_stats.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS   # shortens instead of pushing the buttons off
	_stats.clip_text = true
	tv.add_child(_stats)
	_notes_btn = Button.new()
	_notes_btn.text = "Planner's notes"
	_notes_btn.toggle_mode = true
	_notes_btn.toggled.connect(func(on: bool) -> void: _notes.visible = on)
	hb.add_child(_notes_btn)
	_replan_btn = Button.new()
	_replan_btn.text = "Make a new plan"
	_replan_btn.pressed.connect(func() -> void: replan.emit())
	hb.add_child(_replan_btn)
	_render_btn = Button.new()
	_render_btn.text = "Render this vlog"
	_render_btn.theme_type_variation = "PrimaryButton"
	_render_btn.pressed.connect(func() -> void: render.emit())
	hb.add_child(_render_btn)
	_notes = _muted("")
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes.visible = false
	hv.add_child(_notes)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	root.add_child(scroll)
	var pad := MarginContainer.new()
	pad.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for side in ["left", "right", "top", "bottom"]:
		pad.add_theme_constant_override("margin_" + side, 22)
	scroll.add_child(pad)
	_body = VBoxContainer.new()
	_body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body.add_theme_constant_override("separation", 26)
	pad.add_child(_body)
	_status = _muted("")
	_body.add_child(_status)


func loading(run_name: String) -> void:
	_clear()
	_title.text = run_name
	_stats.text = ""
	_render_btn.visible = false
	_replan_btn.visible = false
	_notes_btn.visible = false
	_status.text = "Preparing the review… (the first time, a frame is taken from every cut; this takes a few seconds)"
	_status.visible = true


func failed(msg: String) -> void:
	_status.text = msg
	_status.add_theme_color_override("font_color", AppTheme.DANGER)


func show_plan(d: Dictionary) -> void:
	_clear()
	_status.visible = false
	_title.text = d.title
	var secs := int(d.seconds)
	_stats.text = "About %d:%02d · %d cuts · %.1f s per cut on average · %s style · cut lengths settle on the music's beat when rendered" % [
		secs / 60, secs % 60, d.cuts, d.avg_cut, str(d.style).capitalize()]
	_notes.text = d.notes
	_notes_btn.visible = d.notes != ""
	_render_btn.visible = d.state == "review"
	_replan_btn.visible = d.state in ["review", "done"]
	for sec in d.sections:
		_body.add_child(_section(sec))


func _clear() -> void:
	for c in _body.get_children():
		if c != _status:
			c.queue_free()


func _section(sec: Dictionary) -> Control:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 10)
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 10)
	v.add_child(h)
	var heading := Label.new()
	heading.text = sec.name
	heading.add_theme_font_size_override("font_size", 18)
	h.add_child(heading)
	if sec.montage:
		h.add_child(_tag("Opening montage", AppTheme.ACCENT))
	if sec.chapter_card:
		h.add_child(_tag("Chapter card on screen", AppTheme.BLUE))
	h.add_child(_muted("≈ %.1f s · %d cuts" % [sec.seconds, sec.cuts.size()]))
	var flow := HFlowContainer.new()
	flow.add_theme_constant_override("h_separation", 12)
	flow.add_theme_constant_override("v_separation", 12)
	v.add_child(flow)
	for c in sec.cuts:
		flow.add_child(_cut(c))
	return v


func _cut(c: Dictionary) -> Control:
	var card := PanelContainer.new()
	card.custom_minimum_size.x = CARD_W
	card.add_theme_stylebox_override("panel", AppTheme.box(AppTheme.PANEL, 8, 8, 8))
	card.tooltip_text = "%s\n%.1f–%.1f s in the clip" % [c.file, c.start, c.end]
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	card.add_child(v)

	# the frame, with its number and length on top
	var frame := Control.new()
	frame.custom_minimum_size = THUMB
	v.add_child(frame)
	var tex := TextureRect.new()
	tex.set_anchors_preset(Control.PRESET_FULL_RECT)
	tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	tex.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	if c.thumb != "":
		var img := Image.load_from_file(c.thumb)
		if img:
			tex.texture = ImageTexture.create_from_image(img)
	frame.add_child(tex)
	var num := _badge("%d" % c.n)
	num.position = Vector2(6, 6)
	frame.add_child(num)
	var len_txt := "%.1f s" % c.seconds
	if c.ramp:
		len_txt = "%.0f s → %.1f s" % [c.ramp_source, c.seconds]
	var dur := _badge(len_txt)
	dur.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_RIGHT, Control.PRESET_MODE_MINSIZE, 6)
	frame.add_child(dur)
	if c.chapter_card != "":
		var cc := _badge(c.chapter_card.get_slice("—", 0).strip_edges().to_upper())
		cc.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_LEFT, Control.PRESET_MODE_MINSIZE, 6)
		frame.add_child(cc)

	# what the cut is for, and what you'll hear
	var tags := HFlowContainer.new()
	tags.add_theme_constant_override("h_separation", 4)
	tags.add_theme_constant_override("v_separation", 4)
	v.add_child(tags)
	if ROLE.has(c.role):
		tags.add_child(_tag(ROLE[c.role], AppTheme.MUTED))
	if c.ramp:
		tags.add_child(_tag("Speed ramp, music only", AppTheme.ACCENT))
	elif c.audio == "speech" and c.role != "a-roll":
		tags.add_child(_tag("Speech", AppTheme.BLUE))
	if c.vertical:
		tags.add_child(_tag("Vertical", AppTheme.MUTED))
	if c.j_lead > 0:
		tags.add_child(_tag("Sound leads in %.1f s" % c.j_lead, AppTheme.OK))
	if c.l_trail > 0:
		tags.add_child(_tag("Line runs on %.1f s" % c.l_trail, AppTheme.OK))

	var note := _muted(c.note)
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.max_lines_visible = 3
	note.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	note.add_theme_font_size_override("font_size", 13)
	note.custom_minimum_size.x = CARD_W - 16
	v.add_child(note)
	if c.speech != "":
		var sp := Label.new()
		sp.text = "“%s”" % c.speech
		sp.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		sp.max_lines_visible = 2
		sp.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		sp.add_theme_font_size_override("font_size", 13)
		sp.add_theme_color_override("font_color", AppTheme.BLUE)
		sp.custom_minimum_size.x = CARD_W - 16
		v.add_child(sp)
	if c.lower_third != "":
		v.add_child(_tag("On screen: " + c.lower_third, AppTheme.OK))
	return card


func _badge(text: String) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", AppTheme.box(Color(0, 0, 0, 0.62), 5, 6, 2))
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", 12)
	p.add_child(l)
	return p


func _tag(text: String, color: Color) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", AppTheme.box(Color(color, 0.15), 5, 7, 2))
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", color)
	l.add_theme_font_size_override("font_size", 12)
	p.add_child(l)
	return p


func _muted(text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", AppTheme.MUTED)
	return l
