# language: es
Característica: E2E-4 Cancelación de un aporte
  Recorre CU-05 (TC-CU05-03: el aporte completa la necesidad) → CU-18 → CU-03 →
  CU-06: el donante cancela desde el navegador un aporte pendiente que había
  completado la necesidad, y la necesidad se reabre con su cupo liberado.

  Escenario: El donante cancela un aporte pendiente que había completado la necesidad
    Dado que la plataforma está desplegada con los datos de ejemplo
    Y el donante compromete el cupo restante completo de una necesidad
    Cuando el donante inicia sesión desde el navegador
    Y cancela ese aporte desde el seguimiento en el navegador
    Entonces el aporte aparece cancelado en el navegador
    Y la necesidad vuelve a estar activa con su cupo liberado
