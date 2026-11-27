<script setup lang="ts">
/**
 * PÁGINA — Solo orquesta. Toma el ViewModel de login y reparte su estado y
 * acciones al formulario vía props/eventos. Sin lógica de negocio ni datos.
 */
import { useLoginViewModel } from '~/composables/useLoginViewModel'
import LoginForm from '~/components/auth/LoginForm.vue'
import DemoRolePicker from '~/components/auth/DemoRolePicker.vue'

const {
  email,
  password,
  isLoading,
  error,
  isFormValid,
  onSubmit,
  onDonorAccess,
  onOrgAccess,
  isDemoMode,
  demoLoadingRole,
  onDemoAccess
} = useLoginViewModel()

// Aviso al volver del registro de organización (CU-01): la solicitud queda
// pendiente de verificación. La navegación la decide el ViewModel del registro.
const route = useRoute()
const registeredOrg = computed(() => route.query.registered === 'org')
</script>

<template>
  <main
    class="relative flex min-h-screen items-center justify-center overflow-hidden
           bg-[#f0f4ff] px-4 py-16"
  >
    <!-- Resplandor de fondo sutil -->
    <div
      class="pointer-events-none absolute -left-40 top-1/4 h-96 w-96 rounded-full bg-navy-800/8 blur-3xl"
      aria-hidden="true"
    />
    <div
      class="pointer-events-none absolute -right-32 bottom-0 h-96 w-96 rounded-full bg-alert/8 blur-3xl"
      aria-hidden="true"
    />

    <div
      class="relative flex w-full flex-col items-center"
      :class="isDemoMode ? 'max-w-4xl' : 'max-w-md'"
    >
      <!-- Badge superior estilo HeroSection -->
      <NuxtLink
        to="/"
        class="alert-pulse mb-8 inline-flex items-center gap-2 rounded-full bg-alert px-4 py-1.5
               font-display text-sm font-bold uppercase tracking-widest text-white"
      >
        <span class="h-2 w-2 rounded-full bg-white" />
        Chile Aid
      </NuxtLink>

      <!-- Aviso: solicitud de organización recibida (pendiente de verificación) -->
      <div
        v-if="registeredOrg"
        role="status"
        class="glass-auth mb-6 w-full max-w-md rounded-xl border-l-4 border-navy-600 px-4 py-3 text-navy-800"
      >
        <span class="font-semibold">✓ Solicitud recibida</span> — Tu organización
        quedará activa una vez que el equipo de Chile Aid verifique la
        documentación enviada.
      </div>

      <DemoRolePicker
        v-if="isDemoMode"
        :loading-role="demoLoadingRole"
        :error="error"
        @select="onDemoAccess"
      />

      <LoginForm
        v-else
        v-model:email="email"
        v-model:password="password"
        :is-loading="isLoading"
        :error="error"
        :is-form-valid="isFormValid"
        @submit="onSubmit"
        @donor-access="onDonorAccess"
        @org-access="onOrgAccess"
      />
    </div>
  </main>
</template>
