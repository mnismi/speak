## Unverified

- **macOS ducking** has not yet been run on a real Mac. Two things to confirm there:
  that `speak --selftest` reports `ducking: macos`, and that with music playing,
  `speak "testing"` pauses it and resumes it. If the key is ignored, check
  System Settings > Privacy & Security > Accessibility for the terminal running
  Claude Code. If it is still ignored with permission granted, macOS has restricted
  synthesised media keys and the fallback is dipping system output volume instead.
