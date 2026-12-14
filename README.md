# BrisaERP

ERP de código abierto para llevar clientes, inventario y ventas en pesos chilenos (CLP). Cada venta registra el importe y descuenta las unidades en una sola transacción de SQLite. Si falta stock, se rechaza la venta completa.

![Panel de BrisaERP con una venta de ejemplo y el inventario actualizado](docs/panel.png)

## Iniciar

Necesitas Python 3.11 o posterior con SQLite y un navegador moderno. No hace falta instalar paquetes adicionales.

```sh
git clone https://github.com/Sebastian-p-c/BrisaERP.git
cd BrisaERP
python3 server.py
```

Abre [BrisaERP en tu equipo](http://127.0.0.1:8765/). Para detener el servidor, pulsa Ctrl+C.

## Prueba una venta

1. Registra a **Cliente de prueba**.
2. Crea el producto **Cuaderno** con precio de $2.500 y 10 unidades.
3. Vende 3 unidades al cliente.
4. Comprueba que el historial muestre $7.500 y que queden 7 unidades. Intenta vender otras 8 y comprueba que el saldo se conserve.

La base local `brisa.db` se crea al iniciar. Para respaldarla, detén el servidor y copia el archivo a un lugar privado. Git excluye la base de datos.

## Alcance

Esta primera versión es para un usuario en un equipo de confianza. Cada venta incluye un producto. El servidor escucha en la interfaz local y carece de gestión de usuarios. Evita exponerlo a internet. El registro de ventas es interno y no emite documentos tributarios.

## Desarrollo

- `server.py` sirve la interfaz y la API JSON y gestiona SQLite.
- `index.html`, `style.css` y `app.js` forman la interfaz sin paso de compilación.
- `test_server.py` contiene las pruebas. Ejecútalas con `python3 -m unittest -v`.

¿Quieres contribuir? Consulta la [guía de contribución](CONTRIBUTING.md). Las próximas mejoras propuestas son la búsqueda de productos, las alertas de stock bajo y la exportación del historial.

## Licencia

[MIT](LICENSE) © 2026 Sebastian-p-c.
