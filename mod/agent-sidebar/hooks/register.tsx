import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { AgentDetail, AgentRow, DetailLine } from '../types'

import { GLYPHS, clip, columnsFor, ordered } from './rows'

const PANE = 'agent-sidebar'
const TITLE = 'Agents'
const REFRESH_MS = 2000
const DETAIL_MESSAGES = 6

const agents = atom({ plugin: 'agent-sidebar', key: 'agents' } as const, [])
const selectedId = atom({ plugin: 'agent-sidebar', key: 'selectedId' } as const, null)
const detail = atom({ plugin: 'agent-sidebar', key: 'detail' } as const, null)

/** The last messages of one agent, reduced to one line per prompt, reply and tool batch. */
const loadDetail = async ($: EngineInterface, id: string): Promise<AgentDetail> => {
  const found = await $.session.messages({ agentId: id })
  if ('deny' in found) {
    return { id, lines: [], deny: found.deny }
  }

  const lines: DetailLine[] = []
  for (const message of found.slice(-DETAIL_MESSAGES)) {
    if (message.text !== '') {
      lines.push({ kind: message.role === 'user' ? 'in' : 'out', text: message.text })
    }
    if (message.toolUses.length > 0) {
      lines.push({ kind: 'tools', text: message.toolUses.map(use => `⚙ ${use.tool}`).join(' ') })
    }
  }

  return { id, lines }
}

/** Writes only on change, so an idle session does not redraw the pane every tick. */
const refresh = async ($: EngineInterface) => {
  const list = await $.agent.list()
  const rows: AgentRow[] = list.map(agent => ({
    id: agent.id,
    type: agent.type,
    description: agent.description,
    status: agent.status,
    parentId: agent.parentId,
  }))
  const previous = await read($, agents)
  if (JSON.stringify(previous) !== JSON.stringify(rows)) {
    await update($, agents, () => rows)
  }

  const id = await read($, selectedId)
  if (id !== null) {
    const next = await loadDetail($, id)
    if (JSON.stringify(await read($, detail)) !== JSON.stringify(next)) {
      await update($, detail, () => next)
    }
  }
}

const select = async ($: EngineInterface, id: string | null) => {
  await update($, selectedId, () => id)
  await update($, detail, () => null)
  if (id !== null) {
    const loaded = await loadDetail($, id)
    await update($, detail, () => loaded)
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'agent-sidebar',
      description: 'Open the agent sidebar (status of every agent in this session)',
    })
    void $.ui.open({ id: PANE, title: TITLE, columns: columnsFor(200) })
    $.clock.every(REFRESH_MS, () => void refresh($))

    return next(e)
  })

  on('command.run', { command: 'agent-sidebar' }, async ($, e) => {
    await $.ui.open({ id: PANE, title: TITLE, columns: columnsFor(e.presentation.columns) })
    await refresh($)

    return { text: 'Agent sidebar opened.' }
  })

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    await refresh($)

    return result
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Text } = $.ui.resolve(e)
    const width = e.props.bodyColumns
    const rows = await read($, agents)
    const chosen = await read($, selectedId)
    const shown = await read($, detail)
    const running = rows.filter(row => row.status === 'running').length
    const chosenRow = rows.find(row => row.id === chosen)

    return (
      <Box flexDirection="column">
        <Text bold>
          AGENTS <Text dimColor>{running} running · {rows.length}</Text>
        </Text>
        {rows.length === 0 && <Text dimColor>No agents in this session yet.</Text>}
        {ordered(rows).map(({ row, depth }) => {
          const isChosen = row.id === chosen
          const mark = isChosen ? '▸' : (GLYPHS[row.status] ?? '○')
          const label = `${'  '.repeat(depth)}${mark} ${row.type}  ${row.description}`

          return (
            <Button
              key={`agent-${row.id}`}
              plain
              dimColor={row.status !== 'running' && !isChosen}
              label={clip(label, width)}
              onPress={() => select($, isChosen ? null : row.id)}
            />
          )
        })}
        {chosenRow !== undefined && (
          <Box flexDirection="column" marginTop={1}>
            <Text dimColor>{'─'.repeat(width)}</Text>
            <Text bold>
              {clip(`${chosenRow.type} · ${chosenRow.status}`, width)}
            </Text>
            <Text wrap="wrap">{chosenRow.description}</Text>
            {shown === null && <Text dimColor>Loading…</Text>}
            {shown?.deny !== undefined && <Text dimColor wrap="wrap">{shown.deny}</Text>}
            {shown?.lines.map(line => (
              <Text dimColor={line.kind === 'tools'} wrap="truncate-end">
                {line.kind === 'in' ? '› ' : line.kind === 'out' ? '‹ ' : '  '}
                {clip(line.text, width - 2)}
              </Text>
            ))}
            <Button key="close-detail" label="close" onPress={() => select($, null)} />
          </Box>
        )}
      </Box>
    )
  })
}
