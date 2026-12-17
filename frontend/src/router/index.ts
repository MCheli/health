import { createRouter, createWebHistory } from 'vue-router'
import { useSession } from '@/stores/session'

// Pages anyone may open, signed in or not.
const PUBLIC = new Set(['login', 'privacy'])

export const routes = [
  { path: '/', name: 'home', component: () => import('@/views/HomeView.vue'), meta: { title: 'Today' } },
  { path: '/physical', name: 'physical', component: () => import('@/views/PhysicalView.vue'), meta: { title: 'Physical' } },
  { path: '/mental', name: 'mental', component: () => import('@/views/MentalView.vue'), meta: { title: 'Mental' } },
  { path: '/check-in', name: 'checkin', component: () => import('@/views/CheckInView.vue'), meta: { owner: true, title: 'Check-in' } },
  { path: '/day/:day?', name: 'day', component: () => import('@/views/DayView.vue'), meta: { title: 'Day by day' } },
  { path: '/how', name: 'how', component: () => import('@/views/MethodView.vue'), meta: { title: 'How it works' } },
  { path: '/people', name: 'people', component: () => import('@/views/PeopleView.vue'), meta: { owner: true, title: 'Sharing' } },
  { path: '/settings', name: 'settings', component: () => import('@/views/SettingsView.vue'), meta: { owner: true, title: 'Settings' } },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { title: 'Sign in' } },
  { path: '/privacy', name: 'privacy', component: () => import('@/views/PrivacyView.vue'), meta: { title: 'Privacy policy' } },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (PUBLIC.has(String(to.name))) return true
  const session = useSession()
  if (!session.loaded) await session.load()
  if (!session.me) return { name: 'login', query: session.denied ? { error: 'not_allowed' } : {} }
  if (to.meta.owner && !session.me.is_owner) return { name: 'home' }
  return true
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · Health` : 'Health'
})

export default router
