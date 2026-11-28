// Runs only in the bundled page; the remote MIRA site cannot call these commands.
const invoke = window.__TAURI__?.core?.invoke
const form = document.getElementById('form')
const input = document.getElementById('server')
const error = document.getElementById('error')
const warn = document.getElementById('warn')

input.addEventListener('input', () => {
  warn.hidden = !input.value.trim().toLowerCase().startsWith('http://')
})

if (invoke) {
  invoke('get_server').then((s) => {
    if (s) {
      input.value = s
      return
    }
    // First launch: if MIRA is installed on this PC, connect to it without asking. The server
    // may still be starting (first run takes a little longer), so keep checking for a minute.
    input.value = 'http://localhost:8000'
    let tries = 0
    const timer = setInterval(async () => {
      tries += 1
      if (tries > 60) return clearInterval(timer)
      if (await invoke('probe_local')) {
        clearInterval(timer)
        invoke('set_server', { server: 'http://localhost:8000' }).catch((err) => {
          error.textContent = String(err)
        })
      }
    }, 1000)
  })
}

form.addEventListener('submit', async (e) => {
  e.preventDefault()
  error.textContent = ''
  if (!invoke) {
    error.textContent = 'Open this page from the MIRA desktop app.'
    return
  }
  const button = form.querySelector('button')
  button.disabled = true
  try {
    await invoke('set_server', { server: input.value })
  } catch (err) {
    error.textContent = String(err)
    button.disabled = false
  }
})
