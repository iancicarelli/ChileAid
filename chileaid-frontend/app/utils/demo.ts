/**
 * Normaliza el flag `runtimeConfig.public.demoMode`. Nuxt parsea el override
 * `NUXT_PUBLIC_DEMO_MODE=true` a booleano, pero se acepta también el string por
 * si llega sin parsear (p. ej. desde un `.env` con comillas).
 */
export function isDemoEnabled(value: unknown): boolean {
  return value === true || value === 'true'
}
