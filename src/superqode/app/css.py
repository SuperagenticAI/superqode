"""
SuperQode App CSS Styles.
"""

APP_CSS = """
Screen { background: #000000; }
TextArea .text-area--placeholder { color: $sq-muted; text-opacity: 100%; }
Input .input--placeholder { color: $sq-muted; text-opacity: 100%; }
Input.-empty { color: $sq-muted; }
Input.-empty:focus { color: $sq-muted; }

Screen > .screen--selection {
    background: $sq-selected-bg;
    color: $sq-selected-text;
    text-style: bold;
}

/* Consequential state changes. Textual owns lifecycle and stacking. */
ToastRack {
    dock: top;
    /* Keep transient feedback close to the user's focal line instead of
       tucking it into a terminal corner. */
    align: center top;
    margin-top: 1;
    padding: 0 2;
}
ToastHolder {
    align-horizontal: center;
}
Toast {
    width: auto;
    max-width: 76%;
    min-width: 30;
    height: auto;
    margin-top: 1;
    padding: 0 1;
    background: $sq-surface2;
    color: $sq-text;
    border: round $sq-border-muted;
}
Toast .toast--title {
    text-style: bold;
    color: $sq-text;
}
/* Textual calls successful app notifications "information". Use the same
   purple -> pink -> orange identity as the SuperQode logo for routine product
   confirmations such as Model ready, Connected, and Disconnected. */
Toast.-information {
    background: $sq-bg;
    color: $sq-text;
    border: round $sq-purple;
    border-left: thick $sq-purple;
    border-right: thick $sq-orange;
}
Toast.-information .toast--title { color: $sq-pink; }
Toast.-warning {
    background: $sq-tool-pending-bg;
    color: $sq-text;
    border: round $sq-warning;
    border-left: thick $sq-warning;
}
Toast.-warning .toast--title { color: $sq-warning; }
Toast.-error {
    background: $sq-tool-error-bg;
    color: $sq-text;
    border: round $sq-error;
    border-left: thick $sq-error;
}
Toast.-error .toast--title { color: $sq-error; }

#main-grid { height: 100%; layout: horizontal; }
.compact-appearance #input-box { margin: 0; }
.compact-appearance #status-bar { padding-top: 0; min-height: 2; }
.compact-appearance ConversationLog { padding-top: 0; padding-bottom: 0; }
.compact-appearance #hints { height: 1; }

/* Sidebar - hidden by default */
#sidebar {
    width: 34;
    background: #000000;
    border-right: tall #1a1a1a;
    display: none;
}
#sidebar.visible {
    display: block;
}

/* Compact sidebar (tree only) */
#compact-sidebar {
    width: 32;
    background: #000000;
    border-right: tall #1a1a1a;
    display: none;
    padding: 1;
}
#compact-sidebar.visible { display: block; }
#sidebar-title { text-align: center; color: #a855f7; text-style: bold; margin-bottom: 1; }
#sidebar-tree { height: 1fr; background: #000000; }

/* Collapsible Sidebar (new) */
CollapsibleSidebar {
    width: 100%;
    height: 100%;
}
CollapsibleSidebar SidebarTabs { height: 3; }
CollapsibleSidebar SidebarTabs Select { width: 100%; height: 3; }
CollapsibleSidebar SidebarTabs SelectCurrent { background: $sq-surface; color: $sq-text; }

/* Keep the navigator black in dark palettes, including its section contents. */
#sidebar, #sidebar Container, #sidebar Static, #sidebar DirectoryTree,
#sidebar Select, #sidebar SelectCurrent, #sidebar SelectOverlay {
    background: $sq-sidebar-bg;
}

CollapsibleSidebar #file-search.-hidden {
    display: none;
}

CollapsibleSidebar Collapsible {
    border: none;
    background: #000000;
}

CollapsibleSidebar CollapsibleTitle {
    background: #0a0a0a;
    padding: 0 1;
}

CollapsibleSidebar CollapsibleTitle:hover {
    background: #1a1a1a;
}

/* Main content - Warp style layout */
#content { width: 1fr; layout: vertical; }
#content.reviewing-file #prompt-area { display: none; }
#content.reviewing-file.with-workspace-prompt #prompt-area { display: block; }
#workspace-output { height: 1fr; width: 100%; }
#workspace-output.reviewing #conversation { display: none; }
#workspace-output.split #conversation { display: block; width: 40%; }
#workspace-output.split #workspace-viewer { width: 60%; }
#main-grid.workspace-drawer #content { display: none; }
#main-grid.workspace-drawer #sidebar { width: 100%; }
#main-grid.workspace-drawer #sidebar-divider { display: none; }

/* Status bar - ALWAYS visible at top, never hidden */
#status-bar {
    height: auto;
    min-height: 3;
    background: #0a0a0a;
    padding: 1 1 0 1;
    content-align: left top;
    border-bottom: solid #27272a;
}

#install-progress {
    display: none;
    height: auto;
    margin: 0 2;
    padding: 0 1;
    color: #e4e4e7;
    border-left: thick #a855f7;
    background: #12101a;
}
#install-progress.visible { display: block; }

/* Scanning line - shown at TOP when agent is thinking */
#thinking-wave { height: 1; width: 100%; margin: 0; padding: 0; display: none; }
#thinking-wave.visible { display: block; }

#thinking-wave-bottom { height: 1; width: 100%; margin: 0; padding: 0; display: none; }
#thinking-wave-bottom.visible { display: block; }

/* Conversation - main response area (expandable) - FULL WIDTH */
#conversation {
    height: 1fr;
    margin: 0;
    background: #000000;
    border: round #1a1a1a;
    padding: 0 1;
    overflow-x: hidden;
    width: 100%;
}
#log {
    height: 100%;
    background: #000000;
    color: #e4e4e7;
    overflow-x: hidden;
    overflow-y: auto;
    width: 100%;
}
ConversationLog {
    background: #000000;
    width: 100%;
    padding: 0;
    margin: 0;
}
#new-output-indicator {
    display: none;
    dock: bottom;
    layer: overlay;
    width: auto;
    min-width: 32;
    height: 1;
    margin: 0 2 1 0;
    padding: 0 1;
    background: #18111f;
    color: #f472b6;
    text-style: bold;
    content-align: center middle;
}
#new-output-indicator.visible { display: block; }

/* Keep the composer frame stable while the agent works. The TextArea itself
   is disabled in Python, so this is honest status chrome rather than a field
   that looks editable but silently ignores input. */
#prompt-area { height: auto; padding: 0 1; background: #000000; margin-top: 0; border-bottom: solid #1a1a1a; }
#prompt-area.working #input-box { border: round #7c3aed; background: #09060d; }
#prompt-area.working #prompt-symbol { color: #a855f7; }
#prompt-area.action-required #input-box { border: round #f59e0b; background: #0d0903; }
#prompt-area.action-required #prompt-symbol { color: #fbbf24; }
#mode-badge { display: none; }
#input-box {
    height: auto;
    min-height: 4;
    max-height: 10;
    width: 100%;
    background: #000000;
    border: round #3f3f46;
    border-title-color: $sq-text;
    border-subtitle-color: $sq-muted;
    margin: 1 2 0 2;
    padding: 0 1;
    overflow: hidden;
}
/* Focus glow: SuperQode purple border */
#input-box:focus-within { border: round $sq-purple; background: $sq-bg; }
/* One column wider than the "<>" glyph, left aligned, so the trailing gap is
   the gutter rather than a rounding artifact of centring. */
#prompt-symbol {
    width: 3;
    min-width: 3;
    height: 1;
    color: #ec4899;
    text-style: bold;
    padding: 0;
    content-align: left top;
}
#prompt-input {
    width: 1fr;
    height: 2;
    min-height: 2;
    max-height: 8;
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
    scrollbar-gutter: stable;
    overflow: hidden auto;
}
#prompt-completions {
    display: none;
    height: auto;
    max-height: 10;
    margin: 0 2;
    padding: 0;
    background: #120b1a;
    border: solid #7c3aed;
    color: #f4f4f5;
    overflow: hidden;
}
#prompt-completions.visible {
    display: block;
}
#hints { text-align: center; color: #71717a; height: 1; margin-top: 0; padding: 0; }
/* Setup gets room without changing any of its labels or controls. */
Screen.connection-setup #input-box { margin: 0; min-height: 3; max-height: 5; }
Screen.connection-setup #prompt-input { height: 1; min-height: 1; max-height: 3; }
Screen.connection-setup #hints { display: none; }
Screen.connection-setup #conversation { padding: 0; }

#attachment-bar { display: none; height: auto; max-height: 5; margin: 0 2; }
#attachment-bar.visible { display: block; }
#dictation-guide { display: none; height: auto; max-height: 5; margin: 0 2; }
#dictation-guide.visible { display: block; }

#active-tools {
    display: none;
    height: 1;
    margin: 0 2;
    padding: 0;
    color: #a1a1aa;
}
#active-tools.visible {
    display: block;
}

#queued-input {
    display: none;
    height: auto;
    margin: 0 2;
    padding: 0;
    color: #a1a1aa;
}
#queued-input.visible {
    display: block;
}

#plan-review-panel {
    display: none;
    height: auto;
    max-height: 9;
    margin: 0 2;
    padding: 0 1;
    border-left: thick #ec4899;
    background: #100b16;
    color: #e4e4e7;
}
#plan-review-panel.visible {
    display: block;
}

#todo-panel {
    display: none;
    height: auto;
    max-height: 8;
    margin: 0 2;
    padding: 0 1;
    border-left: thick #a855f7;
    color: #e4e4e7;
}
#todo-panel.visible {
    display: block;
}

/* Streaming thinking indicator with changing text - shown when agent is thinking */
#streaming-thinking { height: auto; text-align: left; padding: 0 2; margin-bottom: 1; display: none; }
#streaming-thinking.visible { display: block; }


/* Enhanced sidebar styles */
EnhancedSidebar {
    width: 100%;
    height: 100%;
}

ColorfulDirectoryTree {
    background: #000000;
}

ColorfulDirectoryTree > .tree--guides {
    color: #1a1a1a;
}

ColorfulDirectoryTree > .tree--cursor {
    background: $sq-selected-bg;
    color: $sq-selected-text;
    text-style: bold;
    border-left: tall #a855f7;
}

ColorfulDirectoryTree:focus > .tree--cursor {
    background: $sq-selected-bg;
    color: $sq-selected-text;
    text-style: bold;
    border-left: tall #a855f7;
}

ColorfulDirectoryTree > .tree--highlight-line { background: $sq-hover; }
ColorfulDirectoryTree > .tree--highlight { background: $sq-hover; color: $sq-text; }

/* Resizable Sidebar Divider */
#sidebar-divider {
    width: 3;
    height: 100%;
    background: $sq-surface;
    color: $sq-muted;
}

#sidebar-divider:hover {
    background: $sq-selected-bg;
    color: $sq-selected-text;
}

#sidebar-divider.dragging {
    background: $sq-selected-bg;
    color: $sq-selected-text;
    text-style: bold;
}

#sidebar-divider.-hidden {
    display: none;
}

/* Panel Styles */
.panel-header {
    height: 2;
    background: #0a0a0a;
    border-bottom: solid #1a1a1a;
    padding: 0 1;
}

.panel-content {
    height: 1fr;
    background: #000000;
    padding: 1;
}

.panel-footer {
    height: 2;
    background: #0a0a0a;
    border-top: solid #1a1a1a;
    padding: 0 1;
}

.panel-item {
    height: auto;
    padding: 0 1;
    margin-bottom: 1;
}

.panel-item:hover {
    background: #0a0a0a;
}

.panel-item.selected {
    background: #7c3aed20;
    border-left: solid #7c3aed;
}

/* Agent Panel */
AgentPanel {
    height: 100%;
    background: #000000;
}

AgentPanel .stat-row {
    height: 1;
}

AgentPanel .stat-label {
    width: 12;
    color: #a1a1aa;
}

AgentPanel .stat-value {
    width: 1fr;
    color: #e4e4e7;
}

/* Context Panel */
ContextPanel {
    height: 100%;
    background: #000000;
}

ContextPanel .context-file {
    height: 2;
    padding: 0 1;
}

ContextPanel .context-file:hover {
    background: #0a0a0a;
}

/* Terminal Panel */
TerminalPanel {
    height: 100%;
    background: #000000;
}

TerminalPanel #terminal-output {
    height: 1fr;
    background: #0c0c0c;
    padding: 1;
}

TerminalPanel #terminal-input Input {
    width: 100%;
    background: #0a0a0a;
    border: solid #1a1a1a;
}

TerminalPanel #terminal-input Input:focus {
    border: solid #7c3aed;
}

/* Diff Panel */
DiffPanel {
    height: 100%;
    background: #000000;
}

DiffPanel .diff-file {
    height: 2;
    padding: 0 1;
}

DiffPanel .diff-file:hover {
    background: #0a0a0a;
}

DiffPanel .diff-file.selected {
    background: #7c3aed20;
}

/* History Panel */
HistoryPanel {
    height: 100%;
    background: #000000;
}

HistoryPanel .history-message {
    height: auto;
    padding: 1;
    border-bottom: solid #0a0a0a;
}

HistoryPanel .history-message:hover {
    background: #0a0a0a;
}

/* Sidebar Tab Bar - Compact */
SidebarTabs {
    height: 2;
    width: 100%;
    background: #000000;
    border-bottom: solid #1a1a1a;
    overflow-x: auto;
}

SidebarTabs .tab {
    width: auto;
    min-width: 3;
    height: 100%;
    content-align: center middle;
    text-align: center;
    background: #000000;
    padding: 0 1;
    margin: 0 1;
}

/* Colorful icons - each tab has its own color */
SidebarTabs #tab-files {
    color: #3b82f6;
}

SidebarTabs #tab-code {
    color: #8b5cf6;
}

SidebarTabs #tab-changes {
    color: #10b981;
}

SidebarTabs #tab-search {
    color: #f59e0b;
}

SidebarTabs #tab-agent {
    color: #ec4899;
}

SidebarTabs #tab-context {
    color: #06b6d4;
}

SidebarTabs #tab-diff {
    color: #14b8a6;
}

SidebarTabs #tab-history {
    color: #a855f7;
}

SidebarTabs #tab-qe {
    color: #f59e0b;
}

SidebarTabs .tab:hover {
    text-style: bold;
}

SidebarTabs .tab.active {
    background: #27272a;
    border-bottom: tall #a855f7;
    text-style: bold;
}


/* Hidden view class for panel switching */
#files-view.-hidden,
#code-view.-hidden,
#changes-view.-hidden,
#search-view.-hidden,
#agent-view.-hidden,
#context-view.-hidden,
#terminal-view.-hidden,
#diff-view.-hidden,
#history-view.-hidden {
    display: none;
}

/* Multi-Agent Multiplexer Attention Rail & Split Pane */
#mux-rail {
    width: 26;
    height: 100%;
    background: #07070b;
    border-right: solid #27272a;
    display: none;
}
#mux-rail-header {
    height: auto;
    padding: 1 1;
    border-bottom: solid #1f1f24;
}
#mux-rail-list {
    height: 1fr;
    padding: 0 1;
}
#mux-rail-footer {
    height: auto;
    padding: 0 1;
    color: #71717a;
    border-top: solid #1f1f24;
}
.mux-rail-item {
    height: auto;
    padding: 1 1;
    margin-top: 1;
    background: #0c0c12;
    border: solid #1f1f24;
}
.mux-rail-item:hover {
    background: #171422;
    border: solid #7c3aed;
}
.mux-rail-active {
    background: #1b132b;
    border-left: thick #a855f7;
    border-top: solid #4c1d95;
    border-right: solid #4c1d95;
    border-bottom: solid #4c1d95;
}
.mux-rail-split {
    border-left: thick #06b6d4;
}
.mux-rail-attention {
    border-left: thick #f59e0b;
}
#mux-split-pane {
    width: 1fr;
    height: 100%;
    border-left: solid #2a2a35;
    background: #050508;
    display: none;
}
#mux-split-header {
    height: auto;
    padding: 0 1;
    background: #111118;
    border-bottom: solid #27272a;
}
#mux-split-scroll {
    height: 1fr;
    padding: 1 1;
}
"""
