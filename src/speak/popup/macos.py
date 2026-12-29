"""The macOS card. Run as `python -m speak.popup.macos`; see the package docstring."""

import json
import sys
import threading

import AppKit
from Foundation import NSMakeRect, NSObject
from PyObjCTools import AppHelper

from speak import control

TEXT_WIDTH = 420
PAD = 12
RADIUS = 14
MARGIN = 24  # above the Dock, or the screen edge when it is hidden
FADE = 0.18


class SpeakPanel(AppKit.NSPanel):
    # The card floats over whatever is being typed into, so it must never take focus.
    def canBecomeKeyWindow(self):
        return False

    def canBecomeMainWindow(self):
        return False


class SpeakButton(AppKit.NSButton):
    # Work on the first click even though another app is active, which it always is.
    def acceptsFirstMouse_(self, event):
        return True


class SpeakAction(NSObject):
    def run_(self, sender):
        self.callback()


def _symbol(name, label):
    return AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, label)


def _rounded(radius):
    """A stretchable rounded rectangle, for masking a view of any size."""
    side = radius * 2 + 1

    def draw(rect):
        AppKit.NSColor.blackColor().set()
        AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius).fill()
        return True

    image = AppKit.NSImage.imageWithSize_flipped_drawingHandler_((side, side), False, draw)
    image.setCapInsets_(AppKit.NSEdgeInsets(radius, radius, radius, radius))
    image.setResizingMode_(AppKit.NSImageResizingModeStretch)
    return image


class Card:
    """`set_speed(speed)` returns the speed it settled on; `stop()` ends the speech."""

    def __init__(self, set_speed, stop):
        AppKit.NSApplication.sharedApplication()
        self._set_speed = set_speed
        self._speed = 1.0
        self._screen = None
        self._actions = []  # NSButton does not retain its target

        icon = AppKit.NSImageView.imageViewWithImage_(_symbol("speaker.wave.2.fill", "Speaking"))
        icon.setContentTintColor_(AppKit.NSColor.controlAccentColor())

        self.sentence = AppKit.NSTextField.wrappingLabelWithString_("")
        self.sentence.setPreferredMaxLayoutWidth_(TEXT_WIDTH)
        self.sentence.setSelectable_(False)
        self.sentence.setMaximumNumberOfLines_(8)

        self.speed_label = AppKit.NSTextField.labelWithString_("")
        self.speed_label.setFont_(AppKit.NSFont.monospacedDigitSystemFontOfSize_weight_(
            13, AppKit.NSFontWeightSemibold))
        self.speed_label.setTextColor_(AppKit.NSColor.secondaryLabelColor())

        self.slower = self._button("minus", "Slower", lambda: self._nudge(-control.STEP))
        self.faster = self._button("plus", "Faster", lambda: self._nudge(control.STEP))
        self.stop = self._button("stop.fill", "Stop", stop)

        self._row = AppKit.NSStackView.stackViewWithViews_(
            [icon, self.sentence, self.speed_label, self.slower, self.faster, self.stop])
        self._row.setSpacing_(10)
        for view in (icon, self.speed_label, self.slower, self.faster, self.stop):
            view.setContentCompressionResistancePriority_forOrientation_(
                AppKit.NSLayoutPriorityRequired, AppKit.NSLayoutConstraintOrientationHorizontal)

        self.panel = self._panel()

    def _button(self, symbol, label, callback):
        action = SpeakAction.alloc().init()
        action.callback = callback
        self._actions.append(action)
        button = SpeakButton.buttonWithImage_target_action_(_symbol(symbol, label), action, "run:")
        button.setBezelStyle_(AppKit.NSBezelStyleCircular)
        button.setToolTip_(label)
        return button

    def _panel(self):
        panel = SpeakPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 100, 50),
            AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered, False)
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
            | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        panel.setHidesOnDeactivate_(False)
        panel.setReleasedWhenClosed_(False)
        panel.setAllowsToolTipsWhenApplicationIsInactive_(True)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setAlphaValue_(0)

        back = AppKit.NSVisualEffectView.alloc().init()
        back.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
        back.setState_(AppKit.NSVisualEffectStateActive)
        back.setMaskImage_(_rounded(RADIUS))  # unlike a layer radius, shapes the shadow too
        panel.setContentView_(back)

        row = self._row
        row.setTranslatesAutoresizingMaskIntoConstraints_(False)
        back.addSubview_(row)
        AppKit.NSLayoutConstraint.activateConstraints_([
            row.leadingAnchor().constraintEqualToAnchor_constant_(back.leadingAnchor(), PAD),
            row.trailingAnchor().constraintEqualToAnchor_constant_(back.trailingAnchor(), -PAD),
            row.topAnchor().constraintEqualToAnchor_constant_(back.topAnchor(), PAD),
            row.bottomAnchor().constraintEqualToAnchor_constant_(back.bottomAnchor(), -PAD)])
        return panel

    def _nudge(self, by):
        # Counted from what the card shows, so quick clicks add up without waiting
        # for speak to answer each one.
        self._show_speed(self._set_speed(control.clamp(self._speed + by)))

    def _show_speed(self, speed):
        self._speed = speed
        self.speed_label.setStringValue_("%.1fx" % speed)
        self.slower.setEnabled_(speed > control.MIN_SPEED)
        self.faster.setEnabled_(speed < control.MAX_SPEED)

    def update(self, text, speed):
        self.sentence.setStringValue_(text)
        self._show_speed(speed)

        self._screen = self._screen or AppKit.NSScreen.mainScreen()
        area = self._screen.visibleFrame()
        size = self.panel.contentView().fittingSize()
        self.panel.setFrame_display_(NSMakeRect(
            area.origin.x + (area.size.width - size.width) / 2,
            area.origin.y + MARGIN, size.width, size.height), True)
        self.panel.invalidateShadow()

    def fade(self, alpha):
        AppKit.NSAnimationContext.beginGrouping()
        AppKit.NSAnimationContext.currentContext().setDuration_(FADE)
        self.panel.animator().setAlphaValue_(alpha)
        AppKit.NSAnimationContext.endGrouping()

    def open(self):
        self.panel.orderFrontRegardless()
        self.fade(1)


def main():
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)  # no Dock icon
    card = Card(control.set_speed, control.stop)

    def show(message):
        card.update(message["text"], message["speed"])
        if not card.panel.isVisible():
            card.open()

    def close():
        card.fade(0)
        AppHelper.callLater(FADE + 0.05, app.terminate_, None)

    def read():
        for line in sys.stdin:
            AppHelper.callAfter(show, json.loads(line))
        AppHelper.callAfter(close)

    threading.Thread(target=read, daemon=True).start()
    AppHelper.runEventLoop(installInterrupt=True)


if __name__ == "__main__":
    main()
