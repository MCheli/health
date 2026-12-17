import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

function reply(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

describe('router guard', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  async function makeRouter() {
    return { mod: await import('@/router') }
  }

  it('lets anyone open /privacy', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(401, { detail: 'Not signed in' })))
    const { mod } = await makeRouter()
    await mod.router.push('/privacy')
    expect(mod.router.currentRoute.value.name).toBe('privacy')
  })

  it('sends a signed-out visitor to the sign-in page', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(401, { detail: 'Not signed in' })))
    const { mod } = await makeRouter()
    await mod.router.push('/')
    expect(mod.router.currentRoute.value.name).toBe('login')
  })

  it('keeps a viewer off owner pages', async () => {
    const me = { email: 'v@example.com', name: 'V', is_owner: false, access: [{ owner_id: 'o1', owner_name: 'Owner', is_self: false, physical_score: true, physical_details: false, mental_score: false, mental_details: false }] }
    vi.stubGlobal('fetch', vi.fn(() => reply(200, me)))
    const { mod } = await makeRouter()
    await mod.router.push('/people')
    expect(mod.router.currentRoute.value.name).toBe('home')
  })
})
