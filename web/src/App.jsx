import { useEffect, useState } from 'react'

const EXAMPLES = [
  'What is the total market value of all accounts in USD on 2026-09-30?',
  'Which account had the highest Q3 2026 return, excluding deposits and withdrawals?',
  'How much did each account pay in fees in 2026, in USD?',
  'What is the realized gain on all sales in 2026, in USD?',
  'What is the equity share of the total portfolio on 2026-06-30?',
  "What was the bond fund's dividend yield in 2025?",
]

const STATUS_LABELS = {
  answered: 'Answered',
  refused: 'Refused',
  no_data: 'No data',
  error: 'Error',
}

const STATUS_CLASSES = {
  answered: 'badge badge-outlined',
  refused: 'badge badge-ember',
  no_data: 'badge badge-filled',
  error: 'badge badge-filled',
}

function StatusBadge({ status }) {
  if (!STATUS_LABELS[status]) return null
  return <span className={STATUS_CLASSES[status]}>{STATUS_LABELS[status]}</span>
}

function Meta({ result }) {
  if (!result || result.prompt_version == null) return null
  const latency = Number(result.latency_s)
  const latencyText = Number.isFinite(latency) ? `${latency.toFixed(2)}s` : 'n/a'
  return (
    <div className="meta">
      <span className="meta-pill">Prompt {result.prompt_version}</span>
      <span className="meta-pill">Latency {latencyText}</span>
      <span className="meta-pill">Retries {result.retries ?? 0}</span>
      <span className="meta-pill">
        Tokens {result.tokens_in ?? 0} in / {result.tokens_out ?? 0} out
      </span>
    </div>
  )
}

