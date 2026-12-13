// A native modal keeps keyboard focus within the receipt viewer.
function openLightbox(src) {
  const dialog = document.createElement('dialog');
  dialog.className = 'lightbox-content';
  dialog.setAttribute('aria-label', 'Receipt preview');

  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'lightbox-close';
  close.setAttribute('aria-label', 'Close receipt preview');
  close.textContent = '\u00d7';
  close.addEventListener('click', () => dialog.close());

  const receipt = document.createElement('img');
  receipt.src = src;
  receipt.alt = 'Receipt';
  dialog.append(close, receipt);
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  document.body.append(dialog);
  dialog.showModal();
}
