The client's WoW addon FavoriteItems (WoW: Forever, Lua 5.1) marks items as favorites and warns before one is
sold, disenchanted or mailed. `FavoriteItems.lua` is the addon; `LunarLink.lua` gives it its minimap button and
its options page (Options → AddOns → FavoriteItems), which `FavoriteItems.lua` fills in with LunarLink's
`AddHeader`, `AddText`, `AddButton` and `AddCheckbox`. `luajit tests/run.lua` runs its tests outside the game.
The options page should grey out (disable) buttons that can't do anything right now. Two changes:

1. **LunarLink: buttons that can be greyed out.** `Link:AddButton` in `LunarLink.lua` gets the same optional
   `enabled` function that `AddCheckbox` already has. Its arguments become
   `AddButton(text, width, onClick, enabled, after)`: `enabled` comes before `after`, so the functions come first
   as in `AddCheckbox`. Each time the page is refreshed (it is refreshed when it is shown and after every click on
   it, as now), the button is usable when `enabled()` returns true and greyed out when it returns false or nil.
   Without `enabled` the button is always usable. `after` keeps working as now (the button goes on the same line,
   right of the given button), and `AddButton` still returns the button.

2. **FavoriteItems: grey out what can't be done.**
   - **Mark favorites** is greyed out while the player is in combat (from `PLAYER_REGEN_DISABLED` until
     `PLAYER_REGEN_ENABLED`; marking isn't allowed in combat). When combat starts or ends while the page is open,
     it changes right away.
   - **Add favorites to Do Not Sell** (only there when TradeSkillMaster is loaded) is greyed out when there is
     nothing to add: no favorites, or every favorite item type is already in TSM's Do Not Sell group (as the
     page's TSM line counts them).

Everything else on the page looks and works as now. Keep the existing tests working.
