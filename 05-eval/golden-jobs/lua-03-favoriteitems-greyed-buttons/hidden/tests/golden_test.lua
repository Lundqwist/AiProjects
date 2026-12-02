local W = ...

-- ---------------------------------------------------------------- LunarLink's AddButton, directly

-- A LunarLink page of its own; options(l) adds the widgets. Returns the shown page.
local function linkPage(options)
  local saved = {}
  local link = W.ns.NewLunarLink({ name = "GoldenMod", title = "Golden Mod", db = function() return saved end,
                                   options = options })
  link:Init()
  return W.showPage("Golden Mod"), link
end

test("golden: AddButton(text, width, onClick, enabled, after) follows enabled() each time the page refreshes", function()
  local can = false
  local clicks, b, other = 0, nil, nil
  local panel, link = linkPage(function(l)
    b = l:AddButton("Do it", 120, function() clicks = clicks + 1 end, function() return can end)
    other = l:AddButton("Something else", 120, function() can = true end)
  end)
  W.eq(b:IsEnabled(), false, "greyed out while enabled() is false")
  b:Click()
  W.eq(clicks, 0, "a greyed-out button does nothing")
  other:Click()   -- a click on the page refreshes it
  W.eq(b:IsEnabled(), true, "usable after enabled() turned true")
  b:Click()
  W.eq(clicks, 1, "clicks on a usable button")
  can = false
  link:RefreshOptions()
  W.eq(b:IsEnabled(), false, "greyed out again")
  can = nil
  link:RefreshOptions()
  W.eq(b:IsEnabled(), false, "nil from enabled() greys it out too")
  W.eq(panel ~= nil, true, "page")
  W.noErrors()
end)

test("golden: AddButton without enabled is always usable, returns the button and keeps the page refresh", function()
  local box, b
  local on = false
  linkPage(function(l)
    box = l:AddCheckbox("A setting", function() return on end, function(v) on = v end)
    b = l:AddButton("Turn it on", 120, function() on = true end)
  end)
  W.eq(type(b), "table", "AddButton returns the button")
  W.eq(b:GetText(), "Turn it on", "the button's text")
  W.eq(b:IsEnabled(), true, "usable")
  b:Click()
  W.eq(on, true, "onClick ran")
  W.eq(box:GetChecked(), true, "the page was refreshed after the click")
  W.noErrors()
end)

test("golden: AddButton's after argument (now fifth) puts the button right of the other one", function()
  local first, second, third
  linkPage(function(l)
    first = l:AddButton("First", 100, function() end)
    second = l:AddButton("Second", 100, function() end, function() return true end, first)
    third = l:AddButton("Third", 100, function() end, nil, second)
  end)
  local p = second.points[1]
  W.eq(#second.points, 1, "anchors of the second button")
  W.eq(p[1], "LEFT", "second: its point")
  W.eq(p[2], first, "second: next to the first button")
  W.eq(p[3], "RIGHT", "second: on the first's right side")
  W.eq(third.points[1][2], second, "third: next to the second button")
  W.eq(third:IsEnabled(), true, "third: usable")
  W.noErrors()
end)

-- ---------------------------------------------------------------- through FavoriteItems' options page

local function tsm(groups)
  TSM_API = {
    GetGroupPathByItem = function(itemString) return groups[itemString] end,
    GetGroupPaths = function(out)
      for _, path in pairs(groups) do out[#out + 1] = path end
      return out
    end,
  }
end

test("golden: 'List them in chat' is still next to 'Mark favorites', usable, and lists the favorites", function()
  W.login("FavoriteItems")
  W.favorite("Item-1", 2589)
  local panel = W.showPage("FavoriteItems")
  local mark = W.widget(panel, "Mark favorites")
  local list = W.widget(panel, "List them in chat")
  W.noErrors()
  W.eq(#list.points, 1, "anchors of the List button")
  W.eq(list.points[1][1], "LEFT", "List: its point")
  W.eq(list.points[1][2], mark, "List: next to Mark favorites")
  W.eq(list:IsEnabled(), true, "List: usable")
  list:Click()
  W.eq(W.printed[#W.printed]:find("Item 2589", 1, true) ~= nil, true, "the favorite was listed")
  W.noErrors()
end)

test("golden: 'Mark favorites' is greyed out in combat, also while the page is open", function()
  W.login("FavoriteItems")
  local panel = W.showPage("FavoriteItems")
  local mark = W.widget(panel, "Mark favorites")
  W.eq(mark:IsEnabled(), true, "usable out of combat")
  W.inCombat = true
  W.fire("PLAYER_REGEN_DISABLED")
  W.eq(mark:IsEnabled(), false, "greyed out when combat starts")
  W.printed = {}
  mark:Click()
  W.eq(#W.printed, 0, "nothing happens on a click")
  W.inCombat = false
  W.fire("PLAYER_REGEN_ENABLED")
  W.eq(mark:IsEnabled(), true, "usable again when combat ends")
  W.noErrors()
end)

test("golden: the page opened in combat shows 'Mark favorites' greyed out", function()
  W.login("FavoriteItems")
  W.inCombat = true
  W.fire("PLAYER_REGEN_DISABLED")
  local panel = W.showPage("FavoriteItems")
  W.eq(W.widget(panel, "Mark favorites"):IsEnabled(), false, "Mark favorites")
  W.eq(W.widget(panel, "List them in chat"):IsEnabled(), true, "List them in chat")
  W.noErrors()
end)

test("golden: 'Add favorites to Do Not Sell' is greyed out without favorites", function()
  tsm({})
  W.login("FavoriteItems")
  local panel = W.showPage("FavoriteItems")
  W.eq(W.widget(panel, "Add favorites to Do Not Sell"):IsEnabled(), false, "TSM button")
  W.noErrors()
end)

test("golden: 'Add favorites to Do Not Sell' is usable while a favorite isn't in the group", function()
  tsm({ ["i:2589"] = "Do Not Sell" })
  W.login("FavoriteItems")
  W.favorite("Item-1", 2589)
  W.favorite("Item-2", 4306)
  local panel = W.showPage("FavoriteItems")
  local button = W.widget(panel, "Add favorites to Do Not Sell")
  W.eq(button:IsEnabled(), true, "TSM button")
  button:Click()
  W.eq(FavoriteItemsTSMExport ~= nil and FavoriteItemsTSMExport.text, "group:Do Not Sell,i:4306", "the import line")
  W.noErrors()
end)

test("golden: 'Add favorites to Do Not Sell' is greyed out when every favorite is in the group", function()
  local groups = { ["i:2589"] = "Do Not Sell", ["i:4306"] = "Do Not Sell 1`Cloth" }
  tsm(groups)
  W.login("FavoriteItems")
  W.favorite("Item-1", 2589)
  W.favorite("Item-2", 4306)
  W.favorite("Item-3", 4306)
  local panel = W.showPage("FavoriteItems")
  local button = W.widget(panel, "Add favorites to Do Not Sell")
  W.eq(button:IsEnabled(), false, "all in the group")
  groups["i:4306"] = nil   -- taken out of the group in TSM; the page is opened again
  W.showPage("FavoriteItems")
  W.eq(button:IsEnabled(), true, "one missing again")
  W.noErrors()
end)
