import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { askSupport } from '@/api/supportChat'
import i18next from '@/i18n'
import SupportChatPanel from '../SupportChatPanel.vue'

vi.mock('@/api/supportChat', () => ({ askSupport: vi.fn() }))

it('sends with Enter and preserves Shift+Enter and input method composition', async () => {
  await i18next.changeLanguage('vi')
  const panel = mount(SupportChatPanel, { props: { open: true } })
  try {
    const input = panel.get('textarea')
    await input.setValue('what is cervical screening')
    const transcript = panel.get('[role="log"]')
    for (const modifiers of [{ shiftKey: true }, { isComposing: true }]) {
      const event = new KeyboardEvent('keydown', {
        key: 'Enter',
        cancelable: true,
        ...modifiers,
      })
      input.element.dispatchEvent(event)
      expect(event.defaultPrevented).toBe(false)
    }
    expect(transcript.text()).toBe('')

    await input.trigger('keydown', { key: 'Enter' })
    expect(transcript.text()).toContain(
      i18next.t('questions.what.answer', { ns: 'faq', lng: 'en' }),
    )
    const sources = transcript.get<HTMLDetailsElement>('details')
    const toggle = sources.get('summary')
    expect(toggle.text()).toBe(`${i18next.t('supportChat.sources')} (1)`)
    expect(sources.element.open).toBe(false)
    await toggle.trigger('click')
    expect(sources.element.open).toBe(true)
    expect(sources.get('a').attributes('href')).toBe('/faq')
    await toggle.trigger('click')
    expect(sources.element.open).toBe(false)
    expect(askSupport).not.toHaveBeenCalled()
  } finally {
    panel.unmount()
  }
})

it('formats AI answers as Markdown and treats raw HTML as text', async () => {
  vi.mocked(askSupport).mockResolvedValueOnce({
    answer: '* **HPV 16**\n* **HPV 18**\n\n<img src="example.png">\n\n1. **HPV detected**   **',
    sources: [],
  })
  const panel = mount(SupportChatPanel, { props: { open: true } })
  try {
    await panel.get('textarea').setValue('What are HPV types 16 and 18?')
    await panel.get('form').trigger('submit')
    await flushPromises()

    const answer = panel.get('.support-answer')
    expect(answer.findAll('ul li strong').map((item) => item.text())).toEqual(['HPV 16', 'HPV 18'])
    expect(answer.get('ol li strong').text()).toBe('HPV detected')
    expect(answer.get('ol li').text()).toBe('HPV detected')
    expect(answer.text()).toContain('<img src="example.png">')
    expect(answer.find('img').exists()).toBe(false)
  } finally {
    panel.unmount()
    vi.mocked(askSupport).mockClear()
  }
})
