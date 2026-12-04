local apps_by_workspace = {
	["special:mail"] = "thunderbird",
	["special:ai"] = "chatgpt",
	["special:scratchpad"] = "omawrite",
}

hl.on("workspace.created", function(workspace)
	if workspace and workspace.is_empty then
		local app = apps_by_workspace[workspace.name]
		if app then
			hl.exec_cmd(app, { workspace = workspace.name .. " silent" })
		end
	end
end)

o.bind("SUPER + M", "Toggle Email", hl.dsp.workspace.toggle_special("mail"))

o.bind("SUPER + A", "Toggle AI Chat", hl.dsp.workspace.toggle_special("ai"))
o.bind("SUPER + SHIFT + A", "Move window to AI Workspace", hl.dsp.window.move({ workspace = "special:ai" }))
