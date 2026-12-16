import { mount, type VueWrapper } from '@vue/test-utils'
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { TimeSpliceSelection } from '../src/api/types'
import TimeSpliceDialog from '../src/components/TimeSpliceDialog.vue'
import { i18n } from '../src/i18n'

async function mountDialog(): Promise<VueWrapper> {
  const wrapper = mount(TimeSpliceDialog, {
    props: { open: true, videoSrc: 'blob:time-splice-test', durationMs: 8000 },
    global: { plugins: [i18n], stubs: { teleport: true } },
  })
  await nextTick()
  await nextTick()
  return wrapper
}

async function markRange(wrapper: VueWrapper, startMs: number, endMs: number): Promise<void> {
  const slider = wrapper.find('input.splice-slider')
  await slider.setValue(String(startMs))
  await wrapper.find('[data-testid="splice-mark-start"]').trigger('click')
  await slider.setValue(String(endMs))
  await wrapper.find('[data-testid="splice-mark-end"]').trigger('click')
  await nextTick()
}

async function markThreeGaps(wrapper: VueWrapper): Promise<void> {
  await markRange(wrapper, 1000, 2000)
  await markRange(wrapper, 4000, 5000)
  expect(wrapper.findAll('.splice-gap-row')).toHaveLength(3)
}

describe('TimeSpliceDialog gap policies', () => {
  beforeEach(() => {
    i18n.global.locale.value = 'zh-CN'
    vi.spyOn(window.HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
  })

  it('configures each gap independently and emits its mixed actions', async () => {
    const wrapper = await mountDialog()
    await markThreeGaps(wrapper)

    let rows = wrapper.findAll('.splice-gap-row')
    expect(rows[0]?.text()).toContain('0:00 → 0:01')
    expect(rows[1]?.text()).toContain('0:02 → 0:04')
    expect(rows[2]?.text()).toContain('0:05 → 0:08')

    await rows[0]?.find('select').setValue('REMOVE')
    rows = wrapper.findAll('.splice-gap-row')
    expect(rows[0]?.find('select').element.value).toBe('REMOVE')
    expect(rows[0]?.find('input[type="number"]').exists()).toBe(false)

    await rows[1]?.find('select').setValue('FAST_FORWARD')
    await rows[1]?.find('input[type="number"]').setValue(4)
    rows = wrapper.findAll('.splice-gap-row')
    expect((rows[1]?.find('input[type="number"]').element as HTMLInputElement).value).toBe('4')
    expect((rows[2]?.find('input[type="number"]').element as HTMLInputElement).value).toBe('2')

    await wrapper.find('[data-testid="splice-confirm"]').trigger('click')
    expect(wrapper.emitted('confirm')).toHaveLength(1)
    const selection = wrapper.emitted('confirm')?.[0]?.[0] as TimeSpliceSelection
    expect(selection).toEqual({
      ranges: [
        { start_ms: 1000, end_ms: 2000 },
        { start_ms: 4000, end_ms: 5000 },
      ],
      gaps: [
        { start_ms: 0, end_ms: 1000, mode: 'REMOVE' },
        { start_ms: 2000, end_ms: 4000, mode: 'FAST_FORWARD', speed: 4 },
        { start_ms: 5000, end_ms: 8000, mode: 'FAST_FORWARD', speed: 2 },
      ],
    })
    wrapper.unmount()
  })

  it('applies one action to manually selected gaps and supports select all', async () => {
    const wrapper = await mountDialog()
    await markThreeGaps(wrapper)

    let rows = wrapper.findAll('.splice-gap-row')
    await rows[0]?.find('input[type="checkbox"]').setValue(true)
    await rows[2]?.find('input[type="checkbox"]').setValue(true)
    expect(wrapper.find('.splice-gap-bulk').text()).toContain('已选 2 个')
    expect(wrapper.find('[data-testid="splice-apply-gaps"]').text()).toContain('应用到所选（2）')

    await wrapper.find('.splice-bulk-row select').setValue('REMOVE')
    await wrapper.find('[data-testid="splice-apply-gaps"]').trigger('click')
    rows = wrapper.findAll('.splice-gap-row')
    expect(rows[0]?.find('select').element.value).toBe('REMOVE')
    expect(rows[1]?.find('select').element.value).toBe('FAST_FORWARD')
    expect((rows[1]?.find('input[type="number"]').element as HTMLInputElement).value).toBe('2')
    expect(rows[2]?.find('select').element.value).toBe('REMOVE')

    await wrapper.find('.splice-gap-bulk input[type="checkbox"]').setValue(true)
    expect(wrapper.find('.splice-gap-bulk').text()).toContain('已选 3 个')
    rows = wrapper.findAll('.splice-gap-row')
    expect(rows.every((row) => {
      const checkbox = row.find('input[type="checkbox"]')
      return (checkbox.element as HTMLInputElement).checked
    })).toBe(true)

    await wrapper.find('[data-testid="splice-confirm"]').trigger('click')
    const selection = wrapper.emitted('confirm')?.[0]?.[0] as TimeSpliceSelection
    expect(selection.gaps).toEqual([
      { start_ms: 0, end_ms: 1000, mode: 'REMOVE' },
      { start_ms: 2000, end_ms: 4000, mode: 'FAST_FORWARD', speed: 2 },
      { start_ms: 5000, end_ms: 8000, mode: 'REMOVE' },
    ])
    wrapper.unmount()
  })
})
