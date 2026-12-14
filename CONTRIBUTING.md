# Contribuir a BrisaERP

Puedes empezar con un cambio pequeño, como agregar un filtro por nombre al inventario. Antes de programar, revisa las [tareas abiertas](https://github.com/Sebastian-p-c/BrisaERP/issues) para evitar duplicar trabajo.

1. Crea un fork y una rama para tu cambio.
2. Sigue las instrucciones del [README](README.md) para iniciar la aplicación con datos ficticios.
3. Si cambias reglas de negocio, incluye una prueba de regresión. Mantén precios y cantidades como enteros y evita saldos de stock negativos.
4. Ejecuta `python3 -m unittest -v`. Si cambias la interfaz, comprueba que se pueda usar con teclado y en una pantalla pequeña.
5. Abre un pull request con el problema, el cambio y los pasos para verificarlo. Usa únicamente datos ficticios en ejemplos y capturas.

Mantén fuera del repositorio los respaldos, credenciales y datos de clientes.
