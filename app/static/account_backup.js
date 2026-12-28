(() => {
    const form = document.getElementById('accountZip')
    const file = form.elements.file
    const status = form.querySelector('[data-status]')
    const counts = form.querySelector('[data-counts]')
    const save = form.querySelector('[data-save]')
    const replace = form.querySelector('[data-confirm]')
    const rows = counts.querySelector('tbody')

    function reset() {
        if (save.hasAttribute('href')) URL.revokeObjectURL(save.href)
        save.removeAttribute('href')
        form.elements.restore_proof.value = ''
        counts.hidden = save.hidden = replace.hidden = true
        rows.replaceChildren()
        status.textContent = ''
    }

    file.addEventListener('change', reset)
    save.addEventListener('click', () => {
        replace.hidden = false
        status.textContent = 'Once the rollback ZIP finishes downloading, select Replace my account data to confirm the replacement.'
    })
    form.addEventListener('submit', async event => {
        if (event.submitter === replace) {
            replace.disabled = true
            status.textContent = 'Replacing your account data…'
            return // Native multipart POST keeps the selected ZIP and follows the success redirect.
        }
        event.preventDefault()
        reset()
        const body = new FormData(form)
        file.disabled = true
        const preview = event.submitter
        if (preview) preview.disabled = true
        status.textContent = 'Checking account backup…'
        try {
            const response = await fetch(form.dataset.preview, {method: 'POST', body})
            if (response.redirected) throw new Error('Sign in again and reopen the Backup page.')
            const data = await response.json()
            if (!response.ok) throw new Error(data.error || 'Preview failed.')
            let total = 0
            for (const [table, after] of Object.entries(data.after)) {
                total += after
                if (!after && !data.before[table]) continue
                const row = rows.insertRow()
                for (const value of [table.replaceAll('_', ' '), data.before[table], after]) {
                    row.insertCell().textContent = value
                }
            }
            counts.hidden = false
            counts.open = true
            status.textContent = total + ' records validated. Preparing your rollback ZIP?'
            const rollbackBody = new FormData()
            rollbackBody.set('csrf_token', form.elements.csrf_token.value)
            rollbackBody.set('restore_proof', data.preview_proof)
            rollbackBody.set('delivery', 'inline')
            const rollback = await fetch(form.dataset.rollback, {method: 'POST', body: rollbackBody})
            if (!rollback.ok) {
                const problem = await rollback.json().catch(() => ({}))
                throw new Error(problem.error || 'Could not prepare the rollback ZIP.')
            }
            const proof = rollback.headers.get('X-Restore-Proof')
            const blob = await rollback.blob()
            if (!proof || blob.type !== 'application/zip' || !blob.size) {
                throw new Error('The rollback ZIP did not finish downloading. Preview again.')
            }
            form.elements.restore_proof.value = proof
            save.download = 'financialtracker_before_replace_' + Date.now() + '.zip'
            save.href = URL.createObjectURL(blob)
            save.hidden = false
            status.textContent = total + ' records and ' + data.files + ' files validated. Save the rollback ZIP to continue.'
        } catch (error) {
            status.textContent = error.message
        } finally {
            file.disabled = false
            if (preview) preview.disabled = false
        }
    })
    window.addEventListener('pageshow', event => {
        if (event.persisted) {
            replace.disabled = false
            reset()
        }
    })
})()
