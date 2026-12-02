local W = ...

test("the addon loads and logs in without errors", function()
  W.login("FavoriteItems")
  W.runTimers()
  W.noErrors()
  W.eq(type(FavoriteItemsDB.guids), "table", "FavoriteItemsDB.guids")
end)

test("/fav list without favorites", function()
  W.login("FavoriteItems")
  W.slash("/fav", "list")
  W.expectSaid("No favorites yet.")
end)

test("/fav list shows each favorite", function()
  W.login("FavoriteItems")
  W.favorite("Item-1", 2589)
  W.slash("/fav", "list")
  W.eq(#W.printed, 1, "lines printed")
  W.eq(W.printed[1]:find("Item 2589", 1, true) ~= nil, true, "the favorite's name is in the line")
end)

test("the options page is registered and /fav options opens it", function()
  W.login("FavoriteItems")
  local panel = W.page("FavoriteItems")
  W.slash("/fav", "options")
  W.eq(#W.opened, 1, "pages opened")
  W.eq(W.categories[W.opened[1]].panel, panel, "the page opened")
end)

test("the minimap button checkbox hides and shows the button", function()
  W.login("FavoriteItems")
  local panel = W.showPage("FavoriteItems")
  local box = W.widget(panel, "Show the minimap button")
  W.eq(box:GetChecked(), true, "checked at first")
  W.eq(FavoriteItemsMinimapButton:IsShown(), true, "button shown")
  box:Click()
  W.eq(FavoriteItemsDB.minimap.hide, true, "saved as hidden")
  W.eq(FavoriteItemsMinimapButton:IsShown(), false, "button hidden")
  box:Click()
  W.eq(FavoriteItemsMinimapButton:IsShown(), true, "button shown again")
end)

test("the options page shows how many favorites there are", function()
  W.login("FavoriteItems")
  W.favorite("Item-1", 2589)
  W.favorite("Item-2", 2589)
  local panel = W.showPage("FavoriteItems")
  local found = false
  for _, r in ipairs(panel.children) do
    if r.kind == "FontString" and type(r.text) == "string" and r.text:find("You have |cffff6fa82|r favorite items", 1, true) then
      found = true
    end
  end
  W.eq(found, true, "the count line says 2")
end)

test("the TSM section is only there when TradeSkillMaster is loaded", function()
  W.login("FavoriteItems")
  local ok = pcall(W.widget, W.page("FavoriteItems"), "Add favorites to Do Not Sell")
  W.eq(ok, false, "TSM button without TSM")
end)
