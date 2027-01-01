//! Linux: only under Hyprland; elsewhere this does nothing.

use std::io::{Read, Write};
use std::os::unix::net::UnixStream;
use std::time::Duration;

/// Sends a command to Hyprland and returns its answer.
fn hyprland(cmd: &str) -> Option<String> {
    let dir = std::env::var("XDG_RUNTIME_DIR").ok()?;
    let sig = std::env::var("HYPRLAND_INSTANCE_SIGNATURE").ok()?;
    let mut s = UnixStream::connect(format!("{dir}/hypr/{sig}/.socket.sock")).ok()?;
    s.set_read_timeout(Some(Duration::from_millis(500))).ok()?;
    s.write_all(cmd.as_bytes()).ok()?;
    let mut r = String::new();
    s.read_to_string(&mut r).ok()?;
    Some(r)
}

/// Takes the Escape key, so that it stops the voice and the focused app does not see it.
/// The binding switches itself off when used, so a crash here can cost at most one Escape. wtype is left out: its first
/// key has Escape's keycode, so dictation that types with it would stop the voice.
pub fn grab(me: u32) {
    let Ok(exe) = std::env::current_exe() else { return };
    let stop = format!("'{}' --stop", exe.display());
    let lua = format!(
        r#"if speak_escape then speak_escape:remove() end
speak_escape_pid = {me}
speak_escape = hl.bind("ESCAPE", function()
  speak_escape:set_enabled(false)
  hl.exec_cmd({stop:?})
end, {{ description = "Stop speaking", ignore_mods = true, device = {{ inclusive = false, list = {{ "hl-virtual-keyboard-wtype" }} }} }})"#
    );
    match hyprland(&format!("eval {lua}")) {
        Some(r) if r.trim() != "ok" => eprintln!("speak: cannot bind Escape: {r}"),
        _ => {}
    }
}

/// Nothing to do: Hyprland runs speak --stop itself.
pub fn poll() {}

/// Gives the Escape key back to the apps, unless a newer speak has taken it.
pub fn release(me: u32) {
    hyprland(&format!(
        "eval if speak_escape and speak_escape_pid == {me} then speak_escape:remove() speak_escape = nil end"
    ));
}
