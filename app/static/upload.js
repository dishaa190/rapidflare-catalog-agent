const dialog = document.querySelector('dialog')
const drop = document.querySelector('#drop')
const picker = dialog.querySelector('input')
const submit = document.querySelector('#submitFiles')
const exportFiles = document.querySelector('#exportFiles')
const list = document.querySelector('#files')
let uploads = []

for (const button of document.querySelectorAll('#upload, #attach, #add')) {
  button.onclick = () => {
    document.body.classList.remove('open')
    dialog.showModal()
  }
}
document.querySelector('#dismiss').onclick = () => dialog.close()
drop.onclick = () => picker.click()
picker.onchange = () => {
  selectFiles(picker.files)
  picker.value = ''
}
drop.ondragover = event => {
  event.preventDefault()
  drop.classList.add('over')
}
drop.ondragleave = () => drop.classList.remove('over')
drop.ondrop = event => {
  event.preventDefault()
  drop.classList.remove('over')
  if (!drop.disabled) selectFiles(event.dataTransfer.files)
}

function selectFiles(files) {
  if (!files.length) return
  list.replaceChildren()
  uploads = Array.from(files, file => {
    const row = document.createElement('div')
    const status = document.createElement('span')
    row.append(file.name, status)
    list.append(row)
    return {file, status}
  })
  exportFiles.disabled = submit.disabled = false
  exportFiles.textContent = 'Download Excel from selected PDFs'
  submit.textContent = 'Update shared catalog'
}

submit.onclick = async () => {
  exportFiles.disabled = drop.disabled = submit.disabled = true
  submit.textContent = 'Uploading…'
  for (const {file, status} of uploads) {
    status.textContent = 'Processing…'
    try {
      const data = new FormData()
      data.append('file', file)
      const response = await fetch('/upload', {method: 'POST', body: data})
      const result = await response.json()
      if (!response.ok) throw new Error(result.detail || 'Upload failed')
      const action = result.status === 'unchanged' ? 'Already in catalog' : 'Saved'
      status.textContent = action + ' · ' + result.product + ' · v' + result.version
    } catch (error) {
      status.className = 'error'
      status.textContent = error.message
    }
  }
  uploads = []
  drop.disabled = false
  submit.textContent = 'Finished'
}

exportFiles.onclick = async () => {
  exportFiles.disabled = drop.disabled = submit.disabled = true
  exportFiles.textContent = 'Building Excel…'
  const data = new FormData()
  for (const {file, status} of uploads) {
    status.className = ''
    status.textContent = ''
    data.append('files', file)
  }
  try {
    const response = await fetch('/ingest', {method: 'POST', body: data})
    if (!response.ok) {
      const {detail} = await response.json()
      for (const {file, status} of uploads) {
        status.className = 'error'
        status.textContent = typeof detail === 'string' ? detail : detail[file.name] || 'Check PDF'
      }
      return
    }
    const skipped = response.headers.get('X-Skipped-Indices')?.split(',').map(Number) || []
    uploads.forEach(({status}, i) => {
      status.className = skipped.includes(i) ? 'error' : ''
      status.textContent = skipped.includes(i) ? 'Skipped · check PDF or duplicate product' : 'Included in Excel'
    })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(await response.blob())
    link.download = skipped.length ? 'catalog-partial.xlsx' : 'catalog.xlsx'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 30000)
  } catch {
    list.firstChild.lastChild.textContent = 'Download failed. Please retry.'
  } finally {
    exportFiles.disabled = drop.disabled = submit.disabled = false
    exportFiles.textContent = 'Download Excel from selected PDFs'
  }
}
