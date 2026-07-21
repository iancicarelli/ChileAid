# language: es
Característica: E2E-2 Ciclo de vida de una organización
  Recorre CU-01 (TC-CU01-01) → CU-02 → CU-17 → CU-03 → CU-14: una organización
  se registra, el administrador la aprueba y la organización publica su primera
  necesidad, verificando su panel y su perfil en el navegador.

  Escenario: Una organización se registra, es aprobada y publica su primera necesidad
    Dado que la plataforma está desplegada con los datos de ejemplo
    Cuando una organización nueva solicita su registro
    Y el administrador aprueba la organización
    Y la organización inicia sesión desde el navegador
    Y la organización registra su centro de acopio
    Y publica una necesidad de 100 unidades del primer insumo del catálogo
    Entonces la necesidad aparece en su lista de necesidades en el navegador
    Y su perfil institucional la muestra como organización activa
