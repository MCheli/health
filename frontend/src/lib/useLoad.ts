import { ref, type Ref } from 'vue'

/** Load a page's data once (and again on retry): data, error message, loading flag. */
export function useLoad<T>(fetcher: () => Promise<T>) {
  const data = ref<T | null>(null) as Ref<T | null>
  const error = ref('')
  const loading = ref(false)
  async function load() {
    loading.value = true
    error.value = ''
    try {
      data.value = await fetcher()
    } catch (e) {
      error.value = (e as Error).message || 'Unknown error'
    } finally {
      loading.value = false
    }
  }
  return { data, error, loading, load }
}
