(() => {
    const form = document.getElementById('accountZip')
    const file = form.elements.file
    const status = form.querySelector('[data-status]')
    const counts = form.querySelector('[data-counts]')
    const save = form.querySelector('[data-save]')
    const replace = form.querySelector('[data-confirm]')
    const rows = counts.querySelector('tbody')

    function reset() {
        counts.hidden = save.hidden = replace.hidden = true
        rows.replaceChildren()
        status.textContent = ''
    }

    async function run(action) {
        const body = new FormData(form)
        if (action === 'rollback') body.delete('file')
        const buttons = form.querySelectorAll('button')
        file.disabled = true
        buttons.forEach(b => b.disabled = true)
        status.textContent = 'Checking account backup…'
        try {
            const response = await fetch(form.dataset[action], {method: 'POST', body})
            if (response.redirected) throw new Error('Sign in again and reopen the Backup page.')
            if (!response.ok) {
                const problem = await response.json().catch(() => ({}))
                throw new Error(problem.error || 'Request failed. Refresh the page and try again.')
            }
            if (action === 'preview') {
                const data = await response.json()
                let total = 0
                for (const [table, after] of Object.entries(data.after)) {
                    total += after
                    if (!after && !data.before[table]) continue
                    const row = rows.insertRow()
                    for (const value of [table.replaceAll('_', ' '), data.before[table], after]) {
                        row.insertCell().textContent = value
                    }
                }
                counts.hidden = save.hidden = false
                counts.open = true
                status.textContent = total + ' records and ' + data.files + ' files validated. Save the rollback copy before replacing your data.'
            } else if (action === 'rollback') {
                const url = URL.createObjectURL(await response.blob())
                const link = document.createElement('a')
                link.href = url
                const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)
                link.download = filename?.[1] || 'financialtracker_before_replace.zip'
                link.click()
                setTimeout(() => URL.revokeObjectURL(url), 60000)
                replace.hidden = false
                status.textContent = 'Confirm that the rollback ZIP is saved in Downloads before continuing.'
            } else {
                reset()
                status.textContent = (await response.json()).message
            }
        } catch (error) {
            reset()
            status.textContent = error.message
        } finally {
            file.disabled = false
            buttons.forEach(b => b.disabled = false)
        }
    }
    file.addEventListener('change', reset)
    form.addEventListener('submit', event => {
        event.preventDefault()
        reset()
        run('preview')
    })
    save.addEventListener('click', () => run('rollback'))
    replace.addEventListener('click', () => {
        if (confirm('Have you saved the rollback ZIP? Replace the financial data in this account with the previewed records?')) run('replace')
    })
})()
