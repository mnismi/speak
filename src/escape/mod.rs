//! The Escape key stops the voice. The focused app does not see that key press.

#[cfg_attr(target_os = "linux", path = "hyprland.rs")]
#[cfg_attr(target_os = "macos", path = "macos.rs")]
#[cfg_attr(windows, path = "windows.rs")]
mod system;

pub use system::{grab, poll, release};
