document.addEventListener('DOMContentLoaded', () => {
    const token = localStorage.getItem('token');
    if (!token) {
        window.location.href = 'login.html';
        return;
    }

    const isLocal = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
    const API_BASE_URL = isLocal ? "http://127.0.0.1:8000" : "";

    async function fetchSummary() {
        try {
            const res = await fetch(`${API_BASE_URL}/api/savings/summary`, {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (res.ok) {
                const data = await res.json();
                document.getElementById('savingsPotRs').innerText = `Rs. ${data.savings_pot_balance.toFixed(2)}`;
                document.getElementById('savingsPercent').innerText = `${data.savings_percentage}%`;

                const start = new Date(data.month_start).toLocaleDateString();
                const end = new Date(data.month_end).toLocaleDateString();
                document.getElementById('monthRangeLabel').innerText = `Period: ${start} to ${end}`;

                document.getElementById('monthIncomeRs').innerText = `Rs. ${data.total_income_this_month.toFixed(2)}`;
                document.getElementById('monthSavedRs').innerText = `Rs. ${data.total_saved_this_month.toFixed(2)}`;
                document.getElementById('monthPercentRs').innerHTML = `<strong>${data.savings_percentage}%</strong>`;
            }
        } catch (err) {
            console.error("Savings summary error:", err);
        }
    }

    // On-demand multi-month report (only runs when "View Report" button is clicked)
    window.loadMonthlyReport = async function() {
        const months = document.getElementById('monthsFilter').value;
        try {
            const res = await fetch(`${API_BASE_URL}/api/savings/monthly-report?months=${months}`, {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (res.ok) {
                const data = await res.json();
                renderMonthlyReport(data);
                document.getElementById('monthlyReportResult').style.display = 'block';
            }
        } catch (err) {
            console.error("Monthly report error:", err);
        }
    };

    function renderMonthlyReport(rows) {
        const tbody = document.getElementById('monthlyReportTableBody');
        if (rows.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" style="text-align:center;">No data found.</td></tr>';
            return;
        }
        tbody.innerHTML = rows.map(r => `
            <tr>
                <td>${r.month_label}</td>
                <td>Rs. ${r.total_income.toFixed(2)}</td>
                <td>Rs. ${r.net_savings.toFixed(2)}</td>
                <td><strong>${r.savings_percentage}%</strong></td>
            </tr>
        `).join('');
    }

    async function fetchSavings() {
        try {
            const res = await fetch(`${API_BASE_URL}/api/savings`, {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (res.ok) {
                const savings = await res.json();
                renderSavings(savings);
            }
        } catch (err) {
            console.error("Savings fetch error:", err);
        }
    }

    function renderSavings(savings) {
        const tbody = document.getElementById('savingsTableBody');
        if (savings.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;">No savings records found.</td></tr>';
            return;
        }

        tbody.innerHTML = savings.map(s => `
            <tr>
                <td style="color: ${s.txn_type === 'deposit' ? '#28a745' : '#dc3545'}; font-weight:bold;">
                    ${s.txn_type === 'deposit' ? 'Deposit' : 'Withdrawal'}
                </td>
                <td>Rs. ${s.amount.toFixed(2)}</td>
                <td>${s.note || '—'}</td>
                <td>${new Date(s.created_at).toLocaleDateString()}</td>
                <td class="${s.status === 'pending' ? 'badge-pending' : 'badge-settled'}">
                    ${s.txn_type === 'withdrawal' ? s.status.toUpperCase() : '—'}
                </td>
                <td>
                    ${s.txn_type === 'withdrawal' && s.status === 'pending'
                        ? `<button class="btn-settle" onclick="redepositSavings(${s.id})">Redeposit</button>`
                        : '—'}
                </td>
            </tr>
        `).join('');
    }

    window.saveSavingsTxn = async function(e) {
        if (e) e.preventDefault();

        const txnType = document.getElementById('savingsType').value;
        const amount = parseFloat(document.getElementById('savingsAmount').value);
        const note = document.getElementById('savingsNote').value.trim();

        if (isNaN(amount) || amount <= 0) {
            alert("Please enter a valid amount!");
            return;
        }

        try {
            const res = await fetch(`${API_BASE_URL}/api/savings`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ txn_type: txnType, amount: amount, note: note })
            });

            if (res.ok) {
                alert("Savings transaction saved!");
                document.getElementById('savingsAmount').value = '';
                document.getElementById('savingsNote').value = '';
                fetchSavings();
                fetchSummary();
            } else {
                const err = await res.json().catch(() => ({}));
                alert(err.detail || "Could not save this transaction.");
            }
        } catch (e) {
            console.error("Save savings error:", e);
        }
    };

    window.redepositSavings = async function(txnId) {
        if (!confirm("Mark this withdrawal as redeposited? This will reduce your available balance.")) return;

        try {
            const res = await fetch(`${API_BASE_URL}/api/savings/${txnId}/redeposit`, {
                method: 'PUT',
                headers: { 'Authorization': `Bearer ${token}` }
            });

            if (res.ok) {
                fetchSavings();
                fetchSummary();
            } else {
                const err = await res.json().catch(() => ({}));
                alert(err.detail || "Could not redeposit this amount.");
            }
        } catch (e) {
            console.error("Redeposit error:", e);
        }
    };

    fetchSavings();
    fetchSummary();
});