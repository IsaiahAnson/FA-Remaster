// Saved games, FA Remastered's own (ours; the owner chose this way, 2026-11-28: "resume from replay"). The engine has
// no way to write a simulation's state out and read it back, but its simulation is deterministic (the per-beat
// fingerprint, sim/fingerprint.h, checks it): the same start and the same orders give the same game, beat for beat.
// So a saved game is the game's replay up to the beat it was saved at, and loading it starts the same session and
// plays those orders again, behind a held picture with a note (GameSession::LoadSave), until that beat; then the
// player has the game.
//
// The file (the save dialog's .SCFASaveGame / .SCFACampaignSave; the original's own saves start "RGMH" and are not
// read here):
//   8 bytes   kSavedGameMagic
//   u32       kSavedGameVersion (little-endian, as the rest)
//   u32       n, then n bytes: the save's facts, a Lua table serialised as the replay header's tables are
//             (SerializeLua): beats (the stream's Advances), tick, map, name, camera (the world camera's
//             SaveSettings), focusArmy, gameSpeed, adjustable, createReplay, fixes, state (the fingerprint's total hash
//             at the beat saved, hex), build (the engine's commit)
//   the rest  the game's replay as LastGame.SCFAReplay holds it: the original's header, then the command stream
//             (sim/replay.h ReadReplayHeader)
#pragma once
#include <cstddef>
#include <cstdint>

namespace moho::ui {

inline constexpr char kSavedGameMagic[8] = {'F', 'A', 'R', 'E', 'M', 'S', 'A', 'V'};
inline constexpr uint32_t kSavedGameVersion = 1;
inline constexpr size_t kSavedGameHead = 16;  // (the magic, the version and the facts' size)

}  // namespace moho::ui
