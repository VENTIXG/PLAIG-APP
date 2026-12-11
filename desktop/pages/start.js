/* Progress while the local server starts (bridge: window.agStart). Steps come from src/stack.cjs. */
const bridge = window.agStart;
const $ = (id) => document.getElementById(id);
$('version').textContent = `Έκδοση ${bridge.appVersion}`;
const order = [...document.querySelectorAll('#steps li')].map((li) => li.dataset.step);

function mark(step) {
  const at = order.indexOf(step);
  document.querySelectorAll('#steps li').forEach((li, i) => {
    li.classList.toggle('done', i < at || (step === 'ready' && i === at));
    li.classList.toggle('active', i === at && step !== 'ready');
  });
}

mark('database');
bridge.onStep(mark);
bridge.onFailed(({ message }) => {
  document.querySelectorAll('#steps li.active').forEach((li) => li.classList.remove('active'));
  $('title').textContent = 'Κάτι πήγε στραβά';
  $('lead').textContent = '';
  $('failed-message').textContent = message;
  $('failed').hidden = false;
  $('logs').focus();
});
$('logs').addEventListener('click', () => void bridge.openLogs());
$('mode').addEventListener('click', () => void bridge.changeMode());
$('quit').addEventListener('click', () => void bridge.quit());
