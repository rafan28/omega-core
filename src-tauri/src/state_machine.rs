//! Press state machine for Omega desktop shell.
//!
//! Tracks global hotkey actions and transitions between overlay modes:
//! - Quick Launcher (Ctrl+Space)
//! - Web Search (Ctrl+Shift+Space)
//! - Omega AI Mode (Double-Space inside overlay)
//! Handles key repeats (ignores repeats until key is released).
//! Completely pure and deterministic for testability.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShellMode {
    Launcher,
    WebSearch,
    Ai,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShellState {
    Hidden,
    Visible(ShellMode),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShortcutTarget {
    Launcher,
    WebSearch,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeyEvent {
    Pressed(ShortcutTarget),
    Released(ShortcutTarget),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StateAction {
    None,
    ShowLauncher,
    ShowWebSearch,
    ShowAi,
    HideWindow,
}

#[derive(Debug, Clone)]
pub struct PressStateMachine {
    pub state: ShellState,
    pub is_key_down: bool,
    pub current_down_target: Option<ShortcutTarget>,
}

impl PressStateMachine {
    pub fn new() -> Self {
        Self {
            state: ShellState::Hidden,
            is_key_down: false,
            current_down_target: None,
        }
    }

    /// Process a shortcut key event.
    /// Returns the action the window manager should take.
    pub fn handle_key_event(&mut self, event: KeyEvent) -> StateAction {
        match event {
            KeyEvent::Released(target) => {
                if self.current_down_target == Some(target) {
                    self.is_key_down = false;
                    self.current_down_target = None;
                }
                StateAction::None
            }
            KeyEvent::Pressed(target) => {
                // Ignore auto-repeat pulses while the same key is held down
                if self.is_key_down && self.current_down_target == Some(target) {
                    return StateAction::None;
                }
                self.is_key_down = true;
                self.current_down_target = Some(target);

                match target {
                    ShortcutTarget::Launcher => match self.state {
                        ShellState::Hidden => {
                            self.state = ShellState::Visible(ShellMode::Launcher);
                            StateAction::ShowLauncher
                        }
                        ShellState::Visible(ShellMode::Launcher) => {
                            // Toggle close when pressing Launcher shortcut while already in Launcher
                            self.state = ShellState::Hidden;
                            StateAction::HideWindow
                        }
                        ShellState::Visible(_) => {
                            // Switch to Launcher mode from other modes
                            self.state = ShellState::Visible(ShellMode::Launcher);
                            StateAction::ShowLauncher
                        }
                    },
                    ShortcutTarget::WebSearch => match self.state {
                        ShellState::Hidden => {
                            self.state = ShellState::Visible(ShellMode::WebSearch);
                            StateAction::ShowWebSearch
                        }
                        ShellState::Visible(ShellMode::WebSearch) => {
                            // Toggle close when pressing WebSearch shortcut while already in WebSearch
                            self.state = ShellState::Hidden;
                            StateAction::HideWindow
                        }
                        ShellState::Visible(_) => {
                            // Switch to WebSearch mode from other modes
                            self.state = ShellState::Visible(ShellMode::WebSearch);
                            StateAction::ShowWebSearch
                        }
                    },
                }
            }
        }
    }

    /// Inform the state machine that the window was closed externally (Esc, blur, search submit, etc.)
    pub fn set_hidden(&mut self) {
        self.state = ShellState::Hidden;
        self.is_key_down = false;
        self.current_down_target = None;
    }

    /// Set mode explicitly (e.g. from UI double-space, tab, or mode click)
    pub fn set_mode(&mut self, mode: ShellMode) {
        self.state = ShellState::Visible(mode);
    }

    pub fn is_visible(&self) -> bool {
        self.state != ShellState::Hidden
    }

    pub fn current_mode(&self) -> Option<ShellMode> {
        match self.state {
            ShellState::Hidden => None,
            ShellState::Visible(m) => Some(m),
        }
    }
}

impl Default for PressStateMachine {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_launcher_press_from_hidden_shows_launcher() {
        let mut sm = PressStateMachine::new();
        let action = sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher));
        assert_eq!(action, StateAction::ShowLauncher);
        assert_eq!(sm.state, ShellState::Visible(ShellMode::Launcher));
    }

    #[test]
    fn test_launcher_press_while_in_launcher_toggles_closed() {
        let mut sm = PressStateMachine::new();
        sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher));
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::Launcher));

        let action = sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher));
        assert_eq!(action, StateAction::HideWindow);
        assert_eq!(sm.state, ShellState::Hidden);
    }

    #[test]
    fn test_web_search_press_from_hidden_shows_web_search() {
        let mut sm = PressStateMachine::new();
        let action = sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::WebSearch));
        assert_eq!(action, StateAction::ShowWebSearch);
        assert_eq!(sm.state, ShellState::Visible(ShellMode::WebSearch));
    }

    #[test]
    fn test_web_search_press_while_in_web_toggles_closed() {
        let mut sm = PressStateMachine::new();
        sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::WebSearch));
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::WebSearch));

        let action = sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::WebSearch));
        assert_eq!(action, StateAction::HideWindow);
        assert_eq!(sm.state, ShellState::Hidden);
    }

    #[test]
    fn test_switching_modes_via_shortcuts() {
        let mut sm = PressStateMachine::new();

        // 1. Open launcher
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::ShowLauncher
        );
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::Launcher));

        // 2. Switch to web search directly via WebSearch shortcut
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::WebSearch)),
            StateAction::ShowWebSearch
        );
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::WebSearch));
        assert_eq!(sm.state, ShellState::Visible(ShellMode::WebSearch));

        // 3. Switch back to launcher directly
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::ShowLauncher
        );
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::Launcher));
        assert_eq!(sm.state, ShellState::Visible(ShellMode::Launcher));
    }

    #[test]
    fn test_key_repeat_is_ignored() {
        let mut sm = PressStateMachine::new();

        // Initial press
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::ShowLauncher
        );

        // Auto-repeat pulses while key held
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::None
        );
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::None
        );
        assert_eq!(sm.state, ShellState::Visible(ShellMode::Launcher));

        // Released
        assert_eq!(
            sm.handle_key_event(KeyEvent::Released(ShortcutTarget::Launcher)),
            StateAction::None
        );

        // Next press toggles
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::HideWindow
        );
        assert_eq!(sm.state, ShellState::Hidden);
    }

    #[test]
    fn test_external_hide_resets_state() {
        let mut sm = PressStateMachine::new();
        sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher));
        assert!(sm.is_visible());

        sm.set_hidden();
        assert_eq!(sm.state, ShellState::Hidden);
        assert!(!sm.is_visible());

        // Subsequent press behaves as fresh show
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::ShowLauncher
        );
    }

    #[test]
    fn test_ui_mode_switch_to_ai() {
        let mut sm = PressStateMachine::new();
        sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher));
        sm.handle_key_event(KeyEvent::Released(ShortcutTarget::Launcher));
        sm.set_mode(ShellMode::Ai);
        assert_eq!(sm.current_mode(), Some(ShellMode::Ai));

        // Pressing launcher hotkey while in AI switches back to launcher
        assert_eq!(
            sm.handle_key_event(KeyEvent::Pressed(ShortcutTarget::Launcher)),
            StateAction::ShowLauncher
        );
        assert_eq!(sm.current_mode(), Some(ShellMode::Launcher));
    }
}
