// static/script.js (replaced)
// Medium timing presets
const ROLL_DELAY = 800; // ms total wait after roll reveal before AI acts
const DIE_STEP = 200;   // ms per die reveal (6*200 = 1200ms)
const LOCK_STEP = 200;  // ms per locked-die animation
const FINAL_DELAY = 1000; // ms before finalizing auto-bank/farkle/all-scoring

let selectedIndices = [];
let currentRoll = [];
let locked = [];
let processingAI = false;

// --- helpers to interact with server ---
async function fetchState() {
  const res = await fetch('/state');
  return res.json();
}

async function postJson(url, body = {}) {
  const res = await fetch(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)
  });
  return res.json();
}

// --- rendering helpers ---
function renderPlayers(data) {
  const node = document.getElementById('players');
  node.innerHTML = '';
  data.players.forEach((p, i) => {
    const div = document.createElement('div');
    div.className = 'player';
    div.innerHTML = `<strong>${p.name}</strong> (${p.type}) — ${p.score} pts ${i===data.current_index ? ' ← turn' : ''}`;
    node.appendChild(div);
  });
  document.getElementById('turn-banner').innerText = `Current: ${data.current_player} (roll #${data.roll_num}) — turn_score: ${data.turn_score || 0}`;
}

function makeDieElem(value, idx, clickable = true) {
  const d = document.createElement('div');
  d.className = 'die';
  d.dataset.idx = idx;
  // show placeholder initially; actual value will be animated in
  d.innerText = value == null ? '' : String(value);
  if (clickable) {
    d.addEventListener('click', (ev) => {
      if (processingAI) return;
      const el = ev.currentTarget;
      const i = Number(el.dataset.idx);
      // toggle selection with respect to the current displayed roll indexes
      if (el.classList.contains('selected')) {
        el.classList.remove('selected');
        selectedIndices = selectedIndices.filter(x => x !== i);
      } else {
        el.classList.add('selected');
        selectedIndices.push(i);
      }
    });
  }
  return d;
}

function renderLocked(arr) {
  locked = arr || [];
  const area = document.getElementById('locked-area');
  area.innerHTML = '';
  locked.forEach((v) => {
    const d = makeDieElem(v, -1, false);
    d.classList.add('locked');
    d.innerText = v;
    area.appendChild(d);
  });
}

function showMessage(txt) {
  document.getElementById('message').innerText = txt || '';
}

function disableHumanControls(disabled) {
  document.getElementById('roll-btn').disabled = disabled;
  document.getElementById('lock-btn').disabled = disabled;
  document.getElementById('bank-btn').disabled = disabled;
}

// small promise delay
function delay(ms) { return new Promise(res => setTimeout(res, ms)); }

// --- new animated roll display ---
// Creates placeholders and reveals dice one by one
async function animateRollDisplay(values) {
  const area = document.getElementById('roll-area');
  area.innerHTML = '';
  currentRoll = values || [];
  selectedIndices = [];

  // create placeholder dice (empty)
  for (let i = 0; i < currentRoll.length; i++) {
    const d = makeDieElem(null, i, true);
    d.innerText = ''; // hide initially
    area.appendChild(d);
  }

  const diceElems = Array.from(area.children);
  for (let i = 0; i < currentRoll.length; i++) {
    const val = currentRoll[i];
    const el = diceElems[i];
    el.classList.add('rolling');
    // reveal the die value after a small step
    await delay(DIE_STEP);
    el.innerText = String(val);
    el.classList.remove('rolling');
  }
}

// // highlight scoring dice (optional visual) — adds a pulse class briefly
// async function highlightScoringDice(indices = []) {
//   const area = document.getElementById('roll-area');
//   if (!area) return;
//   const children = Array.from(area.children);
//   for (const i of indices) {
//     const el = children[i];
//     if (el) {
//       el.classList.add('selected'); // reuse selected style as highlight
//     }
//   }
//   await delay(500);
//   // remove highlight if not actually selected by user
//   for (const i of indices) {
//     const el = children[i];
//     if (el) el.classList.remove('selected');
//   }
// }

// programmatically mark certain dice as selected (used for AI locking animation)
async function animateSelectDiceByValue(valuesToSelect = []) {
  const area = document.getElementById('roll-area');
  const children = Array.from(area.children);
  let remaining = valuesToSelect.slice();
  for (const child of children) {
    const val = Number(child.innerText);
    const idx = remaining.indexOf(val);
    if (idx !== -1) {
      child.classList.add('selected');
      remaining.splice(idx, 1);
      await delay(LOCK_STEP);
    }
  }
}

// --- state refresh ---
async function refresh() {
  const st = await fetchState();
  if (!st.ok) { showMessage(st.error || 'No game'); return; }
  renderPlayers(st);
  renderLocked(st.locked || []);
  if (st.last_roll && st.last_roll.length > 0) {
    // we show static last_roll (no animation) on refresh — animations happen when roll is executed
    // but to preserve UI, render values immediately
    const area = document.getElementById('roll-area');
    area.innerHTML = '';
    st.last_roll.forEach((v, idx) => {
      const d = makeDieElem(v, idx, true);
      d.innerText = v;
      area.appendChild(d);
    });
    currentRoll = st.last_roll.slice();
  } else {
    document.getElementById('roll-area').innerHTML = '';
    currentRoll = [];
  }
  showMessage(st.message || '');
  document.getElementById('ack-btn').style.display = 'none';

  const curr = st.players[st.current_index];
  const aiTurn = (curr.type === 'ai');
  disableHumanControls(aiTurn);

  // Auto-start AI sequence if server says so and not already processing
  if (st.auto_ai && !processingAI && aiTurn) {
    runAISequence();
  }
}

