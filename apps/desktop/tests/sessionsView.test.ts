import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SessionSummary } from '../src/api/types'

const list = vi.fn()
const remove = vi.fn()
const removeMany = vi.fn()
const push = vi.fn()
const dashboardGet = vi.fn()
const healthGet = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

vi.mock('../src/api', () => ({
  ApiError: class ApiError extends Error {
    readonly code = 'REQUEST_FAILED'
  },
  sessionApi: {
    list: (...args: unknown[]) => list(...args),
    remove: (...args: unknown[]) => remove(...args),
    removeMany: (...args: unknown[]) => removeMany(...args),
  },
  dashboardApi: { get: (...args: unknown[]) => dashboardGet(...args) },
  healthApi: { get: (...args: unknown[]) => healthGet(...args) },
  agentApi: {
    start: vi.fn(),
    stop: vi.fn(),
    rescan: vi.fn(),
  },
  wsUrl: 'ws://127.0.0.1:8787/ws/events',
}))

import SessionsView from '../src/views/SessionsView.vue'
import { i18n } from '../src/i18n'
import { useAppStore } from '../src/stores/app'

function session(overrides: Partial<SessionSummary> & { id: string }): SessionSummary {
  return {
    profile_id: 'profile_1',
    game_mode: 'BATTLEGROUNDS',
    started_at: '2026-12-15T10:00:00Z',
    ended_at: '2026-12-15T10:20:00Z',
    result_rank: null,
    hero_id: null,
    hero_name: 'Ragnaros',
    recording_status: 'COMPLETED',
    analysis_status: 'DONE',
    source: 'LOG',
    confidence: 0.9,
    stop_reason: 'GAME_ENDED',
    error_message: null,
    ...overrides,
  }
}

async function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(SessionsView, {
    global: { plugins: [pinia, i18n], stubs: { teleport: true } },
  })
  await flushPromises()
  return wrapper
}

describe('SessionsView', () => {
  beforeEach(() => {
    i18n.global.locale.value = 'zh-CN'
    window.localStorage.clear()
    list.mockReset()
    remove.mockReset()
    removeMany.mockReset()
    push.mockReset()
    dashboardGet.mockReset()
    healthGet.mockReset()
  })

  it('shows final ranks, unknown ranks and the confidence explanation', async () => {
    list.mockResolvedValue({
      items: [
        session({ id: 'sess_first', result_rank: 3 }),
        session({ id: 'sess_second', result_rank: null }),
      ],
      total: 2,
    })

    const wrapper = await mountView()
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.text()).toContain('第 3 名')
    expect(rows[1]?.text()).toContain('未识别')

    const headers = wrapper.findAll('thead th').map((header) => header.text())
    expect(headers.some((header) => header.includes('最终排名'))).toBe(true)
    expect(wrapper.find('thead th[title]').attributes('title')).toContain('识别质量')
    expect(wrapper.find('.confidence-note').text()).toContain('不代表胜率')
    expect(wrapper.find('.confidence-note').text()).toContain('分析得分')
    wrapper.unmount()
  })

  it('offers file deletion only for selected sessions with completed recordings', async () => {
    list.mockResolvedValue({
      items: [
        session({ id: 'sess_a', recording_status: 'RECORDING', result_rank: 2 }),
        session({ id: 'sess_b', recording_status: 'COMPLETED', result_rank: 1 }),
      ],
      total: 2,
    })

    const wrapper = await mountView()
    const rowCheckboxes = wrapper.findAll('tbody input[type="checkbox"]')
    await rowCheckboxes[0]?.setValue(true)
    expect(wrapper.find('.selection-bar').text()).toContain('已选择 1 个对局')

    await wrapper.find('[data-testid="batch-delete"]').trigger('click')
    expect(wrapper.find('[role="dialog"] .dialog-title').text()).toContain('删除 1 个对局记录')
    expect(wrapper.find('[role="dialog"] .dialog-body input[type="checkbox"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('batch-deletes selected sessions, optionally removes files and reports partial warnings', async () => {
    list
      .mockResolvedValueOnce({
        items: [
          session({ id: 'sess_1', result_rank: 3 }),
          session({ id: 'sess_2', result_rank: 4 }),
          session({ id: 'sess_3', result_rank: 1 }),
        ],
        total: 3,
      })
      .mockResolvedValueOnce({
        items: [session({ id: 'sess_3', result_rank: 1 })],
        total: 1,
      })
    removeMany.mockResolvedValue({
      message: 'Game sessions deleted',
      requested: 2,
      deleted: 2,
      deleted_ids: ['sess_1', 'sess_2'],
      missing_ids: ['sess_missing'],
      files_deleted: 1,
      file_errors: ['second.mkv: Access denied'],
    })

    const wrapper = await mountView()
    const selectAll = wrapper.find('thead input[type="checkbox"]')
    await selectAll.setValue(true)
    expect((selectAll.element as HTMLInputElement).checked).toBe(true)
    expect((selectAll.element as HTMLInputElement).indeterminate).toBe(false)
    expect(wrapper.findAll('tbody input[type="checkbox"]:checked')).toHaveLength(3)

    // Unchecking one row makes the page checkbox indeterminate.
    await wrapper.findAll('tbody input[type="checkbox"]')[2]?.setValue(false)
    expect((wrapper.find('thead input[type="checkbox"]').element as HTMLInputElement).indeterminate).toBe(true)
    expect(wrapper.find('.selection-bar').text()).toContain('已选择 2 个对局')

    await wrapper.find('[data-testid="batch-delete"]').trigger('click')
    const dialog = wrapper.find('[role="dialog"]')
    expect(dialog.find('.dialog-title').text()).toContain('删除 2 个对局记录')
    const deleteFiles = dialog.find('.dialog-body input[type="checkbox"]')
    expect(deleteFiles.exists()).toBe(true)
    await deleteFiles.setValue(true)

    await dialog.find('.dialog-actions .btn-danger').trigger('click')
    await flushPromises()

    expect(removeMany).toHaveBeenCalledWith(['sess_1', 'sess_2'], true)
    expect(list).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.find('.selection-bar').exists()).toBe(false)
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    const warning = wrapper.find('.notice-warn').text()
    expect(warning).toContain('1 个对局已不存在或已被删除')
    expect(warning).toContain('部分录像文件未能删除')
    expect(warning).toContain('second.mkv: Access denied')
    wrapper.unmount()
  })

  it('refreshes the visible session list when a match ends', async () => {
    list
      .mockResolvedValueOnce({
        items: [session({ id: 'sess_old', result_rank: 3 })],
        total: 1,
      })
      .mockResolvedValueOnce({
        items: [
          session({ id: 'sess_new', result_rank: 1, ended_at: '2026-12-16T13:00:00Z' }),
          session({ id: 'sess_old', result_rank: 3 }),
        ],
        total: 2,
      })

    const wrapper = await mountView()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.text()).not.toContain('第 1 名')

    const store = useAppStore()
    store.lastEvent = {
      type: 'session.ended',
      payload: { session_id: 'sess_new', recording_status: 'COMPLETED' },
    }
    await flushPromises()

    expect(list).toHaveBeenCalledTimes(2)
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.text()).toContain('第 1 名')
    wrapper.unmount()
  })
})
