import nuke

if nuke.NUKE_VERSION_MAJOR >= 16:
    import wantie_neat
    import wantie_engine
    nuke.addOnScriptLoad(wantie_engine.update_saved_panels)
    nuke.addKnobChanged(wantie_neat.read_changed, nodeClass="Read")
    nuke.menu("Nodes").addCommand(
        "wantie/wantie_NeatDenoise",
        "import wantie_neat; wantie_neat.create()",
    )
    nuke.menu("Nuke").addCommand("wantie/Neat 版本与路径…",
                                 "import wantie_engine; wantie_engine.dialog()")
