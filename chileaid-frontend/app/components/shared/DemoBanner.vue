<script setup lang="ts">
import { isDemoEnabled } from '~/utils/demo'

/**
 * VIEW — Franja "Modo demo" de las áreas autenticadas (versión portafolio).
 *
 * Mismo criterio que `LogoutButton`: pieza autónoma compartida por los layouts
 * que solo toca infraestructura de sesión (`useAuth`) y el flag de runtime, sin
 * services ni DTOs. Fuera del modo demo no renderiza nada. "Cambiar rol" cierra
 * la sesión, lo que vuelve a `/login`, donde está el selector de rol.
 */
const demoMode = isDemoEnabled(useRuntimeConfig().public.demoMode)
const { role, logout } = useAuth()

const ROLE_LABEL = { donor: 'Donante', org: 'Organización', admin: 'Administrador' } as const
</script>

<template>
  <div
    v-if="demoMode"
    class="border-b border-navy-800/10 bg-navy-800 text-white"
  >
    <div
      class="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2 text-sm"
    >
      <p>
        <span class="font-display font-bold uppercase tracking-widest">Modo demo</span>
        <span class="text-white/80">
          · Viendo como <strong class="text-white">{{ role ? ROLE_LABEL[role] : '—' }}</strong>.
          Datos ficticios que se reinician periódicamente.
        </span>
      </p>
      <button
        type="button"
        class="font-display font-bold uppercase tracking-widest underline-offset-4 hover:underline
               focus:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
        @click="logout()"
      >
        Cambiar rol →
      </button>
    </div>
  </div>
</template>
