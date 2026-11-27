<script setup lang="ts">
import type { AuthRole } from '~/services/authService'

/**
 * VIEW — Selector de rol del modo demo (versión portafolio). Reemplaza al
 * formulario de login: cada tarjeta abre la app como una cuenta fija del seed.
 * Puramente visual: recibe el rol en curso y el error por props y emite el rol
 * elegido; el acceso lo resuelve el ViewModel.
 */
defineProps<{
  loadingRole: AuthRole | null
  error: string | null
}>()

const emit = defineEmits<{ select: [role: AuthRole] }>()

interface RoleCard {
  role: AuthRole
  title: string
  account: string
  description: string
  highlights: string[]
}

const cards: RoleCard[] = [
  {
    role: 'donor',
    title: 'Donante',
    account: 'Pedro Soto',
    description: 'Encuentra centros que necesitan ayuda y compromete un aporte.',
    highlights: ['Mapa de centros', 'Donar con código de seguimiento', 'Seguimiento de aportes']
  },
  {
    role: 'org',
    title: 'Organización',
    account: 'Bomberos Los Ángeles',
    description: 'Opera un centro de acopio de punta a punta.',
    highlights: ['Necesidades y cobertura', 'Confirmar recepciones (QR)', 'Inventario y despachos']
  },
  {
    role: 'admin',
    title: 'Administrador',
    account: 'Equipo Chile Aid',
    description: 'Supervisa la plataforma completa.',
    highlights: ['Verificar organizaciones', 'Gestionar emergencias', 'Catálogo y métricas']
  }
]
</script>

<template>
  <div class="glass-auth w-full rounded-2xl p-7 sm:p-9">
    <header class="border-b border-navy-800/10 pb-5">
      <p class="font-display text-sm font-bold uppercase tracking-widest text-navy-600">
        Demo interactiva
      </p>
      <h1 class="mt-1 font-display text-3xl font-black uppercase text-navy-800 sm:text-4xl">
        ¿Con quién quieres entrar?
      </h1>
      <p class="mt-2 text-slate-500">
        Elige un rol para recorrer la plataforma sin crear una cuenta. Los datos
        son ficticios y se reinician periódicamente.
      </p>
    </header>

    <ul class="mt-6 grid gap-4 md:grid-cols-3">
      <li v-for="card in cards" :key="card.role">
        <button
          type="button"
          class="group flex h-full w-full flex-col rounded-xl border border-navy-800/10 bg-white/70 p-5
                 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-navy-600/40
                 hover:bg-white hover:shadow-lg hover:shadow-navy-800/10
                 focus:outline-none focus-visible:ring-4 focus-visible:ring-navy-600/20
                 disabled:cursor-wait disabled:opacity-60 disabled:hover:translate-y-0"
          :disabled="loadingRole !== null"
          :aria-busy="loadingRole === card.role"
          @click="emit('select', card.role)"
        >
          <span class="font-display text-2xl font-black uppercase text-navy-800">
            {{ card.title }}
          </span>
          <span class="mt-0.5 text-xs font-semibold uppercase tracking-wide text-slate-400">
            {{ card.account }}
          </span>
          <span class="mt-3 text-sm text-slate-500">{{ card.description }}</span>

          <ul class="mt-4 flex-1 space-y-1.5">
            <li
              v-for="item in card.highlights"
              :key="item"
              class="flex items-start gap-2 text-sm text-navy-900"
            >
              <span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-navy-600" aria-hidden="true" />
              {{ item }}
            </li>
          </ul>

          <span
            class="mt-5 inline-flex items-center gap-1 font-display text-sm font-bold uppercase
                   tracking-widest text-navy-600 group-hover:text-navy-800"
          >
            {{ loadingRole === card.role ? 'Entrando…' : 'Entrar' }}
            <span
              v-if="loadingRole !== card.role"
              class="transition-transform duration-200 group-hover:translate-x-1"
              aria-hidden="true"
            >→</span>
          </span>
        </button>
      </li>
    </ul>

    <p
      v-if="error"
      role="alert"
      class="mt-6 rounded-lg bg-alert/20 px-4 py-3 text-sm font-semibold text-alert-500 ring-1 ring-alert/40"
    >
      {{ error }}
    </p>
  </div>
</template>
