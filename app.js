'use strict';

const $ = selector => document.querySelector(selector);
const dialog = $('dialog');
const sale = $('#sales');
const actions = document.querySelectorAll('[data-open]');
const currency = new Intl.NumberFormat('es-CL', {style: 'currency', currency: 'CLP'});
const money = amount => currency.format(amount);
let products = [];
let saving = false;
const pendingKey = 'brisa.pendingSale';
const resume = $('#resume');
resume.hidden = !sessionStorage.getItem(pendingKey);

// La clave y los campos originales sobreviven una recarga en esta pestaña.
async function submitSale(operation) {
  sessionStorage.setItem(pendingKey, JSON.stringify(operation));
  resume.disabled = true;
  let message = 'Venta sin confirmar. Reintenta la misma operación con el botón de venta pendiente.';
  try {
    const response = await fetch('/api/sales', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Idempotency-Key': operation.key},
      body: JSON.stringify(operation.body)
    });
    if (response.status === 201 || [400, 404, 409].includes(response.status)) {
      message = response.ok ? 'Venta confirmada.' : (await response.json()).error;
      sessionStorage.removeItem(pendingKey);
    }
  } catch {
    // Una respuesta perdida no implica que se haya cancelado la venta.
  }
  resume.hidden = !sessionStorage.getItem(pendingKey);
  sale.reset();
  dialog.close();
  await refresh(message);
  resume.disabled = false;
}

resume.onclick = () => submitSale(JSON.parse(sessionStorage.getItem(pendingKey)));

function rows(selector, data, empty) {
  const body = $(selector);
  body.replaceChildren();
  if (!data.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = body.previousElementSibling.rows[0].cells.length;
    cell.textContent = empty;
    cell.className = 'empty';
  }
  for (const values of data) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value;
  }
}

function render(state) {
  const { customers, sales } = state;
  products = state.products;
  $('#revenue').textContent = money(sales.reduce((sum, s) => sum + BigInt(s.total), 0n));
  $('#count').textContent = sales.length === 1 ? '1 venta' : sales.length + ' ventas';
  $('#units').textContent = products.reduce((sum, p) => sum + p.stock, 0);
  $('#people').textContent = customers.length;
  rows('#history', [...sales].sort((a, b) => b.id - a.id).map(s => [
    new Date(s.created_at).toLocaleString('es-CL', { dateStyle: 'short', timeStyle: 'short' }),
    s.customer + " · #" + s.customer_id, s.product + " · #" + s.product_id, s.quantity, money(s.total)
  ]), 'Para vender, registra un cliente y un producto con stock.');
  rows('#products-list', products.map(p => [p.name + " · #" + p.id, money(p.price), p.stock]), 'Aún no hay productos.');
  rows('#customers-list', customers.map(c => [c.name, c.id]), 'Aún no hay clientes.');
  sale.elements.customer_id.replaceChildren(...customers.map(c => new Option(c.name + ' · #' + c.id, c.id)));
  sale.elements.product_id.replaceChildren(...products.filter(p => p.stock > 0)
    .map(p => new Option(p.name + ' · ' + money(p.price) + ' · #' + p.id, p.id)));
}

function preview() {
  const item = products.find(p => p.id === Number(sale.elements.product_id.value));
  if (!item) return;
  const quantity = sale.elements.quantity;
  quantity.max = item.stock;
  $('output').textContent = 'Stock: ' + item.stock + ' · Total: ' +
    (quantity.validity.valid ? money(item.price * quantity.valueAsNumber) : '—');
}

async function refresh(message = '') {
  $('#retry').hidden = true;
  $('#refresh').disabled = true;
  actions.forEach(button => button.disabled = true);
  $('#status').textContent = 'Actualizando…';
  try {
    const response = await fetch('/api/state', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    render(await response.json());
    $('#status').textContent = message;
    actions.forEach(button => button.disabled = false);
    $('[data-open="sales"]').disabled = !resume.hidden || !sale.elements.customer_id.length || !sale.elements.product_id.length;
  } catch {
    $('#status').textContent = message + ' No se pudieron actualizar los datos. Revisa el servidor local.';
    $('#retry').hidden = false;
  } finally {
    $('#refresh').disabled = false;
  }
}

for (const button of actions) {
  button.onclick = () => {
    const form = document.getElementById(button.dataset.open);
    for (const current of document.forms) current.hidden = current !== form;
    $('#title').textContent = form.getAttribute('aria-label');
    $('#error').textContent = '';
    if (form === sale) preview();
    dialog.showModal();
    form.elements[0].focus();
  };
}

for (const form of document.forms) {
  form.onsubmit = async event => {
    event.preventDefault();
    if (saving) return;
    const body = Object.fromEntries(new FormData(form));
    for (const key in body) body[key] = key === 'name' ? body[key].trim() : Number(body[key]);
    saving = true;
    $('#error').textContent = '';
    for (const control of dialog.querySelectorAll('input, select, button')) control.disabled = true;
    try {
      if (form === sale) {
        await submitSale({key: crypto.randomUUID(), body});
        return;
      }
      const response = await fetch('/api/' + form.id, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
      });
      if (!response.ok) {
        $('#error').textContent = (await response.json()).error || 'No se pudo guardar.';
        return;
      }
      form.reset();
      dialog.close();
      await refresh('Registro guardado.');
    } catch {
      $('#error').textContent = 'No se pudo confirmar el registro. Cierra y actualiza antes de volver a intentarlo.';
    } finally {
      saving = false;
      for (const control of dialog.querySelectorAll('input, select, button')) control.disabled = false;
    }
  };
}

sale.oninput = preview;
dialog.oncancel = event => { if (saving) event.preventDefault(); };
$('#close').onclick = () => dialog.close();
$('#refresh').onclick = $('#retry').onclick = () => refresh();
refresh();
