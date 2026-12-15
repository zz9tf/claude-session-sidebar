# Agent Sidebar: design (v0.1)

## Goal

A narrow, always-on panel that shows every agent of the current Claude Code
session and its status at a glance, so the person can see what each agent is
doing without leaving the conversation, and drill into one agent with a click.

## What the platform allows (constraints that shape the design)

| Want | Reality on Claude Code 2.1.287 | Consequence |
| --- | --- | --- |
| Sidebar on the left | A plugin `Pane` docks *beside* the transcript; the engine picks the side | v0.1 uses the engine's dock side; side is not configurable |
| ~20% width | `$.ui.open({ columns })` requests a width; a width the person drags wins | Request `round(terminalColumns * 0.2)`, min 28 |
| Docked panel at all | Docking needs the fullscreen layout and >= 110 columns; otherwise the pane sits inline above the prompt | Document it; render adapts to `bodyColumns` |
| Click row -> right side shows that agent | Which transcript the main area shows is the person's choice (tasks list); a plugin can only read it (`view.agentId`) | Detail is drawn inside the sidebar, below the list |
| All background sessions (`claude agents`) | `$.agent.list()` covers this session's subagents and teammates only | v0.1 scope: current session's agents |

## Layout

```
+-- transcript (~80%) -------------------+-- Agents (~20%) ------+
|                                        | AGENTS 2 running · 5  |
|                                        | ● Explore  find api.. |
|                                        | ● general  write te.. |
|                                        | ✓ Plan     design s.. |
|                                        | ✗ general  fetch do.. |
|                                        | ──────────────────── |
|                                        | ▸ Explore · running   |
|                                        | find api usages       |
|                                        | › Search for the...   |
|                                        | ‹ Found 12 call si... |
|                                        |   ⚙ Grep ⚙ Read       |
|                                        | [ close ]             |
+----------------------------------------+-----------------------+
```

### Section 1: header
`AGENTS <n running> · <total>`.

### Section 2: agent list
- One row per agent, sorted: running first, then failed, killed, completed;
  stable by spawn order within a group.
- Row = status glyph + type + description, truncated to the pane width.
- Glyphs: `●` running, `✓` completed, `✗` failed, `■` killed, `○` other.
- Subagents spawned by another subagent are indented one level under their parent.
- The selected row is marked with `▸`.
- Each row is a plain `Button`: click it (or Tab + Enter while the pane is
  focused) to select; clicking the selected row again deselects it.

### Section 3: detail of the selected agent
- `type · status`, then the full description.
- The last 6 messages of that agent's transcript (`$.session.messages({ agentId })`):
  `›` for prompts sent to it, `‹` for its replies, followed by the tools it called (`⚙ Grep`).
- If the transcript cannot be read, the reason the engine gave is shown dim.
- A `close` button clears the selection.

## Data flow

- `session.start`: register `/agent-sidebar`, open the pane, start a 2s timer.
- Timer and `turn.complete`: `refresh()` = `$.agent.list()` -> `agents` state;
  if an agent is selected, re-read its last messages -> `detail` state.
- `/agent-sidebar`: (re)opens the pane at 20% of the current terminal width.
- Row press: set `selectedId`, fetch its detail immediately.
- `ui.render` on the `Pane` only reads state; it never calls the engine.

State (`$.state`, survives hot reloads):
`agents: AgentRow[]`, `selectedId: string | null`, `detail: AgentDetail | null`.

## Out of scope for v0.1 (candidates for later iterations)

1. Listing other independent background sessions (would need reading
   `claude agents` data via `$.process.run` or job files).
2. Side-by-side list | detail inside one wider pane.
3. Per-agent elapsed time, token usage, last tool call in the row.
4. Actions on a row: stop, send a message (`$.session.send`).
5. Colors per status.
