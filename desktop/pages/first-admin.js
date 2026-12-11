/* First start in one-PC mode: the institution and its administrator (bridge: window.agStart.createAdmin). */
const bridge = window.agStart;
const $ = (id) => document.getElementById(id);
const msg = $('msg');

function show(text, tone) {
  msg.textContent = text;
  msg.className = `msg ${tone || ''}`;
}

$('institution').focus();
$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = {
    institution: $('institution').value.trim(),
    name: $('name').value.trim(),
    email: $('email').value.trim(),
    password: $('password').value,
  };
  if (!form.institution || !form.name || !form.email || !form.password) return show('Συμπληρώστε όλα τα πεδία.', 'bad');
  if (!$('email').checkValidity()) return show('Το e-mail δεν είναι έγκυρο.', 'bad');
  if (form.password.length < 12) return show('Ο κωδικός πρέπει να έχει τουλάχιστον 12 χαρακτήρες.', 'bad');
  if (form.password !== $('password2').value) return show('Οι δύο κωδικοί δεν είναι ίδιοι.', 'bad');
  $('submit').disabled = true;
  show('Δημιουργία λογαριασμού…');
  try {
    const r = await bridge.createAdmin(form);
    if (r.ok) show('Έτοιμο. Ανοίγει η σελίδα σύνδεσης…', 'ok');
    else {
      show(r.error, 'bad');
      $('submit').disabled = false;
    }
  } catch (e) {
    show(String(e.message || e), 'bad');
    $('submit').disabled = false;
  }
});
