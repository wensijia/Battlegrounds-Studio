import { createRouter, createWebHashHistory } from 'vue-router'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/',
      name: 'dashboard',
      component: () => import('./views/DashboardView.vue'),
      meta: { title: 'Dashboard' },
    },
    {
      path: '/sessions',
      name: 'sessions',
      component: () => import('./views/SessionsView.vue'),
      meta: { title: 'Sessions' },
    },
    {
      path: '/sessions/:id/analysis',
      name: 'session-analysis',
      component: () => import('./views/SessionAnalysisView.vue'),
      meta: { title: 'Analysis' },
    },
    {
      path: '/sessions/:id',
      name: 'session-detail',
      component: () => import('./views/SessionDetailView.vue'),
      meta: { title: 'Session' },
    },
    {
      path: '/recordings',
      name: 'recordings',
      component: () => import('./views/RecordingsView.vue'),
      meta: { title: 'Recordings' },
    },
    {
      path: '/videos',
      name: 'videos',
      component: () => import('./views/VideosView.vue'),
      meta: { title: 'Videos' },
    },
    {
      path: '/templates',
      name: 'templates',
      component: () => import('./views/TemplatesView.vue'),
      meta: { title: 'Templates' },
    },
    {
      path: '/profiles',
      name: 'profiles',
      component: () => import('./views/ProfilesView.vue'),
      meta: { title: 'Profiles' },
    },
    {
      path: '/logs',
      name: 'logs',
      component: () => import('./views/LogsView.vue'),
      meta: { title: 'Logs' },
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('./views/SettingsView.vue'),
      meta: { title: 'Settings' },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('./views/NotFoundView.vue'),
      meta: { title: 'Not found' },
    },
  ],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : 'Studio'
  document.title = `${title} · Battlegrounds Studio`
})
