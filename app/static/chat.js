const form = document.querySelector('form')
const input = form.querySelector('textarea')
const send = document.querySelector('#send')
const thread = document.querySelector('#thread')
const examples = document.querySelector('#examples')
const topics = ['Compare', 'Filter', 'Recommend', 'Compatibility', 'Performance', 'Connectivity', 'Memory', 'Lifecycle', 'Upgrade']
const questions = [
  'How do the Jetson AGX Orin 32GB and 64GB compare?',
  'Which Jetson modules have at least 16 GB of memory and top out at 40 W?',
  'Which fanless system would you recommend for a railway project?',
  'Does the IGX T5000 support a discrete GPU?',
  'What changes in Super mode on the Jetson Orin NX 16GB?',
  'Which systems have at least two PoE ports?',
  'What is the memory bandwidth of the Jetson Nano?',
  'Which products are listed as end of life?',
  'Can I use an Orin NX module with the Orin Nano Super Developer Kit?'
]
let offset = 0

function showIdeas() {
  examples.replaceChildren()
  for (const question of questions.slice(offset, offset + 3)) {
    const button = document.createElement('button')
    const label = document.createElement('i')
    label.textContent = topics[questions.indexOf(question)]
    button.append(label, question)
    button.onclick = () => {
      input.value = question
      input.focus()
    }
    examples.append(button)
  }
  offset = (offset + 3) % questions.length
}
showIdeas()
document.querySelector('#shuffle').onclick = showIdeas


function message(type, text) {
  const item = document.createElement('article')
  item.className = type
  item.textContent = text
  thread.append(item)
  thread.scrollTop = thread.scrollHeight
  return item
}

input.onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    form.requestSubmit()
  }
}

form.onsubmit = async event => {
  event.preventDefault()
  const question = input.value.trim()
  if (!question || send.disabled) return
  document.body.classList.add('active')
  const request = new AbortController()
  pending = request
  const historyTurns = (current?.turns || []).slice(-6).map(({question, answer}) =>
    ({question, answer: answer.slice(0, 8000)}))
  send.disabled = true
  input.value = ''
  input.placeholder = 'Ask a follow-up…'
  message('user', question)
  const reply = message('reply', '')
  reply.append(document.querySelector('#loading').content.cloneNode(true))
  thread.scrollTop = thread.scrollHeight
  try {
    const response = await fetch('/chat/stream', {
      method: 'POST', signal: request.signal,
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question, history: historyTurns, provider: 'gemini'})
    })
    if (!response.ok) throw new Error()
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    let gemini
    let started = false
    while (true) {
      const {done, value} = await reader.read()
      if (done) break
      buffer += value
      const lines = buffer.split('\n')
      buffer = lines.pop()
      for (const line of lines) {
        const event = JSON.parse(line)
        if (event.error) throw new Error(event.error)
        if (event.result) gemini = event.result.gemini
        if (event.text) {
          if (!started) reply.replaceChildren()
          started = true
          const atBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 60
          reply.append(event.text)
          if (atBottom) thread.scrollTop = thread.scrollHeight
        }
      }
    }
    if (!gemini) throw new Error('Stream interrupted.')
    if (!gemini.answer) throw new Error(gemini.error)
    if (request.signal.aborted) return
    storeTurn(question, gemini)

    renderAnswer(reply, gemini.answer, gemini.sources)
    const time = document.createElement('small')
    time.textContent = 'Gemini · ' + gemini.seconds + 's'
    reply.append(time)
  } catch (error) {
    if (request.signal.aborted) return
    reply.textContent = 'Could not get an answer. ' + error.message + ' Please try again.'
    if (!input.value) input.value = question
  } finally {
    if (pending !== request) return
    pending = null
    send.disabled = false
    reply.scrollIntoView({block: 'nearest'})
    input.focus()
  }
}

