import { expect, test } from 'claude-code/testing'

import { clip, columnsFor, ordered } from '../hooks/rows'

const PANE_PROPS = {
  title: 'Agents',
  isFocused: false,
  bodyColumns: 32,
  placement: 'dock',
  scroll: { offset: 0, bodyRows: 30 },
  view: {},
} as const

test('orders running agents first and nests children under their parent', () => {
  const rows = ordered([
    { id: 'a1', type: 'Plan', description: 'design', status: 'completed' },
    { id: 'a2', type: 'Explore', description: 'search', status: 'running' },
    { id: 'a3', type: 'Explore', description: 'sub', status: 'failed', parentId: 'a1' },
  ])

  expect(rows.map(({ row, depth }) => `${row.id}:${depth}`)).toEqual(['a2:0', 'a1:0', 'a3:1'])
})

test('clips rows to the pane width and sizes the pane at a fifth of the terminal', () => {
  expect(clip('find   api\nusages', 8)).toBe('find ap…')
  expect(columnsFor(200)).toBe(40)
  expect(columnsFor(100)).toBe(28)
})

test('draws an empty sidebar on every surface', async $ => {
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({
      plugin: 'agent-sidebar',
      surface,
      component: 'Pane',
      requestId: 'agent-sidebar',
      props: PANE_PROPS,
    })
    expect(await ui.find({ type: 'Text', text: /No agents in this session yet/ })).toBeDefined()
    await ui.unmount()
  }
})
