# language: es
Característica: E2E-3 Emergencia de principio a fin
  Recorre CU-19 (TC-CU19-01/03) → CU-20 (TC-CU20-01/03) → CU-10/CU-11 → CU-05:
  el administrador crea una emergencia, la organización vincula su centro, el
  donante la ve y dona, y al cerrarla el vínculo persiste como histórico.

  Escenario: Una emergencia agrupa centros desde su creación hasta su cierre
    Dado que la plataforma está desplegada con los datos de ejemplo
    Cuando el administrador crea una emergencia de prueba
    Y la organización vincula su centro a la emergencia
    Entonces los centros de esa emergencia aparecen filtrados para el donante
    Cuando el donante inicia sesión desde el navegador
    Entonces el detalle del centro muestra la emergencia vinculada
    Cuando el donante compromete un aporte de 1 unidad a ese centro
    Y el administrador cierra la emergencia
    Entonces el centro conserva el vínculo histórico con la emergencia
    Y la organización puede desvincular su centro de la emergencia
