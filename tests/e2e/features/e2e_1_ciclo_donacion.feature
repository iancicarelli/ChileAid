# language: es
Característica: E2E-1 Ciclo completo de donación
  Recorre CU-16 → CU-17 → CU-10/CU-11 → CU-04 → CU-05 (TC-CU05-01) → CU-06 →
  CU-07 (TC-CU07-01) → CU-08 → CU-06: un donante nuevo dona por el navegador y
  la organización cierra el ciclo confirmando la recepción.

  Escenario: Un donante nuevo dona y la organización confirma la recepción
    Dado que la plataforma está desplegada con los datos de ejemplo
    Cuando el visitante se registra como donante desde el navegador
    Y ubica los centros de acopio en el mapa
    Y revisa las necesidades del centro con cupo disponible
    Y compromete un aporte de 1 unidad desde el formulario de donación
    Entonces su aporte aparece pendiente en el seguimiento
    Cuando la organización confirma la recepción del aporte
    Entonces el stock del centro incorpora el insumo recibido
    Y el donante ve su aporte en estado recibido
