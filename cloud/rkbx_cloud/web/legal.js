// Datos del titular y correo de contacto: no van escritos en el HTML (pedido del usuario: que no
// los recojan los robots que solo leen el HTML). Cada <span data-x> lleva su texto en base64 al revés.
document.querySelectorAll("[data-x]").forEach((el) => {
  const b = el.dataset.x.slice(1).split("").reverse().join("");
  el.innerHTML = new TextDecoder().decode(Uint8Array.from(atob(b), (c) => c.charCodeAt(0)));
});