function RowsTable({ columns, rows }) {
  const safeRows = Array.isArray(rows) ? rows : []
  let safeColumns = Array.isArray(columns) ? columns : []
  if (safeColumns.length === 0 && safeRows.length > 0 && typeof safeRows[0] === 'object') {
    safeColumns = Object.keys(safeRows[0])
  }
  const numericColumns = new Set(
    safeColumns.filter((column) => safeRows.some((row) => typeof row[column] === 'number')),
  )

  return (
    <div className="table-wrap" tabIndex={0}>
      <table>
        <caption className="row-count">
          {safeRows.length} {safeRows.length === 1 ? 'row' : 'rows'}
        </caption>
        <thead>
          <tr>
            {safeColumns.map((column) => (
              <th
                key={column}
                scope="col"
                className={numericColumns.has(column) ? 'numeric' : undefined}
              >
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {safeRows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {safeColumns.map((column) => {
                const value = row[column]
                const isNull = value === null || value === undefined
                const classes = []
                if (isNull) classes.push('null-cell')
                if (typeof value === 'number') classes.push('numeric')
                return (
                  <td
                    key={column}
                    data-label={column}
                    className={classes.length ? classes.join(' ') : undefined}
                  >
                    {isNull ? 'NULL' : String(value)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function AnswerContent({ result }) {
  if (!result) {
    return <p className="placeholder">Your answer will appear here.</p>
  }
  if (result.status === 'answered') {
    return <p className="answer-text">{result.answer}</p>
  }
  if (result.status === 'refused') {
    return (
      <div className="notice">
        <p className="notice-title">The data can't answer this</p>
        <p className="notice-text">{result.reason || 'No reason provided.'}</p>
      </div>
    )
  }
  if (result.status === 'no_data') {
    return (
      <div className="notice">
        <p className="notice-text">
          The query returned no data. This is not the same as a refusal.
        </p>
      </div>
    )
  }
  return (
    <div className="notice">
      <p className="notice-text">Something went wrong. Try again.</p>
    </div>
  )
}

function SqlContent({ result }) {
  if (!result) {
    return <p className="placeholder">The SQL that ran will appear here.</p>
  }
  if (result.status === 'refused' || result.status === 'error' || !result.sql) {
    return <p className="placeholder">No SQL ran</p>
  }
  return (
    <pre className="sql-block" tabIndex={0}>
      {result.sql}
    </pre>
  )
}

function RowsContent({ result }) {
  if (!result) {
    return <p className="placeholder">The rows used will appear here.</p>
  }
  if (
    result.status !== 'answered' ||
    !Array.isArray(result.rows) ||
    result.rows.length === 0
  ) {
    return <p className="placeholder">No rows</p>
  }
  return <RowsTable columns={result.columns} rows={result.rows} />
}

function pageFromHash() {
  return window.location.hash.replace(/^#\/?/, '') === 'about' ? 'about' : 'home'
}

export default function App() {
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [health, setHealth] = useState(null)
  const [page, setPage] = useState(pageFromHash)

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    let active = true
    fetch('/health')
      .then((response) => {
        if (!response.ok) throw new Error('health')
        return response.json()
      })
      .then((data) => {
        if (active && data.ok && data.prompt_version) setHealth(data)
      })
      .catch(() => {
        if (active) setHealth(null)
      })
    return () => {
      active = false
    }
  }, [])

  async function handleSubmit(event) {
    event.preventDefault()
    const trimmed = question.trim()
    if (!trimmed || loading) return
    setLoading(true)
    try {
      const response = await fetch('/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: trimmed }),
      })
      if (!response.ok) throw new Error('request failed')
      const data = await response.json()
      setResult(data)
    } catch {
      setResult({ status: 'error' })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="app-shell">
      <header className="site-header">
        <div className="container header-inner">
          <img className="brand-logo" src="/logo.svg" alt="Kestrel" />
          <div className="header-right">
            <nav className="header-nav" aria-label="Primary">
              <a
                className="nav-link"
                href="#/"
                aria-current={page === 'home' ? 'page' : undefined}
              >
                Ask
              </a>
              <a
                className="nav-link"
                href="#/about"
                aria-current={page === 'about' ? 'page' : undefined}
              >
                What this does
              </a>
            </nav>
            {health && health.prompt_version ? (
              <span className="tag-pill">{health.prompt_version}</span>
            ) : null}
          </div>
        </div>
      </header>

      <main className="container">
        <div className="workspace" hidden={page === 'about'}>
        <section className="hero">
          <h1>Ask your portfolio</h1>
          <p className="hero-subtitle">
            Plain-English questions. The model writes the SQL; DuckDB does the math.
          </p>
          <div className="hero-points" aria-label="Highlights">
            <span className="hero-point">Read-only SQL</span>
            <span className="hero-point">DuckDB does the math</span>
            <span className="hero-point">Source rows shown</span>
          </div>
          <form className="ask-form" onSubmit={handleSubmit}>
            <label className="sr-only" htmlFor="question-input">
              Ask a question about your portfolio
            </label>
            <input
              id="question-input"
              className="ask-input"
              type="text"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              maxLength={500}
              placeholder="Ask a question about your portfolio"
              autoComplete="off"
            />
            <button
              className="primary-button"
              type="submit"
              disabled={loading || !question.trim()}
            >
              {loading ? 'Asking...' : 'Ask'}
            </button>
          </form>
          <p className="examples-label">Try an example</p>
          <div className="examples" aria-label="Example questions">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                className="neutral-pill"
                type="button"
                onClick={() => setQuestion(example)}
              >
                {example}
              </button>
            ))}
          </div>
        </section>

        <section className="panels" aria-label="Results">
          <article className="card answer-card" aria-live="polite">
            <div className="card-title-row">
              <h2 className="card-title">Answer</h2>
              {result ? <StatusBadge status={result.status} /> : null}
            </div>
            <AnswerContent result={result} />
            <Meta result={result} />
          </article>

          <div className="panels-grid">
            <article className="card">
              <div className="card-title-row">
                <h2 className="card-title">SQL that ran</h2>
              </div>
              <SqlContent result={result} />
            </article>

            <article className="card">
              <div className="card-title-row">
                <h2 className="card-title">Rows used</h2>
              </div>
              <RowsContent result={result} />
            </article>
          </div>
        </section>
        </div>

        <section
          className="info-section"
          aria-label="What this site does"
          hidden={page === 'home'}
        >
          <div className="info-head">
            <span className="about-eyebrow">About Kestrel</span>
            <h1>What this site does</h1>
            <p>
              Ask a plain-English question about the portfolio. The model writes
              read-only SQL, DuckDB runs it, and you see the answer, the SQL that
              ran, and the rows behind it.
            </p>
          </div>
          <div className="info-grid">
            <article className="card info-card">
              <h3>1. Ask</h3>
              <p>
                Type a question or pick one of the example questions. Questions
                are limited to the portfolio data range.
              </p>
            </article>
            <article className="card info-card">
              <h3>2. Query</h3>
              <p>
                The model translates the question into a single read-only DuckDB
                query. The API checks the SQL and keeps errors generic.
              </p>
            </article>
            <article className="card info-card">
              <h3>3. Inspect</h3>
              <p>
                Read the one-sentence answer, the exact SQL that ran, the returned
                rows, and the latency and token counts.
              </p>
            </article>
            <article className="card info-card">
              <h3>Built for trust</h3>
              <p>
                Keys stay server-side, only read-only SQL is accepted, and the
                source rows are shown so the sentence can be checked against them.
              </p>
            </article>
          </div>
          <div className="about-details">
            <article className="card info-card">
              <h3>What you see</h3>
              <ul className="about-list">
                <li>
                  <strong>Answer</strong> - one sentence using the returned rows,
                  with the state shown as a worded badge.
                </li>
                <li>
                  <strong>SQL that ran</strong> - the exact read-only query DuckDB
                  executed.
                </li>
                <li>
                  <strong>Rows used</strong> - the raw returned rows, including
                  NULL values, with the row count.
                </li>
                <li>
                  <strong>Meta</strong> - prompt version, latency, retries, and
                  input/output token counts.
                </li>
              </ul>
            </article>
            <article className="card info-card">
              <h3>Data and assumptions</h3>
              <ul className="about-list">
                <li>
                  Data period is 2026-01-02 to 2026-11-30 (business days only);
                  base currency is USD.
                </li>
                <li>
                  GB1 is quoted in pence and converted through prices_fixed.
                </li>
                <li>
                  T0127 is a 31.47 CHF fee with no CHF exchange rate; it is
                  excluded from totals and flagged.
                </li>
                <li>
                  2025 data is unavailable, so 2025 questions are refused. "No
                  data found" is shown as a separate state, not a refusal.
                </li>
                <li>
                  Bond funds USBF and EUBF are reported separately; 2026 dividend
                  yields are year-to-date, not annualized.
                </li>
              </ul>
            </article>
            <article className="card info-card">
              <h3>Safety and privacy</h3>
              <ul className="about-list">
                <li>API keys stay server-side; the browser never receives them.</li>
                <li>
                  Only one read-only SELECT or WITH statement is accepted; file
                  access is disabled in DuckDB.
                </li>
                <li>
                  Errors show a generic message, with details kept in server logs
                  only.
                </li>
                <li>
                  The Rows used panel displays raw returned values; the UI does not
                  recompute the numbers.
                </li>
              </ul>
            </article>
          </div>
          <a className="primary-button about-cta" href="#/">
            Ask your portfolio
          </a>
        </section>
      </main>
    </div>
  )
}
