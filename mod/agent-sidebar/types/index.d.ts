export type AgentRow = {
  id: string
  type: string
  description: string
  status: string
  parentId?: string
}

export type DetailLine = { kind: 'in' | 'out' | 'tools'; text: string }

export type AgentDetail = { id: string; lines: DetailLine[]; deny?: string }

declare module 'claude-code' {
  interface PluginState {
    'agent-sidebar': {
      agents: AgentRow[]
      selectedId: string | null
      detail: AgentDetail | null
    }
  }
}
