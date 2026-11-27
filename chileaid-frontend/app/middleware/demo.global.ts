import { isDemoEnabled } from '~/utils/demo'

/**
 * Middleware global del modo demo (versión portafolio): no hay registro de
 * cuentas, así que `/register/*` lleva al selector de rol de `/login`. El
 * backend igual responde 403 a los registros en demo; esto evita mostrar
 * formularios que no van a funcionar. Fuera del modo demo no hace nada.
 */
export default defineNuxtRouteMiddleware((to) => {
  if (!isDemoEnabled(useRuntimeConfig().public.demoMode)) return
  if (to.path.startsWith('/register')) return navigateTo('/login')
})
