/* Shown in the main window when the institution's server cannot be reached; goes back by itself every 15 s. */
const params = new URLSearchParams(location.search);
const server = params.get('url') || '';
document.getElementById('url').textContent = server;
document.getElementById('error').textContent = params.get('error') ? `Λεπτομέρειες: ${params.get('error')}` : '';
const retry = () => {
  if (/^https?:\/\//.test(server)) location.href = `${server}/`;
};
document.getElementById('retry').addEventListener('click', retry);
let left = 15;
const tick = () => {
  document.getElementById('countdown').textContent = `Νέα προσπάθεια σε ${left} δευτερόλεπτα…`;
  if (left-- <= 0) retry();
};
tick();
setInterval(tick, 1000);