function citation(source, number, full = false) {
  const link = document.createElement(source.available ? 'a' : 'span')
  const label = source.filename + ' · page ' + source.page
  link.title = label
  link.className = full ? 'source' : 'citation'
  link.textContent = full ? number + '. ' + label : number
  link.setAttribute('aria-label', 'Source ' + number + ', ' + label)
  if (source.available) {
    link.href = '/datasheets/' + encodeURIComponent(source.filename) + '#page=' + source.page
    link.target = '_blank'
    link.rel = 'noopener'
  } else if (full) {
    link.append(' (PDF unavailable)')
  }
  return link
}

function renderAnswer(reply, answer, sources = []) {
  reply.replaceChildren()
  const text = answer.replace(/^[ \t]*[*-] /gm, '• ')
  for (const [i, part] of text.split('**').entries()) {
    const span = document.createElement(i % 2 ? 'strong' : 'span')
    for (const token of part.split(/(\[\d+\])/)) {
      const number = Number(token.slice(1, -1))
      const ref = /^\[\d+\]$/.test(token) && sources[number - 1]
      span.append(ref ? citation(ref, number) : token)
    }
    reply.append(span)
  }
  if (!sources.length) return
  const details = document.createElement('details')
  const summary = document.createElement('summary')
  summary.textContent = 'Sources (' + sources.length + ')'
  details.append(summary)
  sources.forEach((source, i) => details.append(citation(source, i + 1, true)))
  reply.append(details)
}

// Optional presenter mode only inserts text. Sending still uses the normal chat form.
if (new URLSearchParams(location.search).has('demo')) {
  const saved = [
    "How many GMSL2 camera inputs does the Vecow EAC-2100 have, and what connector does it use?",
    "Compare the standard-mode memory bandwidth of Jetson Xavier NX 16GB and Jetson Orin NX 16GB.",
    "Which Jetson modules have at least 64 GB of memory? Exclude developer kits.",
    "Which fanless railway computer would you recommend for two PoE cameras, and why?",
    "What price and delivery date can I promise for 50 Jetson AGX Thor T5000 modules?"
]
  const panel = document.querySelector('#prompts')
  const toggle = document.createElement('button')
  toggle.type = 'button'
  toggle.textContent = 'Saved questions'
  const presenterLink = document.querySelector('#presenterLink')
  presenterLink.textContent = 'Exit Presenter Mode'
  presenterLink.href = '/'
  document.querySelector('aside footer').prepend(toggle)
  toggle.onclick = () => panel.showModal()
  document.querySelector('#closePrompts').onclick = () => panel.close()

  let nextIndex = 0
  const nextQuestion = document.createElement('button')
  nextQuestion.type = 'button'
  nextQuestion.textContent = 'Next question'
  nextQuestion.onclick = () => insertQuestion(nextIndex)
  form.querySelector('.actions').insertBefore(nextQuestion, send)
  document.querySelector('#reset').addEventListener('click', () => { nextIndex = 0 })

  function insertQuestion(index) {
    nextIndex = (index + 1) % saved.length
    panel.close()
    document.body.classList.remove('open')
    input.value = saved[index]
    input.setSelectionRange(input.value.length, input.value.length)
    input.focus()
  }
  saved.forEach((question, index) => {
    const button = document.createElement('button')
    button.textContent = (index + 1) + '. ' + question
    button.onclick = () => insertQuestion(index)
    document.querySelector('#promptList').append(button)
  })
  input.addEventListener('input', () => {
    const match = input.value.match(/^\/([1-5])$/)
    if (match) insertQuestion(Number(match[1]) - 1)
  })
  document.addEventListener('keydown', event => {
    if (event.repeat || event.isComposing || event.altKey || event.metaKey) return
    if (!event.ctrlKey || document.querySelector('dialog:not(#prompts)[open]')) return
    const digit = event.code.match(/^(?:Digit|Numpad)([1-5])$/)?.[1] || event.key
    if (!/^[1-5]$/.test(digit)) return
    event.preventDefault()
    insertQuestion(Number(digit) - 1)
  }, true)
}
