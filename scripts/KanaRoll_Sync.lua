-- KanaRoll_Sync.lua
-- Place this script into your Synthesizer V Studio Pro `scripts` directory.
-- It pulls the latest Japanese lyrics & notes exported by KanaRoll's Quick Sync bridge
-- directly into your active Synthesizer V track without reopening the project.

function getClientInfo()
  return {
    name = "KanaRoll Live Sync",
    category = "KanaRoll",
    author = "KanaRoll Workbench",
    versionNumber = 1,
    minEditorVersion = 65540
  }
end

local function readAll(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local data = f:read("*a")
  f:close()
  return data
end

function main()
  local sep = package.config:sub(1, 1)
  local tempDir = os.getenv("TEMP") or os.getenv("TMP") or "/tmp"
  local syncFile = tempDir .. sep .. "kanaroll_preview" .. sep .. "kanaroll_sync_notes.tsv"
  local content = readAll(syncFile)
  if not content then
    SV:showMessageBox("KanaRoll", "Sync payload not found. Click external audition in KanaRoll first.")
    SV:finish()
    return
  end

  local editor = SV:getMainEditor()
  local track = editor and editor:getCurrentTrack() or nil
  local groupRef = track and track:getGroupReference(1) or nil
  local group = groupRef and groupRef:getTarget() or nil
  if not group then
    SV:showMessageBox("KanaRoll", "No active vocal track group found.")
    SV:finish()
    return
  end
  local blicksPerTick = SV.QUARTER / 480

  -- Parse TSV rows: start_pos \t length \t pitch \t lyric \t phoneme
  local rows = {}
  for line in string.gmatch(content, "[^\r\n]+") do
    local s, l, k, lyr, ph = string.match(line, "^(%d+)\t(%d+)\t(%d+)\t([^\t]*)\t?(.*)$")
    if s then
      local dur = tonumber(l)
      local pitch = tonumber(k)
      if dur and dur > 0 and pitch and pitch >= 0 and pitch <= 127 then
        table.insert(rows, {
          onset = tonumber(s) * blicksPerTick,
          duration = dur * blicksPerTick,
          pitch = pitch,
          lyric = lyr,
          phoneme = ph or ""
        })
      end
    end
  end

  -- Safety guard: never wipe user's active track when sync payload has zero valid notes
  if #rows == 0 then
    SV:showMessageBox("KanaRoll", "Sync payload contains no valid notes; track left unchanged.")
    SV:finish()
    return
  end

  local existingCount = group:getNumNotes()
  if existingCount == #rows and existingCount > 0 then
    for i = 1, existingCount do
      local note = group:getNote(i)
      note:setLyrics(rows[i].lyric)
      note:setPhonemes(rows[i].phoneme)
    end
  else
    for i = existingCount, 1, -1 do
      group:removeNote(i)
    end
    for i = 1, #rows do
      local note = SV:create("Note")
      note:setTimeRange(rows[i].onset, rows[i].duration)
      note:setPitch(rows[i].pitch)
      note:setLyrics(rows[i].lyric)
      if rows[i].phoneme ~= "" then
        note:setPhonemes(rows[i].phoneme)
      end
      group:addNote(note)
    end
  end

  SV:finish()
end
