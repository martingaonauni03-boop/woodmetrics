const deleteForms = document.querySelectorAll('form[data-confirm]');
for (const form of deleteForms) {
  form.addEventListener('submit', function (event) {
    const confirmed = window.confirm(form.dataset.confirm);
    if (!confirmed) {
      event.preventDefault();
    }
  });
}

const category = document.getElementById('category_id');
const type = document.getElementById('type_id');

if (category && type) {
  const options = [];
  for (let index = 1; index < type.options.length; index++) {
    options.push(type.options[index].cloneNode(true));
  }

  function filterTypes() {
    const selected = type.value;
    type.replaceChildren(new Option('Selecciona un tipo de tablero', ''));

    let selectedIsAvailable = selected === '';
    for (const option of options) {
      if (option.dataset.category === category.value) {
        type.add(option.cloneNode(true));
        if (option.value === selected) {
          selectedIsAvailable = true;
        }
      }
    }

    if (selectedIsAvailable) {
      type.value = selected;
    } else {
      type.value = '';
    }
    type.disabled = !category.value;
  }

  category.addEventListener('change', filterTypes);
  filterTypes();
}

const search = document.getElementById('table-search');
if (search) {
  search.addEventListener('input', function () {
    const query = search.value.toLocaleLowerCase();
    const rows = document.querySelectorAll('#records-table tbody tr');
    let visible = 0;

    for (const row of rows) {
      const text = row.textContent.toLocaleLowerCase();
      row.hidden = !text.includes(query);
      if (!row.hidden) {
        visible++;
      }
    }

    document.getElementById('no-matches').hidden = visible > 0;
  });
}

const order = document.getElementById('order_id');
const product = document.getElementById('product_id');
if (order && product) {
  const products = Array.from(product.options).slice(1).map(option => option.cloneNode(true));
  function filterProducts() {
    const selected = product.value;
    product.replaceChildren(new Option('Selecciona un producto del pedido', ''));
    for (const option of products) {
      if (option.dataset.order === order.value) product.add(option.cloneNode(true));
    }
    product.value = selected;
    product.disabled = !order.value;
  }
  order.addEventListener('change', filterProducts);
  filterProducts();
}