// --- event handlers for human controls ---
document.getElementById('roll-btn').addEventListener('click', async () => {
  disableHumanControls(true);
  const j = await postJson('/roll', {});
  disableHumanControls(false);
  if (!j.ok) { showMessage(j.error || 'Error'); return; }

  // animate dice reveal
  if (j.roll) {
    await animateRollDisplay(j.roll);
  }

  // handle special outcomes
  if (j.farkle) {
    showMessage(j.message || 'Farkle! Showing roll before advancing.');
    document.getElementById('ack-btn').style.display = 'inline-block';
    // let user ack; we don't auto-ack here (user may want time)
    return;
  }

  if (j.all_scoring) {
    showMessage(j.message || `All dice scored +${j.added}`);
    // highlight briefly
    await delay(FINAL_DELAY);
    await refresh();
    return;
  }

  if (j.banked) {
    showMessage(j.message || 'Auto-banking on roll 3...');
    await delay(FINAL_DELAY*1.5);
    await refresh();
    return;
  }

  if (j.ai_lock !== undefined) {
    // server returned an ai_lock in a human-triggered roll (rare), animate the lock
    processingAI = true;
    disableHumanControls(true);
    showMessage(j.message || 'AI locking...');
    await delay(ROLL_DELAY);
    await animateSelectDiceByValue(j.ai_lock || []);
    await delay(LOCK_STEP);
    await refresh();
    processingAI = false;
    disableHumanControls(false);
    return;
  }

  // human roll -> show valid locks if returned
  if (j.valid) {
    document.getElementById('valid-list').innerText = 'Valid lock multisets: ' + JSON.stringify(j.valid);
    showMessage(j.message || 'Select dice to lock.');
  } else {
    document.getElementById('valid-list').innerText = '';
    showMessage(j.message || '');
  }
});

document.getElementById('lock-btn').addEventListener('click', async () => {
  if (currentRoll.length === 0) { showMessage('No dice to lock. Click Roll.'); return; }
  if (selectedIndices.length === 0) { showMessage('Select dice to lock'); return; }
  const chosen = selectedIndices.map(i => currentRoll[i]);
  disableHumanControls(true);
  const j = await postJson('/lock', {chosen});
  disableHumanControls(false);
  if (!j.ok) {
    showMessage(j.error || 'Invalid lock');
    if (j.valid) document.getElementById('valid-list').innerText = 'Valid: ' + JSON.stringify(j.valid);
    return;
  }
  if (j.hot_dice) {
    showMessage(j.message || `Hot dice +${j.added} to turn_score`);
    await delay(FINAL_DELAY);
    await refresh();
    return;
  }
  await refresh();
});

document.getElementById('bank-btn').addEventListener('click', async () => {
  disableHumanControls(true);
  const j = await postJson('/bank', {});
  disableHumanControls(false);
  if (!j.ok) { showMessage(j.error || 'error'); return; }
  showMessage(j.message || `Banked ${j.bank_score}`);
  await delay(FINAL_DELAY);
  await refresh();
});

document.getElementById('ack-btn').addEventListener('click', async () => {
  const j = await postJson('/ack', {});
  if (!j.ok) { showMessage(j.error || 'error'); return; }
  await delay(FINAL_DELAY/2);
  await refresh();
});

// --- AI auto-run loop ---
// Calls /roll, animates roll, waits, animates lock, waits, repeats until turn ends.
async function runAISequence() {
  processingAI = true;
  disableHumanControls(true);
  try {
    while (true) {
      const j = await postJson('/roll', {});
      if (!j.ok) { showMessage(j.error || 'AI error'); break; }

      // animate roll reveal
      if (j.roll) {console.log("hie")  ;await animateRollDisplay(j.roll)};
      showMessage(j.message || '');

      // give user time to observe the roll
      await delay(ROLL_DELAY);

      // handle events
      if (j.farkle) {
        // show farkle, then finalize via /ack (server keeps turn_score as per custom rule)
        showMessage(j.message || 'Farkle! Finalizing saved turn_score...');
        await delay(FINAL_DELAY);
        await postJson('/ack', {});
        await refresh();
        break;
      }

      if (j.all_scoring) {
        showMessage(j.message || `All dice scored +${j.added}`);
        // highlight all dice briefly (they are already revealed)
        await delay(FINAL_DELAY*1.5);
        await refresh();
        // continue if server set auto_ai true (it will usually)
        const st = await fetchState();
        if (!st.auto_ai) break;
        else continue;
      }

      if (j.banked) {
        showMessage(j.message || 'Auto-banking on roll 3...');
        await delay(FINAL_DELAY*1.5);
        await refresh();
        break;
      }

      if (j.ai_lock !== undefined) {
        // animate AI locking the suggested dice
        const toLock = j.ai_lock || [];
        if (toLock.length > 0) {
          // small pause before lock so user sees roll
          await delay(LOCK_STEP);
          await animateSelectDiceByValue(toLock);
          showMessage(j.message || `AI locked ${JSON.stringify(toLock)}`);
          await delay(LOCK_STEP);
        }

        // refresh state (locked area etc)
        await refresh();

        // if server signalled auto_ai true, continue looping (AI will roll again automatically)
        const st2 = await fetchState();
        if (!st2.auto_ai) break;
        else {
          // brief pause before the next /roll request to make flow readable
          await delay(ROLL_DELAY );
          continue;
        }
      }

      // fallback: refresh and break
      await delay(FINAL_DELAY/2);
      await refresh();
      break;
    }
  } catch (e) {
    console.error("AI loop error", e);
    showMessage("AI error: " + (e && e.message));
  } finally {
    processingAI = false;
    disableHumanControls(false);
  }
}

// initial load
refresh();
