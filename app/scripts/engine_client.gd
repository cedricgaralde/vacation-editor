class_name EngineClient
extends Node
## Talks to the Python engine (pipeline/engine.py): runs one command per call and parses its JSON reply
## ({"ok": true, "data": ...} or {"ok": false, "error": "..."}). Calls run on a thread so the UI never freezes;
## the callback gets a Dictionary {ok, data, error} back on the main thread.

var python := ""
var engine := ""
var _threads: Array[Thread] = []


func _ready() -> void:
	# 1. the environment (tests, custom setups); 2. installed: python/ and pipeline/ beside the app's executable;
	# 3. development: the repo next to app/
	var win := OS.get_name() == "Windows"
	var here := OS.get_executable_path().get_base_dir()
	var repo := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	python = OS.get_environment("VACATION_EDITOR_PYTHON")
	engine = OS.get_environment("VACATION_EDITOR_ENGINE")
	var bundled_py := here.path_join("python/python.exe" if win else "python/bin/python3")
	if python == "" and not OS.has_feature("editor") and FileAccess.file_exists(bundled_py):
		python = bundled_py
		if engine == "":
			engine = here.path_join("pipeline/engine.py")
	if python == "":
		python = repo.path_join(".venv/Scripts/python.exe" if win else ".venv/bin/python")
	if engine == "":
		engine = repo.path_join("pipeline/engine.py")


func available() -> bool:
	return FileAccess.file_exists(python) and FileAccess.file_exists(engine)


## run a command and wait (only for instant ones, e.g. at start-up)
func run_now(args: PackedStringArray) -> Dictionary:
	return _run(args, "")


## run a command on a thread; `done` is called with the result on the main thread.
## `secret` (the API key) reaches the engine through its environment, never its command line,
## which other programs on the computer can read.
func run(args: PackedStringArray, done: Callable = Callable(), secret := "") -> void:
	var t := Thread.new()
	_threads.append(t)
	t.start(func() -> void:
		var res := _run(args, secret)
		_finish.call_deferred(t, res, done))


func _finish(t: Thread, res: Dictionary, done: Callable) -> void:
	t.wait_to_finish()
	_threads.erase(t)
	if done.is_valid():
		done.call(res)


func _run(args: PackedStringArray, secret: String) -> Dictionary:
	var full := PackedStringArray(["-I", "-X", "utf8", engine])
	full.append_array(args)
	if secret != "":
		OS.set_environment("VACATION_EDITOR_KEY_IN", secret)
	var out: Array = []
	var code := OS.execute(python, full, out, false)
	if secret != "":
		OS.unset_environment("VACATION_EDITOR_KEY_IN")
	if code == -1:
		return {"ok": false, "error": "couldn't start the engine (%s)" % python}
	var text := "" if out.is_empty() else str(out[0])
	var last := ""
	for line in text.strip_edges().split("\n"):     # the reply is the last JSON line
		if line.strip_edges().begins_with("{"):
			last = line
	var parsed: Variant = JSON.parse_string(last)
	if typeof(parsed) != TYPE_DICTIONARY:
		return {"ok": false, "error": "the engine gave no answer:\n" + text.right(600)}
	return {"ok": parsed.get("ok", false), "data": parsed.get("data"), "error": parsed.get("error", "")}


func _exit_tree() -> void:
	for t in _threads:
		t.wait_to_finish()
