-- A fix for Balthazar's "BrewLAN" mod (v84), made for FA Remastered. It holds none of the mod's files: it only fills in
-- one stock blueprint value BrewLAN expects before BrewLAN changes the blueprints (hook/lua/system/Blueprints.lua).
-- README.md says what and why.
name = "BrewLAN fix (FA Remastered)"
uid = "cb7c8969-6ac3-4760-bc22-491d591b8160"
version = 1
copyright = "MIT, as FA Remastered's engine. BrewLAN itself is Balthazar's and is not included."
description = "For BrewLAN v84 on today's FAF game data: without it, the game stops loading when BrewLAN is on (FAF's Cybran T2 stealth field has no CommandCaps, which BrewLAN writes into). Changes nothing else. Needs BrewLAN."
author = "FA Remastered"
url = ""
selectable = true
enabled = true
exclusive = false
ui_only = false
requires = { "25D57D85-7D84-27HT-A501-BR3WL4N000084" }
requiresNames = { ["25D57D85-7D84-27HT-A501-BR3WL4N000084"] = "BrewLAN" }
conflicts = { }
before = { }
after = { "25D57D85-7D84-27HT-A501-BR3WL4N000084" }
