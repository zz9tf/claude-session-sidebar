import type { AgentRow } from '../types'

const WIDTH_SHARE = 0.2
const MIN_COLUMNS = 28

const STATUS_ORDER = ['running', 'failed', 'killed', 'completed']
export const GLYPHS: Record<string, string> = {
  running: '●',
  completed: '✓',
  failed: '✗',
  killed: '■',
}

/**
 * Sidebar width as a share of the terminal, since a pane opened without
 * `columns` takes the engine's default share, which is wider than wanted.
 */
export const columnsFor = (terminalColumns: number) =>
  Math.max(MIN_COLUMNS, Math.round(terminalColumns * WIDTH_SHARE))

/** Single-line, width-bounded text; pane rows must not wrap. */
export const clip = (text: string, width: number) => {
  const line = text.replace(/\s+/g, ' ').trim()

  return line.length <= width ? line : `${line.slice(0, Math.max(1, width - 1))}…`
}

/**
 * Running agents first, then the ones needing attention; within a status the
 * engine's spawn order is kept (Array.prototype.sort is stable).
 */
const rank = (status: string) => {
  const index = STATUS_ORDER.indexOf(status)

  return index === -1 ? STATUS_ORDER.length : index
}

/** Children follow their parent so indentation reads as a tree. */
export const ordered = (rows: AgentRow[]) => {
  const sorted = [...rows].sort((a, b) => rank(a.status) - rank(b.status))
  const ids = new Set(rows.map(row => row.id))
  const out: { row: AgentRow; depth: number }[] = []
  const visit = (parentId: string | undefined, depth: number) => {
    for (const row of sorted) {
      const isRoot = row.parentId === undefined || !ids.has(row.parentId)
      if (depth === 0 ? isRoot : row.parentId === parentId) {
        out.push({ row, depth })
        visit(row.id, depth + 1)
      }
    }
  }
  visit(undefined, 0)

  return out
}
