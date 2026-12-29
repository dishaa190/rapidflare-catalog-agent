const sidebar = document.querySelector('#history')
const notice = document.querySelector('#notice')
const storageKey = 'rapidflare.chats.v1'
let chats = []
let current = null
let pending

try {
  chats = JSON.parse(localStorage.getItem(storageKey) || '[]')
} catch {
  notice.textContent = 'Saved chats are unavailable in this browser.'
}

function updateHistory() {
  sidebar.replaceChildren()
  if (!chats.length) {
    const empty = document.createElement('p')
    empty.textContent = 'Your chats will appear here on this browser.'
    sidebar.append(empty)
  }
  for (const chat of chats) {
    const row = document.createElement('div')
    row.className = chat === current ? 'row selected' : 'row'
    const open = document.createElement('button')
    open.title = open.textContent = chat.turns[0].question
    open.onclick = () => selectChat(chat)
    const remove = document.createElement('button')
    remove.textContent = '×'
    remove.setAttribute('aria-label', 'Delete chat ' + open.title)
    remove.onclick = () => {
      if (!confirm('Delete this conversation from this browser?')) return
      chats = chats.filter(c => c !== chat)
      if (current === chat) selectChat(null)
      saveHistory()
    }
    row.append(open, remove)
    sidebar.append(row)
  }
}

function saveHistory() {
  updateHistory()
  try {
    localStorage.setItem(storageKey, JSON.stringify(chats))
  } catch {
    notice.textContent = 'Could not save this conversation in the browser.'
  }
}

function selectChat(chat) {
  pending?.abort()
  pending = null
  send.disabled = false
  current = chat
  document.body.classList.remove('open')
  document.body.classList.toggle('active', Boolean(chat))
  thread.replaceChildren()
  input.value = ''
  input.placeholder = chat ? 'Ask a follow-up…' : 'Ask about a product or describe your requirements…'
  for (const turn of chat?.turns || []) {
    message('user', turn.question)
    renderAnswer(message('reply', ''), turn.answer, turn.sources)
  }
  thread.scrollTop = thread.scrollHeight
  updateHistory()
}

function storeTurn(question, result) {
  if (!current) current = {turns: []}
  current.turns.push({question, answer: result.answer, sources: result.sources || []})
  chats = [current, ...chats.filter(c => c !== current)]
  saveHistory()
}

document.querySelector('#reset').onclick = () => selectChat(null)
document.querySelector('#menu').onclick = () => document.body.classList.add('open')
document.querySelector('#shade').onclick = () => document.body.classList.remove('open')
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') document.body.classList.remove('open')
})
updateHistory()
