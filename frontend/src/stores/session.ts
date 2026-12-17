import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ApiError, setOwner } from '@/api'
import type { Access, Me } from '@/types'

const OWNER_KEY = 'health.owner'

export const useSession = defineStore('session', () => {
  const me = ref<Me | null>(null)
  const loaded = ref(false)
  const denied = ref(false)
  const ownerId = ref<string | null>(localStorage.getItem(OWNER_KEY))

  const access = computed<Access | null>(() => {
    const list = me.value?.access ?? []
    return list.find((a) => a.owner_id === ownerId.value) ?? list[0] ?? null
  })
  const isOwnerView = computed(() => !!access.value?.is_self)

  async function load() {
    try {
      me.value = await api<Me>('/api/auth/me', { owner: false })
      denied.value = false
    } catch (e) {
      me.value = null
      denied.value = e instanceof ApiError && e.status === 403
    }
    if (access.value) choose(access.value.owner_id)
    loaded.value = true
  }

  function choose(id: string) {
    ownerId.value = id
    localStorage.setItem(OWNER_KEY, id)
    setOwner(id)
  }

  async function logout() {
    await api('/api/auth/logout', { method: 'POST', owner: false })
    me.value = null
    localStorage.removeItem(OWNER_KEY)
  }

  return { me, loaded, denied, access, isOwnerView, ownerId, load, choose, logout }
})
