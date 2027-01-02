import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/components/layout/AppLayout.vue'),
      meta: { requiresAuth: true },
      children: [
        {
          path: '',
          redirect: '/dashboard',
        },
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
        },
        // 简历审查
        {
          path: 'resume',
          name: 'resume',
          component: () => import('@/views/resume/ResumeUploadView.vue'),
        },
        {
          path: 'resume/:reviewId',
          name: 'resume-report',
          component: () => import('@/views/resume/ResumeReportView.vue'),
        },
        // 简历优化（审查 → 优化打分 → HITL 选模板 → 逐字稿/20 问 → 下载）
        {
          path: 'resume-opt',
          name: 'resume-opt',
          component: () => import('@/views/resumeOpt/ResumeOptUploadView.vue'),
        },
        {
          path: 'resume-opt/:optimizeId',
          name: 'resume-opt-task',
          component: () => import('@/views/resumeOpt/ResumeOptTaskView.vue'),
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/dashboard',
    },
  ],
})

router.beforeEach((to, _from, next) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    if (auth.isLoggedIn && to.name === 'login') return next('/dashboard')
    return next()
  }

  if (!auth.isLoggedIn) return next('/login')

  next()
})

export default router
