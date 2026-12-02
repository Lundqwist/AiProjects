-- Stand-ins for the parts of the WoW API this addon uses, so it can be loaded and tested outside the game.
-- Tests drive it through W: put items in bags, fire events, type slash commands, look at the frames it made
-- (the options page, its buttons and checkboxes), read what was printed.

local W = {}

local function fresh()
  W.printed = {}   -- every message, colour codes and the addon's prefix removed
  W.raw = {}       -- every message as the addon wrote it
  W.errors = {}    -- every error passed to geterrorhandler() (the game shows these in its error frame)
  W.frames = {}    -- every frame made with CreateFrame, in order
  W.timers = {}    -- C_Timer.After callbacks not run yet: {seconds, fn}
  W.bags = {}      -- W.bags[bag] = {size = n, [slot] = {id, link, guid, locked}}
  W.categories = {} -- options pages registered with Settings
  W.opened = {}    -- Settings.OpenToCategory calls (category IDs)
  W.inCombat = false
  W.time = 1000
  W.meta = { Version = "1.4.0", Notes = "Mark items with a heart." }
end

local function strip(msg)
  msg = tostring(msg)
  msg = msg:gsub("^|c%x%x%x%x%x%x%x%x[^|]*|r:%s*", "")   -- the addon's coloured "Name: " prefix
  msg = msg:gsub("|T[^|]*|t", ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")
  return (msg:gsub("^%s+", ""))
end

local function say(msg)
  W.raw[#W.raw + 1] = tostring(msg)
  W.printed[#W.printed + 1] = strip(msg)
end

-- ---------------------------------------------------------------- frames, textures, font strings
-- One kind of object for all three, with the methods the addon calls. State the tests look at is kept
-- in plain fields: shown, enabled, checked, text, points, scripts.

local Region = {}
Region.__index = Region

local function region(kind, name, parent, template)
  local r = setmetatable({ kind = kind, name = name, parent = parent, template = template, shown = true,
                           enabled = true, checked = false, alpha = 1, level = 1, points = {}, scripts = {},
                           hooks = {}, events = {}, children = {}, attributes = {} }, Region)
  if parent and parent.children then parent.children[#parent.children + 1] = r end
  return r
end

function Region:GetObjectType() return self.kind end
function Region:GetName() return self.name end
function Region:GetParent() return self.parent end
function Region:GetChildren() return unpack(self.children) end
function Region:RegisterEvent(e) self.events[e] = true end
function Region:RegisterUnitEvent(e) self.events[e] = true end
function Region:UnregisterEvent(e) self.events[e] = nil end
function Region:SetScript(k, fn) self.scripts[k] = fn end
function Region:GetScript(k) return self.scripts[k] end
function Region:HookScript(k, fn)
  self.hooks[k] = self.hooks[k] or {}
  table.insert(self.hooks[k], fn)
end
function Region:SetSize(w, h) self.width, self.height = w, h end
function Region:SetWidth(w) self.width = w end
function Region:SetHeight(h) self.height = h end
function Region:GetWidth() return self.width or 0 end
function Region:GetHeight() return self.height or 0 end
function Region:SetFrameStrata(s) self.strata = s end
function Region:SetFrameLevel(l) self.level = l end
function Region:GetFrameLevel() return self.level end
function Region:SetToplevel() end
function Region:EnableMouse() end
function Region:SetMovable() end
function Region:SetClampedToScreen() end
function Region:StartMoving() end
function Region:StopMovingOrSizing() end
function Region:RegisterForClicks() end
function Region:RegisterForDrag() end
function Region:SetHighlightTexture() end
function Region:LockHighlight() end
function Region:UnlockHighlight() end
function Region:IsMouseOver() return false end
function Region:SetAttribute(k, v) self.attributes[k] = v end
function Region:SetAutoFocus() end
function Region:SetFocus() end
function Region:HighlightText() end
function Region:SetPoint(...) self.points[#self.points + 1] = { ... } end
function Region:ClearAllPoints() self.points = {} end
function Region:SetAllPoints(other) self.points = { { "ALL", other } } end
function Region:SetTexture(t) self.texture = t end
function Region:SetColorTexture(...) self.color = { ... } end
function Region:SetText(t) self.text = t end
function Region:GetText() return self.text end
function Region:SetJustifyH() end
function Region:SetJustifyV() end
function Region:SetTextColor(...) self.color = { ... } end
function Region:GetStringHeight() return 12 end
function Region:SetAlpha(a) self.alpha = a end
function Region:GetAlpha() return self.alpha end
function Region:Enable() self.enabled = true end
function Region:Disable() self.enabled = false end
function Region:SetEnabled(on) self.enabled = on and true or false end
function Region:IsEnabled() return self.enabled end
function Region:SetChecked(on) self.checked = on and true or false end
function Region:GetChecked() return self.checked end

function Region:IsShown() return self.shown end
function Region:IsVisible()
  local r = self
  while r do
    if not r.shown then return false end
    r = r.parent
  end
  return true
end

local function run(r, script, ...)
  if r.scripts[script] then r.scripts[script](r, ...) end
  for _, fn in ipairs(r.hooks[script] or {}) do fn(r, ...) end
end

function Region:Show()
  if not self.shown then
    self.shown = true
    run(self, "OnShow")
  end
end
function Region:Hide()
  if self.shown then
    self.shown = false
    run(self, "OnHide")
  end
end
function Region:SetShown(on)
  if on then self:Show() else self:Hide() end
end

function Region:CreateTexture() return region("Texture", nil, self) end
function Region:CreateFontString() return region("FontString", nil, self) end

-- A mouse click, the way the game does it: a disabled button ignores it.
function Region:Click(mouse)
  if not self.enabled then return end
  if self.kind == "CheckButton" then self.checked = not self.checked end
  run(self, "OnClick", mouse or "LeftButton", false)
end

-- ---------------------------------------------------------------- the game's globals

function W.reset()
  fresh()
  CreateFrame = function(kind, name, parent, template)
    local f = region(kind, name, parent, template)
    if name then _G[name] = f end
    W.frames[#W.frames + 1] = f
    return f
  end
  UIParent = region("Frame", "UIParent")
  Minimap = region("Frame", "Minimap")
  Minimap:SetSize(140, 140)
  function Minimap:GetCenter() return 0, 0 end
  function Minimap:GetEffectiveScale() return 1 end
  GameTooltip = region("GameTooltip", "GameTooltip", UIParent)
  GameTooltip.shown = false
  GameTooltip.lines = {}
  function GameTooltip:SetOwner(owner) self.owner = owner; self.lines = {} end
  function GameTooltip:IsOwned(owner) return self.owner == owner end
  function GameTooltip:AddLine(text) self.lines[#self.lines + 1] = text end
  function GameTooltip:AddDoubleLine(left, right) self.lines[#self.lines + 1] = tostring(left) .. " " .. tostring(right) end
  function GameTooltip:SetHyperlink(link) self.lines[#self.lines + 1] = link end
  UISpecialFrames = {}
  DEFAULT_CHAT_FRAME = { AddMessage = function(_, msg) say(msg) end }
  print = function(...)
    local parts = {}
    for i = 1, select("#", ...) do parts[#parts + 1] = tostring((select(i, ...))) end
    say(table.concat(parts, " "))
  end
  geterrorhandler = function()
    return function(err) W.errors[#W.errors + 1] = tostring(err) end
  end
  hooksecurefunc = function(a, b, c)
    local t, name, fn = _G, a, b
    if type(a) == "table" then t, name, fn = a, b, c end
    local old = t[name]
    t[name] = function(...)
      local r = { old(...) }
      fn(...)
      return unpack(r)
    end
  end
  wipe = function(t)
    for k in pairs(t) do t[k] = nil end
    return t
  end
  strtrim = function(s) return (tostring(s):gsub("^%s+", ""):gsub("%s+$", "")) end
  GetTime = function() return W.time end
  InCombatLockdown = function() return W.inCombat end
  PlaySound = function() end
  OpenAllBags = function() end
  C_Timer = {
    After = function(seconds, fn) W.timers[#W.timers + 1] = { seconds, fn } end,
    NewTicker = function(seconds, fn)
      local t = { cancelled = false }
      function t:Cancel() self.cancelled = true end
      return t
    end,
  }
  C_AddOns = {
    GetAddOnMetadata = function(_, key) return W.meta[key] end,
  }
  Settings = {
    RegisterCanvasLayoutCategory = function(panel, name)
      local category = { panel = panel, name = name, id = #W.categories + 1 }
      function category:GetID() return self.id end
      W.categories[#W.categories + 1] = category
      return category
    end,
    RegisterAddOnCategory = function() end,
    OpenToCategory = function(id) W.opened[#W.opened + 1] = id end,
  }
  SlashCmdList = {}
  for k in pairs(_G) do
    if type(k) == "string" and k:match("^SLASH_") then _G[k] = nil end
  end

  -- bags: items have a GUID, like the game's ItemLocation / C_Item
  C_Container = {
    GetContainerNumSlots = function(bag)
      return W.bags[bag] and W.bags[bag].size or 0
    end,
    GetContainerItemInfo = function(bag, slot)
      local it = W.bags[bag] and W.bags[bag][slot]
      if not it then return nil end
      return { itemID = it.id, hyperlink = it.link, stackCount = 1, isLocked = it.locked or false }
    end,
  }
  ItemLocation = {
    CreateFromBagAndSlot = function(_, bag, slot) return { bag = bag, slot = slot } end,
    CreateFromEquipmentSlot = function(_, slot) return { equipment = slot } end,
  }
  C_Item = {
    DoesItemExist = function(loc)
      return loc.bag ~= nil and W.bags[loc.bag] ~= nil and W.bags[loc.bag][loc.slot] ~= nil
    end,
    GetItemGUID = function(loc)
      local it = W.bags[loc.bag] and W.bags[loc.bag][loc.slot]
      return it and it.guid
    end,
  }
end

-- ---------------------------------------------------------------- helpers for tests

-- bag(0, 16, {[slot] = {itemID, guid}, ...}); the link is made from the ID
function W.bag(bag, size, contents)
  W.bags[bag] = { size = size }
  for slot, it in pairs(contents or {}) do
    W.bags[bag][slot] = { id = it[1], guid = it[2], link = "|cffffffff|Hitem:" .. it[1] .. "|h[Item " .. it[1] .. "]|h|r" }
  end
end

-- a favorite saved in FavoriteItemsDB (after ADDON_LOADED)
function W.favorite(guid, itemID)
  FavoriteItemsDB.guids[guid] = { id = itemID, link = "|cffffffff|Hitem:" .. itemID .. "|h[Item " .. itemID .. "]|h|r" }
end

function W.fire(event, ...)
  for _, f in ipairs(W.frames) do
    local fn = f.scripts.OnEvent
    if f.events[event] and fn then fn(f, event, ...) end
  end
end

-- the game's start: the addon's saved variables are loaded, then the player logs in
function W.login(addon)
  W.fire("ADDON_LOADED", addon)
  W.fire("PLAYER_LOGIN")
end

function W.runTimers()
  local due = W.timers
  W.timers = {}
  for _, t in ipairs(due) do t[2]() end
end

function W.slash(command, msg)
  for key, fn in pairs(SlashCmdList) do
    for i = 1, 9 do
      local c = _G["SLASH_" .. key .. i]
      if c and c:lower() == command:lower() then
        return fn(msg or "")
      end
    end
  end
  error("no slash command " .. command)
end

-- The options page registered with Settings under this title
function W.page(title)
  for _, c in ipairs(W.categories) do
    if c.name == title then return c.panel end
  end
  error("no options page called " .. tostring(title), 2)
end

-- The player opens the options page (the game shows it, which runs its OnShow)
function W.showPage(title)
  local panel = W.page(title)
  panel.shown = false
  panel:Show()
  return panel
end

local function walk(r, fn)
  for _, c in ipairs(r.children) do
    fn(c)
    walk(c, fn)
  end
end

-- A button or checkbox on a page, found by its text (a checkbox by its label)
function W.widget(panel, text)
  local found
  walk(panel, function(r)
    if found then return end
    if (r.kind == "Button" and r.text == text) or (r.kind == "CheckButton" and r.label and r.label.text == text) then
      found = r
    end
  end)
  if not found then error("no button or checkbox '" .. text .. "' on the page", 2) end
  return found
end

-- load the addon the way the game does: the .toc's files in order, each given (addon name, shared table)
function W.load(dir, addon)
  local toc = assert(io.open(dir .. "/" .. addon .. ".toc", "r"), "no " .. addon .. ".toc")
  local ns = {}
  for line in toc:lines() do
    line = line:gsub("%s+$", "")
    if line ~= "" and not line:match("^#") then
      local chunk = assert(loadfile(dir .. "/" .. line))
      chunk(addon, ns)
    end
  end
  toc:close()
  return ns
end

-- assertions
function W.eq(actual, expected, what)
  if actual ~= expected then
    error((what or "value") .. ": expected " .. tostring(expected) .. ", got " .. tostring(actual), 2)
  end
end

function W.said(text)
  for _, m in ipairs(W.printed) do
    if m == text then return true end
  end
  return false
end

function W.expectSaid(text)
  if not W.said(text) then
    error("expected the message '" .. text .. "', got: " .. (#W.printed > 0 and table.concat(W.printed, " | ")
      or "(nothing)"), 2)
  end
end

function W.noErrors()
  if #W.errors > 0 then
    error("the game reported errors: " .. table.concat(W.errors, " | "), 2)
  end
end

fresh()
return W
