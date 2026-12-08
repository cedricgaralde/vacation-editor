class_name AppTheme
## Vacation Editor's look: a calm dark UI with one warm accent (golden-hour orange), rounded panels,
## generous spacing. Built in code so every colour lives in one place.

const BG := Color("#121418")
const PANEL := Color("#1b1e24")
const RAISED := Color("#252932")
const LINE := Color("#30353f")
const TEXT := Color("#ece9e4")
const MUTED := Color("#9aa1ac")
const ACCENT := Color("#e8a85a")
const BLUE := Color("#7fa9e0")
const OK := Color("#7cc49a")
const DANGER := Color("#e5736f")


static func box(color: Color, radius := 8, pad_x := 12, pad_y := 8, border := Color(0, 0, 0, 0)) -> StyleBoxFlat:
	var s := StyleBoxFlat.new()
	s.bg_color = color
	s.set_corner_radius_all(radius)
	s.content_margin_left = pad_x
	s.content_margin_right = pad_x
	s.content_margin_top = pad_y
	s.content_margin_bottom = pad_y
	if border.a > 0:
		s.set_border_width_all(1)
		s.border_color = border
	return s


static func build() -> Theme:
	var t := Theme.new()
	t.default_font_size = 15
	t.set_color("font_color", "Label", TEXT)

	for kind in ["Button", "OptionButton"]:
		t.set_stylebox("normal", kind, box(RAISED, 7, 14, 7, LINE))
		t.set_stylebox("hover", kind, box(RAISED.lightened(0.08), 7, 14, 7, LINE.lightened(0.2)))
		t.set_stylebox("pressed", kind, box(RAISED.darkened(0.15), 7, 14, 7, LINE))
		t.set_stylebox("disabled", kind, box(Color(RAISED, 0.5), 7, 14, 7))
		t.set_stylebox("focus", kind, box(Color(0, 0, 0, 0), 7, 14, 7, ACCENT))
		t.set_color("font_color", kind, TEXT)
		t.set_color("font_hover_color", kind, TEXT)
		t.set_color("font_disabled_color", kind, MUTED.darkened(0.3))
	# the one main action on a screen
	t.set_type_variation("PrimaryButton", "Button")
	t.set_stylebox("normal", "PrimaryButton", box(ACCENT, 7, 16, 7))
	t.set_stylebox("hover", "PrimaryButton", box(ACCENT.lightened(0.1), 7, 16, 7))
	t.set_stylebox("pressed", "PrimaryButton", box(ACCENT.darkened(0.12), 7, 16, 7))
	t.set_color("font_color", "PrimaryButton", Color("#1a1308"))
	t.set_color("font_hover_color", "PrimaryButton", Color("#1a1308"))
	t.set_color("font_pressed_color", "PrimaryButton", Color("#1a1308"))

	for kind in ["LineEdit", "TextEdit"]:
		t.set_stylebox("normal", kind, box(BG, 7, 12, 8, LINE))
		t.set_stylebox("focus", kind, box(BG, 7, 12, 8, ACCENT))
		t.set_color("font_color", kind, TEXT)
		t.set_color("font_placeholder_color", kind, MUTED.darkened(0.25))
		t.set_color("caret_color", kind, ACCENT)
	t.set_stylebox("normal", "ItemList", box(Color(0, 0, 0, 0), 0, 0, 4))
	t.set_stylebox("panel", "ItemList", box(Color(0, 0, 0, 0), 0, 0, 4))
	t.set_stylebox("selected", "ItemList", box(RAISED, 7))
	t.set_stylebox("selected_focus", "ItemList", box(RAISED, 7, 12, 8, Color(ACCENT, 0.6)))
	t.set_stylebox("hovered", "ItemList", box(Color(RAISED, 0.5), 7))
	t.set_stylebox("focus", "ItemList", box(Color(0, 0, 0, 0)))
	t.set_constant("v_separation", "ItemList", 10)
	t.set_constant("line_separation", "ItemList", 4)
	t.set_color("font_color", "ItemList", TEXT)
	t.set_color("font_selected_color", "ItemList", TEXT)

	var track := box(RAISED, 3, 0, 3)
	t.set_stylebox("slider", "HSlider", track)
	t.set_stylebox("grabber_area", "HSlider", box(ACCENT, 3, 0, 3))
	t.set_stylebox("grabber_area_highlight", "HSlider", box(ACCENT.lightened(0.1), 3, 0, 3))
	t.set_stylebox("background", "ProgressBar", box(BG, 4, 0, 0))
	t.set_stylebox("fill", "ProgressBar", box(ACCENT, 4, 0, 0))
	# a trip in the list: name over details, highlighted when chosen
	t.set_type_variation("TripButton", "Button")
	t.set_stylebox("normal", "TripButton", box(Color(0, 0, 0, 0), 8, 12, 9))
	t.set_stylebox("hover", "TripButton", box(Color(RAISED, 0.6), 8, 12, 9))
	t.set_stylebox("pressed", "TripButton", box(RAISED, 8, 12, 9, Color(ACCENT, 0.55)))
	t.set_stylebox("hover_pressed", "TripButton", box(RAISED, 8, 12, 9, Color(ACCENT, 0.7)))
	t.set_stylebox("focus", "TripButton", box(Color(0, 0, 0, 0), 8))
	t.set_color("font_color", "TripButton", MUTED)
	t.set_color("font_pressed_color", "TripButton", TEXT)
	t.set_color("font_hover_pressed_color", "TripButton", TEXT)
	t.set_color("font_hover_color", "TripButton", TEXT)
	for k in ["normal", "hover", "pressed", "hover_pressed", "focus", "disabled"]:
		t.set_stylebox(k, "CheckBox", box(Color(0, 0, 0, 0), 4, 2, 4))
	t.set_color("font_color", "CheckBox", TEXT)
	t.set_color("checkbox_unchecked_color", "CheckBox", MUTED)
	t.set_color("checkbox_checked_color", "CheckBox", ACCENT)
	t.set_color("font_hover_color", "CheckBox", TEXT)
	t.set_color("font_pressed_color", "CheckBox", TEXT)

	# dialogs
	t.set_stylebox("panel", "AcceptDialog", box(PANEL, 10, 20, 16))
	for k in ["embedded_border", "embedded_unfocused_border"]:
		var frame := box(PANEL, 10, 0, 0, LINE)       # the frame reaches up behind the title bar
		frame.expand_margin_top = 34
		frame.expand_margin_left = 6
		frame.expand_margin_right = 6
		frame.expand_margin_bottom = 6
		t.set_stylebox(k, "Window", frame)
	t.set_color("title_color", "Window", TEXT)
	t.set_stylebox("panel", "PopupMenu", box(RAISED, 8, 6, 6, LINE))
	t.set_stylebox("hover", "PopupMenu", box(ACCENT.darkened(0.45), 5))
	t.set_color("font_color", "PopupMenu", TEXT)
	t.set_color("font_hover_color", "PopupMenu", TEXT)
	t.set_stylebox("split_bar_background", "HSplitContainer", box(BG, 0, 0, 0))
	t.set_constant("separation", "HSplitContainer", 1)
	t.set_constant("minimum_grab_thickness", "HSplitContainer", 8)
	return t
