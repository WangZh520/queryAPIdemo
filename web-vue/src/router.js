import { createRouter, createWebHistory } from 'vue-router'
import ConsoleView from './views/ConsoleView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'console', component: ConsoleView, meta: { title: '情报检索台 · queryAPIdemo' } },
    {
      path: '/flow',
      name: 'flow',
      component: () => import('./views/FlowView.vue'),
      meta: { title: '代码流程全景 · queryAPIdemo' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from, saved) {
    if (saved) return saved
    if (to.hash) return { el: to.hash, top: 130 }
    return { top: 0 }
  },
})

router.afterEach((to) => {
  if (to.meta?.title) document.title = to.meta.title
})

export default router
