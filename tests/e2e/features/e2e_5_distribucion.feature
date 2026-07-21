# language: es
Característica: E2E-5 Ciclo de distribución
  Recorre CU-05 → CU-07 → CU-08 (TC-CU08-01/03) → CU-15: lo recibido entra al
  inventario, la organización lo despacha por completo y el stock queda en
  cero, rechazando cualquier despacho adicional.

  Escenario: La organización distribuye lo recibido y el stock se rebaja hasta cero
    Dado que la plataforma está desplegada con los datos de ejemplo
    Y existe una donación recibida en el centro
    Cuando la organización inicia sesión desde el navegador
    Entonces el inventario muestra el stock disponible del insumo
    Cuando la organización registra un despacho por todo el stock disponible del insumo
    Entonces el stock disponible del insumo queda en cero
    Y un despacho adicional de 1 unidad es rechazado por stock insuficiente
