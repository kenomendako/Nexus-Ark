export function setSettingsActive(view, active) {
  if (view.active === active) return;
  view.active = active;
  if (active) void view.load();
}

export function reloadActiveSettings(view) {
  if (view.active) void view.load();
}
