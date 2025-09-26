function $(id){ return document.getElementById(id) }

const api = {
  async chat(sessionId, message){
    const res = await fetch('/chat', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ session_id: sessionId, message })
    });
    if(!res.ok){
      let detail = 'Request failed';
      try { const body = await res.json(); detail = body.detail || body.error || detail; } catch {}
      throw new Error(detail);
    }
    return res.json();
  },
  async reset(sessionId){
    const res = await fetch('/reset', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ session_id: sessionId })
    });
    return res.json();
  }
};

function uid(){
  return 's_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
}

const messagesEl = $('messages');
const inputEl = $('messageInput');
const formEl = $('chatForm');
const sidEl = $('sessionId');
const newSessionBtn = $('newSessionBtn');
const memEl = $('memoryView');
const stateEl = $('stateView');

function addMessage(role, text){
  const div = document.createElement('div');
  div.className = 'msg ' + (role === 'user' ? 'user' : 'bot');
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  bubble.textContent = text;
  div.appendChild(bubble);
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

async function sendMessage(text){
  const sid = sidEl.value || (sidEl.value = uid());
  addMessage('user', text);
  inputEl.value = '';
  try {
    const data = await api.chat(sid, text);
    addMessage('bot', data.reply);
    memEl.textContent = JSON.stringify(data.memory, null, 2);
    stateEl.textContent = JSON.stringify(data.dialog_state, null, 2);
  } catch (e) {
    addMessage('bot', 'Error: ' + e.message);
  }
}

formEl.addEventListener('submit', (e)=>{
  e.preventDefault();
  const txt = inputEl.value.trim();
  if(!txt) return;
  sendMessage(txt);
});

newSessionBtn.addEventListener('click', async ()=>{
  sidEl.value = uid();
  messagesEl.innerHTML = '';
  memEl.textContent = '{}';
  stateEl.textContent = '{}';
});

// Initialize session id
sidEl.value = uid();
addMessage('bot', "Hello! I'm SimpleBot. Try: 'my name is Alice', 'book a table', or 'FAQ: what is NLP?'");
