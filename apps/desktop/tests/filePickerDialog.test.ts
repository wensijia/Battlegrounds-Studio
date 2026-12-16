import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const browse = vi.fn()
const drives = vi.fn()

vi.mock('../src/api', () => ({
  ApiError: class ApiError extends Error {},
  systemApi: {
    browse: (...args: unknown[]) => browse(...args),
    drives: () => drives(),
  },
}))

import FilePickerDialog from '../src/components/FilePickerDialog.vue'
import { i18n } from '../src/i18n'
import { pushPickerHistory } from '../src/utils/pickerHistory'

function listing(path: string) {
  return { path, parent: null, directories: [], files: [] }
}

async function openPicker() {
  const wrapper = mount(FilePickerDialog, {
    props: { open: false, title: '选择背景音乐' },
    global: { plugins: [i18n], stubs: { teleport: true } },
  })
  await wrapper.setProps({ open: true })
  await flushPromises()
  return wrapper
}

describe('FilePickerDialog', () => {
  beforeEach(() => {
    window.localStorage.clear()
    browse.mockReset().mockImplementation(async (path?: string) => listing(path ?? 'C:\\Users'))
    drives.mockReset().mockResolvedValue({
      drives: [
        { name: 'C:', path: 'C:\\', label: 'System', kind: 'fixed' },
        { name: 'D:', path: 'D:\\', label: '', kind: 'removable' },
      ],
    })
  })

  it('lists drives and jumps to a drive root', async () => {
    const wrapper = await openPicker()

    const buttons = wrapper.findAll('.picker-drive')
    expect(buttons.map((button) => button.text())).toEqual(['C:System', 'D:'])

    await buttons[1]?.trigger('click')
    await flushPromises()

    expect(browse).toHaveBeenCalledWith('D:\\', undefined)
    wrapper.unmount()
  })

  it('reuses a recent file from history', async () => {
    pushPickerHistory([], { path: 'C:\\Music\\song.mp3', kind: 'file' })
    const wrapper = await openPicker()

    const rows = wrapper.findAll('.picker-history-open')
    expect(rows).toHaveLength(1)

    await rows[0]?.trigger('click')
    expect(wrapper.find('.picker-selected').text()).toContain('C:\\Music\\song.mp3')

    await rows[0]?.trigger('dblclick')
    expect(wrapper.emitted('select')?.[0]).toEqual(['C:\\Music\\song.mp3'])
    wrapper.unmount()
  })

  it('removes and clears history entries', async () => {
    pushPickerHistory([], { path: 'C:\\Music', kind: 'dir' })
    pushPickerHistory(
      [
        { path: 'C:\\Music', kind: 'dir', usedAt: 0 },
      ],
      { path: 'C:\\Music\\song.mp3', kind: 'file' },
    )
    const wrapper = await openPicker()

    await wrapper.find('.picker-history-remove').trigger('click')
    expect(wrapper.findAll('.picker-history-open')).toHaveLength(1)

    await wrapper.find('.picker-history-head button').trigger('click')
    expect(wrapper.find('.picker-history').exists()).toBe(false)
    wrapper.unmount()
  })
})
